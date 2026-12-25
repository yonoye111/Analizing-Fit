"""index.html に新しい HTML ファイルを追加し、古い順に並べ替える。

使い方:
    python3 matome_append3.py <index.html> <新しいHTML1,新しいHTML2,...>
"""
import re
import sys
from html import escape
from pathlib import Path
import os
from bs4 import BeautifulSoup
from pathlib import Path
import glob

TEMPLATE = """<!DOCTYPE html>
<html lang="ja">
<head>
  <meta charset="UTF-8">
  <title>HTMLまとめ</title>
  <style>
    body { display: flex; margin: 0; height: 100vh; font-family: sans-serif; }
    nav { width: 280px; border-right: 1px solid #ccc; padding: 15px; overflow-y: auto; background: #f8f9fa; }
    nav h2 { font-size: 18px; margin-top: 0; border-bottom: 2px solid #007bff; padding-bottom: 5px; }
    nav ul { list-style: none; padding: 0; }
    nav li { margin-bottom: 8px; }
    nav a { text-decoration: none; color: #333; display: block; padding: 6px 8px; border-radius: 4px; }
    nav a:hover { background: #e2e6ea; color: #007bff; }
    iframe { flex: 1; border: none; height: 100%; }
  </style>
</head>
<body>
  <nav>
    <h2>ライド (0件)</h2>
    <ul>
    </ul>
  </nav>
  <iframe name="content" src=""></iframe>
</body>
</html>"""


def read_soup(path: Path) -> BeautifulSoup:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        text = path.read_text(encoding="cp932", errors="ignore")
    return BeautifulSoup(text, "html.parser")


def get_title(path: Path) -> str:
    # ファイルが実在する場合は <title> タグを取得、無ければファイル名をそのまま使う
    if path.is_file():
        soup = read_soup(path)
        if soup.title and soup.title.string and soup.title.string.strip():
            return soup.title.string.strip()
    return path.name


def sort_key(href: str):
    # OUT20240707_1213_.html や OUT20260502_1145.html のような日時を優先
    m = re.search(r"(\d{8})_(\d{4,6})", href)
    return (0, m.group(1) + m.group(2), href) if m else (1, "", href)

def is_colab():
  return (
      'COLAB_RELEASE_TAG' in os.environ
      or 'COLAB_BACKEND_VERSION' in os.environ
      or 'google.colab' in sys.modules
  )

def _select_files_colab(fname: str = "") -> tuple[str, ...]:
  # Normalize paths first so 'index.html' and '/content/index.html' don't appear twice
  raw_paths = glob.glob('*.html') + glob.glob('/content/**/*.html', recursive=True)
  candidates = sorted(set(os.path.abspath(p) for p in raw_paths))

  if not candidates:
    print('.html ファイルが見つかりません。左のファイルパネルから /content に')
    print('アップロードしてから再実行してください。')
    return ()

  label = f"【{fname}】の" if fname else ""
  print(
      f'{label}htmlファイルを番号で選んでください（複数可: 例 1,2 / 範囲: 1-3 / すべて: all）:'
  )
  for i, c in enumerate(candidates, 1):
    # Display relative to /content when possible for cleaner output
    display_name = os.path.relpath(c, '/content') if c.startswith('/content/') else c
    print(f'  {i}: {display_name}')

  try:
    raw = input('番号 (Enterで1): ').strip() or '1'
    if raw.lower() == 'all':
      return tuple(candidates)

    indices = []
    for part in raw.split(','):
      token = part.strip()
      if not token:
        continue
      if '-' in token:
        bounds = token.split('-')
        if len(bounds) != 2:
          raise ValueError
        start_num = int(bounds[0].strip())
        end_num = int(bounds[1].strip())
        if start_num > end_num:
          raise ValueError
        indices.extend(range(start_num - 1, end_num))
      else:
        indices.append(int(token) - 1)

    if not indices or any(idx < 0 or idx >= len(candidates) for idx in indices):
      raise IndexError

    # 重複を除きつつ入力順を維持
    unique_indices = list(dict.fromkeys(indices))
    return tuple(candidates[idx] for idx in unique_indices)
  except (ValueError, IndexError, EOFError):
    print('選択が無効です。')
    return ()



