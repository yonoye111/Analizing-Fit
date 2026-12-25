#!/usr/bin/env python3
"""
Pioneer SGX-CA600 のログDB (LOG_*.db) から FIT ファイルへの変換プログラム

使用するテーブル:
  cycleprimarydata : gottime(ms, Unix epoch), 気温(0.1℃), 気圧高度(mm), 積算距離(m)
  gpsdata          : 緯度/経度(1e-7度), GPS速度(0.01 m/s)
  antheartrate     : 心拍(bpm)
  antcadence       : ケイデンス(rpm)
  antpower         : パワー(W)  ※空の場合は無効値で出力
  summary          : 獲得標高/下降標高(mm) ※あれば使用
各テーブルは cycleprimarydata._id = record_id で結合する。
"""
from pathlib import Path
import sqlite3
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path
import os
import glob


# FIT のタイムスタンプは 1989-12-31 00:00:00 UTC 起点
FIT_EPOCH_OFFSET = 631065600

# FIT ベースタイプ: (type id, struct format, 無効値)
ENUM = (0x00, 'B', 0xFF)
SINT8 = (0x01, 'b', 0x7F)
UINT8 = (0x02, 'B', 0xFF)
SINT16 = (0x83, 'h', 0x7FFF)
UINT16 = (0x84, 'H', 0xFFFF)
SINT32 = (0x85, 'i', 0x7FFFFFFF)
UINT32 = (0x86, 'I', 0xFFFFFFFF)


class FITWriter:
    """最小限の FIT ファイルライタ"""

    def __init__(self):
        self.buf = bytearray()
        self._defined = {}

    def message(self, local_id, global_num, fields, values):
        """fields: [(field番号, ベースタイプ)], values: 各フィールドの整数値(Noneは無効値)"""
        if self._defined.get(local_id) != (global_num, tuple(fields)):
            self.buf += struct.pack('<BBBHB', 0x40 | local_id, 0, 0, global_num, len(fields))
            for num, (type_id, fmt, _) in fields:
                self.buf += struct.pack('BBB', num, struct.calcsize('<' + fmt), type_id)
            self._defined[local_id] = (global_num, tuple(fields))
        self.buf += struct.pack('B', local_id)
        for (num, (_, fmt, invalid)), v in zip(fields, values):
            self.buf += struct.pack('<' + fmt, invalid if v is None else v)

    def save(self, path):
        data = bytes(self.buf)
        header = struct.pack('<BBHI4s', 14, 32, 2132, len(data), b'.FIT')
        with open(path, 'wb') as f:
            f.write(header)
            f.write(struct.pack('<H', crc16(header)))
            f.write(data)
            f.write(struct.pack('<H', crc16(data)))

def is_colab():
  return (
      'COLAB_RELEASE_TAG' in os.environ
      or 'COLAB_BACKEND_VERSION' in os.environ
      or 'google.colab' in sys.modules
  )

def _select_files_colab() -> tuple[str, ...]:
  candidates = sorted(
      set(glob.glob('*.db') + glob.glob('/content/**/*.db', recursive=True))
  )
  if not candidates:
    print('.db ファイルが見つかりません。左のファイルパネルから /content に')
    print('アップロードしてから再実行してください。')
    return ()

    print(
      'DBファイルを番号で選んでください（複数可: 例 1,2 / 範囲: 1-3 / すべて:'
      ' all）:'
  )
  for i, c in enumerate(candidates, 1):
    print(f'  {i}: {c}')
  try:
    raw = input('番号 (Enterで1): ').strip() or '1'
    if raw.lower() == 'all':
      return tuple(os.path.abspath(c) for c in candidates)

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
    return tuple(os.path.abspath(candidates[idx]) for idx in unique_indices)
  except (ValueError, IndexError, EOFError):
    print('選択が無効です。')
    return ()



