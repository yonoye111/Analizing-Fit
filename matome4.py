import glob
import os
import sys
from pathlib import Path
from bs4 import BeautifulSoup


def get_target_dir() -> Path:
    # 1. コマンドライン引数でディレクトリが指定されていれば優先
    if len(sys.argv) > 1:
        return Path(sys.argv[1]).expanduser().resolve()

    # 2. Google Colab 環境かどうかを判定
    try:
        import google.colab  # type: ignore[import-not-found]
        is_colab = True
    except ImportError:
        is_colab = False

    if is_colab and Path("/content").exists():
        return Path("/content")

    # 3. VS Code などのローカル環境では現在の作業ディレクトリを対象とする
    return Path.cwd()


def main() -> None:
    target_dir = get_target_dir()
    if not target_dir.exists() or not target_dir.is_dir():
        print(f"エラー: 対象フォルダが見つかりません -> {target_dir}")
        return

    # 対象ディレクトリ内の HTML ファイルをすべて取得
    html_files = sorted(glob.glob(str(target_dir / "*.html")))
    links = []
    first_file = ""

    for filepath in html_files:
        path_obj = Path(filepath)
        filename = path_obj.name
        if filename == "index.html":
            continue
        if not first_file:
            first_file = filename

        try:
            with open(path_obj, encoding="utf-8") as fp:
                soup = BeautifulSoup(fp, "html.parser")
        except UnicodeDecodeError:
            with open(path_obj, encoding="cp932", errors="ignore") as fp:
                soup = BeautifulSoup(fp, "html.parser")

        title = soup.title.string.strip() if soup.title and soup.title.string else filename
        links.append(f'<li><a href="{filename}" target="content">{title}</a></li>')

    index_html = f"""<!DOCTYPE html>
<html lang="ja">
<head>
  <meta charset="UTF-8">
  <title>HTMLまとめ</title>
  <style>
    body {{ display: flex; margin: 0; height: 100vh; font-family: sans-serif; }}
    nav {{ width: 280px; border-right: 1px solid #ccc; padding: 15px; overflow-y: auto; background: #f8f9fa; }}
    nav h2 {{ font-size: 18px; margin-top: 0; border-bottom: 2px solid #007bff; padding-bottom: 5px; }}
    nav ul {{ list-style: none; padding: 0; }}
    nav li {{ margin-bottom: 8px; }}
    nav a {{ text-decoration: none; color: #333; display: block; padding: 6px 8px; border-radius: 4px; }}
    nav a:hover {{ background: #e2e6ea; color: #007bff; }}
    iframe {{ flex: 1; border: none; height: 100%; }}
  </style>
</head>
<body>
  <nav>
    <h2>ライド ({len(links)}件)</h2>
    <ul>
      {"".join(links)}
    </ul>
  </nav>
  <iframe name="content" src="{first_file}"></iframe>
</body>
</html>"""

    output_path = target_dir / "index.html"
    with open(output_path, "w", encoding="utf-8") as fp:
        fp.write(index_html)

    print(f"完了しました！({output_path} を生成)")


if __name__ == "__main__":
    main()