def select_file(fname):
    if is_colab():
      return _select_files_colab(fname)

    # ローカル環境 (tkinter)
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()  # 空のメインウィンドウを隠す

    file_paths = filedialog.askopenfilenames(
        title=fname,
        initialdir=".",
        filetypes=[(fname, "*.html"), ("All files", "*.*")],
    )
    root.destroy()
    return file_paths if file_paths else None


def main() -> None:
    if len(sys.argv) < 2:
        print("使い方: python3 matome_append3.py <index.html> <新しいHTML1,新しいHTML2,...>")
#        index_path = select_file("index") or ()#"index.html"#Path(sys.argv[1]).expanduser().resolve()
        index_path = Path(select_file('index')[0]) or ()
        data_files = select_file("add") or ()
    elif len(sys.argv) < 3:
        print("使い方: python3 matome_append3.py <index.html> <新しいHTML1,新しいHTML2,...>")
        index_path = Path(sys.argv[1]).expanduser().resolve()
        data_files = select_file("add") or ()
    else:
        index_path = Path(sys.argv[1]).expanduser().resolve()
        # 第3引数以降をカンマ区切り・スペース区切り両対応で取得
        data_files = [
            Path(p.strip()).expanduser().resolve()
            for arg in sys.argv[2:]
            for p in arg.split(",")
            if p.strip()
        ]
    print(index_path)
    print(data_files)
    print(f"対象 index.html: {index_path}")
    print(f"追加対象リスト: {[p for p in data_files]}")

    index_path = Path(index_path)
    if index_path.exists():
        soup = read_soup(index_path)
    else:
        soup = BeautifulSoup(TEMPLATE, "html.parser")

    ul = soup.select_one("nav ul")
    iframe = soup.find("iframe", attrs={"name": "content"})
    if ul is None or iframe is None:
        print("エラー: index.html の構造 (nav ul / iframe) が想定と異なります")
        sys.exit(1)

    existing = {a.get("href") for a in ul.find_all("a")}
    added = 0

    index_path = Path(index_path)
    data_files = [Path(p) for p in data_files]
    
    # 2. ループで未登録のものだけ追加する
    for path in data_files:
        if path.resolve() == index_path.resolve():
            continue
    
        # index.html からの相対パス（同じフォルダならファイル名のみ）
        try:
            href = path.relative_to(index_path.parent).as_posix()
        except ValueError:
            href = path.name
    
        # HTML内にすでに含まれている場合はスキップ
        if href in existing:
            print(f"登録済みのためスキップ: {href}")
            continue
    
        # ファイルが実在しない場合でも警告を出してリストに追加する
        if not path.is_file():
            print(f"実ファイル未確認ですが追加します: {href}")
        title = get_title(path)
        li = BeautifulSoup(
            f'<li><a href="{escape(href)}" target="content">{escape(title)}</a></li>',
            "html.parser",
        )
        ul.append(li)
        existing.add(href)
        added += 1
        print(f"追加: {href} (タイトル: {title})")

    # 古い→新しい順にソート
    items = sorted(ul.find_all("li"), key=lambda li: sort_key(li.a.get("href", "")))
    for li in items:
        li.extract()
    for li in items:
        ul.append(li)

    h2 = soup.select_one("nav h2")
    if h2:
        h2.string = f"ライド ({len(items)}件)"
    if items:
        iframe["src"] = items[0].a["href"]

    index_path.write_text(str(soup), encoding="utf-8")
    print(f"完了しました！追加 {added} 件 / 合計 {len(items)} 件 ({index_path})")


if __name__ == "__main__":
    main()