def select_file():
    if is_colab():
      return _select_files_colab()

    # ローカル環境 (tkinter)
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()  # 空のメインウィンドウを隠す

    file_paths = filedialog.askopenfilenames(
        title="Select DB files",
        initialdir=".",
        filetypes=[("DB files", "*.db"), ("All files", "*.*")],
    )
    root.destroy()
    return file_paths if file_paths else None


def crc16(data):
    table = [
        0x0000, 0xCC01, 0xD801, 0x1400, 0xF001, 0x3C00, 0x2800, 0xE401,
        0xA001, 0x6C00, 0x7800, 0xB401, 0x5000, 0x9C01, 0x8801, 0x4400,
    ]
    crc = 0
    for byte in data:
        crc = (crc >> 4) & 0x0FFF ^ table[crc & 0xF] ^ table[byte & 0xF]
        crc = (crc >> 4) & 0x0FFF ^ table[crc & 0xF] ^ table[(byte >> 4) & 0xF]
    return crc


def clamp(v, lo, hi):
    return None if v is None else max(lo, min(hi, v))


def read_records(db_file):
    """DBから1秒ごとのレコードを読み込む"""
    conn = sqlite3.connect(f'file:{Path(db_file).as_posix()}?mode=ro', uri=True)
    try:
        rows = conn.execute("""
            SELECT c.gottime, g.latitude, g.longitude, c.altitude, g.speed_gps,
                   c.wodistance, c.temperature, h.heartrate, k.cadence, p.power
            FROM cycleprimarydata c
            LEFT JOIN gpsdata      g ON g.record_id = c._id
            LEFT JOIN antheartrate h ON h.record_id = c._id
            LEFT JOIN antcadence   k ON k.record_id = c._id
            LEFT JOIN antpower     p ON p.record_id = c._id
            ORDER BY c._id
        """).fetchall()

        try:
            gain = conn.execute(
                "SELECT elevation_gain, elevation_loss FROM summary "
                "WHERE summary_type = 1 LIMIT 1").fetchone()
        except sqlite3.Error:
            gain = None
    finally:
        conn.close()
    return rows, gain


def convert_db_to_fit(db_file, output_file=None):
    db_path = Path(db_file)
    if not db_path.exists():
        raise FileNotFoundError(f"データベースファイルが見つかりません: {db_file}")
    output_file = Path(output_file) if output_file else db_path.with_suffix('.fit')

    rows, gain = read_records(db_file)
    if not rows:
        raise ValueError("データベースにデータがありません")

    def fit_ts(ms):
        return int(round(ms / 1000)) - FIT_EPOCH_OFFSET

    w = FITWriter()
    start_ts = fit_ts(rows[0][0])
    end_ts = fit_ts(rows[-1][0])
    elapsed_s = max(end_ts - start_ts, 1)

    # file_id (0): type=4(activity), manufacturer=255(development), time_created
    w.message(0, 0, [(0, ENUM), (1, UINT16), (2, UINT16), (4, UINT32)],
              [4, 255, 0, start_ts])
    # event (21): timer start
    EVENT = [(253, UINT32), (0, ENUM), (1, ENUM)]
    w.message(1, 21, EVENT, [start_ts, 0, 0])

    # record (20)
    RECORD = [(253, UINT32), (0, SINT32), (1, SINT32), (2, UINT16), (3, UINT8),
              (4, UINT8), (5, UINT32), (6, UINT16), (7, UINT16), (13, SINT8)]
    speeds, hrs, cads = [], [], []
    for ms, lat, lon, alt, spd, dist, temp, hr, cad, pwr in rows:
        # 緯度経度: 1e-7度 -> semicircles
        lat_s = None if lat is None else int(round(lat / 1e7 * (2 ** 31) / 180))
        lon_s = None if lon is None else int(round(lon / 1e7 * (2 ** 31) / 180))
        # 高度: mm -> (m + 500) * 5
        alt_f = None if alt is None else clamp(int(round((alt / 1000 + 500) * 5)), 0, 0xFFFE)
        # 速度: 0.01 m/s -> 0.001 m/s
        spd_f = None if spd is None else clamp(spd * 10, 0, 0xFFFE)
        # 距離: m -> 0.01 m
        dist_f = None if dist is None else dist * 100
        temp_f = None if temp is None else clamp(int(round(temp / 10)), -127, 126)
        if spd is not None:
            speeds.append(spd_f)
        if hr:
            hrs.append(hr)
        if cad is not None:
            cads.append(cad)
        w.message(2, 20, RECORD, [fit_ts(ms), lat_s, lon_s, alt_f, hr or None,
                                  cad, dist_f, spd_f, pwr, temp_f])

    total_dist_cm = (rows[-1][5] or 0) * 100

    # event (21): timer stop_all
    w.message(1, 21, EVENT, [end_ts, 0, 4])

    # lap (19)
    LAP = [(253, UINT32), (2, UINT32), (7, UINT32), (8, UINT32), (9, UINT32),
           (0, ENUM), (1, ENUM), (254, UINT16)]
    w.message(3, 19, LAP, [end_ts, start_ts, elapsed_s * 1000, elapsed_s * 1000,
                           total_dist_cm, 9, 1, 0])

    # session (18)
    SESSION = [(253, UINT32), (2, UINT32), (7, UINT32), (8, UINT32), (9, UINT32),
               (5, ENUM), (6, ENUM), (0, ENUM), (1, ENUM),
               (14, UINT16), (15, UINT16), (16, UINT8), (17, UINT8),
               (18, UINT8), (19, UINT8), (22, UINT16), (23, UINT16),
               (25, UINT16), (26, UINT16), (254, UINT16)]
    avg_speed = int(total_dist_cm / 100 / elapsed_s * 1000)
    ascent = clamp(int(round(gain[0] / 1000)), 0, 0xFFFE) if gain and gain[0] else None
    descent = clamp(int(round(gain[1] / 1000)), 0, 0xFFFE) if gain and gain[1] else None
    w.message(4, 18, SESSION, [
        end_ts, start_ts, elapsed_s * 1000, elapsed_s * 1000, total_dist_cm,
        2, 0, 8, 1,                                   # sport=cycling, event=session/stop
        clamp(avg_speed, 0, 0xFFFE), max(speeds) if speeds else None,
        round(sum(hrs) / len(hrs)) if hrs else None, max(hrs) if hrs else None,
        round(sum(cads) / len(cads)) if cads else None, max(cads) if cads else None,
        ascent, descent, 0, 1, 0])

    # activity (34)
    w.message(5, 34, [(253, UINT32), (0, UINT32), (1, UINT16), (2, ENUM), (3, ENUM), (4, ENUM)],
              [end_ts, elapsed_s * 1000, 1, 0, 26, 1])

    w.save(output_file)

    print(f"変換完了: {output_file}")
    print(f"レコード数: {len(rows)}")
    print(f"継続時間: {elapsed_s}秒 ({elapsed_s / 60:.1f}分)")
    print(f"走行距離: {total_dist_cm / 100000:.2f} km")
    print(f"開始時刻: {datetime.fromtimestamp(rows[0][0] / 1000, tz=timezone.utc)}")
    print(f"終了時刻: {datetime.fromtimestamp(rows[-1][0] / 1000, tz=timezone.utc)}")
    if not any(r[9] is not None for r in rows):
        print("注意: パワーデータはありません")
    return output_file

if __name__ == "__main__":
    if len(sys.argv) > 1:
#        data_files = tuple(sys.argv[1:])
        data_files = tuple(
            p.strip() for arg in sys.argv[1:] for p in arg.split(",") if p.strip()
        )
        out_file = None#sys.argv[2] if len(sys.argv) > 2 else None

    else:
        data_files = select_file() or ()
        out_file = None

    print(data_files)
    for data_file in data_files:
        convert_db_to_fit(data_file, out_file)
