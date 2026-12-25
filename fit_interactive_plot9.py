import fitparse
import numpy as np
from math import radians, cos, sin, asin, sqrt
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import json
from datetime import datetime, timedelta
import webbrowser
import os
import sys
import glob

def is_colab():
  return (
      'COLAB_RELEASE_TAG' in os.environ
      or 'COLAB_BACKEND_VERSION' in os.environ
      or 'google.colab' in sys.modules
  )
def haversine(lon1, lat1, lon2, lat2):
    """
    2点間の距離を計算(メートル単位)
    """
    lon1, lat1, lon2, lat2 = map(radians, [lon1, lat1, lon2, lat2])
    dlon = lon2 - lon1
    dlat = lat2 - lat1
    a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlon/2)**2
    c = 2 * asin(sqrt(a))
    r = 6371000  # 地球の半径(メートル)
    return c * r

def semicircle_to_degrees(sc):
    return sc * (180.0 / 2**31)

def _select_files_colab() -> tuple[str, ...]:
  candidates = sorted(
      set(glob.glob('*.fit') + glob.glob('/content/**/*.fit', recursive=True))
  )
  if not candidates:
    print('.fit ファイルが見つかりません。左のファイルパネルから /content に')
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
        title="Select FIT files",
        initialdir=".",
        filetypes=[("FIT files", "*.fit"), ("All files", "*.*")],
    )
    root.destroy()
    return file_paths if file_paths else None


def fit_define(fit_name):
    # FITファイルを解析
    fitfile = fitparse.FitFile(fit_name)

    # トラックポイントを抽出
    trackpoints = []
    hrpoints = []
    elevations = []
    cadences = []
    timestamps = []
    for record in fitfile.get_messages('record'):
        v = record.get_values()
        # 位置情報がないレコードはスキップ
        if v.get('position_lat') is None or v.get('position_long') is None:
            continue
        lat = semicircle_to_degrees(v['position_lat'])
        lon = semicircle_to_degrees(v['position_long'])

        ele = v.get('enhanced_altitude', v.get('altitude'))
        hr = v.get('heart_rate')
#        hr = heartrate(fit_name)  # 心拍数を取得

        cadence = v.get('cadence')
        timestamp = v.get('timestamp')  # UTC (naive datetime)

        trackpoints.append((lat, lon))
        hrpoints.append(hr)
        elevations.append(ele)
        cadences.append(cadence)
        timestamps.append(timestamp)

    print(f"トラックポイント数: {len(trackpoints)}")

    # 開始日時を取得
    start_timestamp = None
    start_timestamp_jst = None
    if timestamps and timestamps[0]:
        start_timestamp = timestamps[0]
        # 日本時間に変換 (UTC+9)
        start_timestamp_jst = start_timestamp + timedelta(hours=9)

    # 各ポイント間の距離を計算
    distances = []
    for i in range(1, len(trackpoints)):
        lat1, lon1 = trackpoints[i-1]
        lat2, lon2 = trackpoints[i]
        dist = haversine(lon1, lat1, lon2, lat2)
        distances.append(dist)

    # 累積距離を計算
    cumulative_distance = np.cumsum([0] + distances)

    # サンプリング間隔を1秒と仮定して速度を計算(m/s)
    time_interval = 1.0  # 秒
    speeds = np.array(distances) / time_interval

    # 時間軸を作成
    time = np.arange(len(speeds)) * time_interval

    # 速度をkm/hに変換
    speeds_kmh = speeds * 3.6

    # データを準備
    hr_values = [hr if hr is not None else 0 for hr in hrpoints[1:]]
    ele_values = [ele if ele is not None else 0 for ele in elevations[1:]]
    cadence_values = [cad if cad is not None else 0 for cad in cadences[1:]]
    # Plotlyで4つのサブプロットを作成
    fig = make_subplots(
        rows=4, cols=1,
        shared_xaxes=True,
        vertical_spacing=0.05,
        subplot_titles=('速度 (km/h)', '心拍数 (bpm)', '標高 (m)', 'ケイデンス (rpm)')
    )

    # 速度グラフ
    fig.add_trace(
        go.Scatter(x=time, y=speeds_kmh, mode='lines', name='速度',
                   line=dict(color='#2563eb', width=2)),
        row=1, col=1
    )

    # 心拍数グラフ
    fig.add_trace(
        go.Scatter(x=time, y=hr_values, mode='lines', name='心拍数',
                   line=dict(color='#dc2626', width=2)),
        row=2, col=1
    )

    # 標高グラフ
    fig.add_trace(
        go.Scatter(x=time, y=ele_values, mode='lines', name='標高',
                   line=dict(color='#16a34a', width=2)),
        row=3, col=1
    )

    # ケイデンスグラフ
    fig.add_trace(
        go.Scatter(x=time, y=cadence_values, mode='lines', name='ケイデンス',
                   line=dict(color='#ca8a04', width=2)),
        row=4, col=1
    )

    # レイアウト設定
    fig.update_xaxes(title_text="時間 (秒)", row=4, col=1)
    fig.update_yaxes(title_text="速度 (km/h)", row=1, col=1)
    fig.update_yaxes(title_text="心拍数 (bpm)", row=2, col=1)
    fig.update_yaxes(title_text="標高 (m)", row=3, col=1)
    fig.update_yaxes(title_text="ケイデンス (rpm)", row=4, col=1)

    fig.update_layout(
        autosize=True,
        margin=dict(l=55, r=20, t=55, b=45),
        showlegend=False,
        title_text="FITデータ分析 - グラフをズーム/パンするとマップが連動します",
        hovermode='x unified',
        dragmode='zoom'  # ボックス選択でx・y両方向を拡大
    )
    fig.update_xaxes(fixedrange=False)
    fig.update_yaxes(fixedrange=False)

    # トラックポイントをJSONとして準備
    trackpoints_json = json.dumps([[pt[0], pt[1]] for pt in trackpoints])

    # マップの中心座標を計算
    center_lat = np.mean([pt[0] for pt in trackpoints])
    center_lon = np.mean([pt[1] for pt in trackpoints])

    stamp = start_timestamp_jst.strftime('%Y%m%d_%H%M') if start_timestamp_jst else 'unknown'
    # HTMLテンプレート
    html_template = f'''
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>{stamp}</title>
        <script src="https://cdn.plot.ly/plotly-4.3.0.min.js"></script>
        <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
        <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
        <style>
            @page {{ size: A4 landscape; margin: 0; }}
            * {{ margin: 0; padding: 0; box-sizing: border-box; }}
            body {{
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif;
                background-color: #e5e7eb;
                display: flex;
                justify-content: center;
                align-items: center;
                min-height: 100vh;
            }}
            .container {{
                display: flex;
                flex-direction: column;
                width: 297mm;
                height: 210mm;
                background-color: white;
                box-shadow: 0 4px 12px rgba(0,0,0,0.15);
                overflow: hidden;
            }}
            .header {{
                background: linear-gradient(135deg, #2563eb 0%, #1e40af 100%);
                color: white;
                padding: 8px 15px;
                flex-shrink: 0;
            }}
            .header h1 {{ margin: 0; font-size: 18px; font-weight: 600; }}
            .info {{
                padding: 5px 15px;
                background-color: #e0e7ff;
                border-bottom: 1px solid #c7d2fe;
                font-size: 11px;
                color: #4338ca;
                flex-shrink: 0;
            }}
            .content {{ display: flex; flex: 1; overflow: hidden; min-height: 0; }}
            .map-container {{ flex: 1; position: relative; border-right: 2px solid #ddd; }}
            .plot-container {{ flex: 1.2; position: relative; background-color: white; min-height: 0; }}
            #map {{ width: 100%; height: 100%; }}
            #plotly-div {{ width: 100%; height: 100%; }}
            .section-title {{
                position: absolute;
                top: 8px;
                left: 8px;
                background-color: rgba(255, 255, 255, 0.9);
                padding: 4px 10px;
                border-radius: 4px;
                font-weight: 600;
                font-size: 12px;
                color: #333;
                box-shadow: 0 1px 4px rgba(0,0,0,0.15);
                z-index: 1000;
                pointer-events: none;
            }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1>{stamp}</h1>
            </div>
            <div class="info">
                開始日時: {start_timestamp_jst.strftime('%Y年%m月%d日 %H:%M:%S') if start_timestamp_jst else 'N/A'} | 最大速度: {np.max(speeds_kmh):.2f} km/h | 平均速度: {np.mean(speeds_kmh):.2f} km/h | 総距離: {cumulative_distance[-1]/1000:.2f} km | 総時間: {time[-1]:.0f} 秒 ({time[-1]/60:.1f} 分)
            </div>
            <div class="content">
                <div class="map-container">
                    <div class="section-title">📍 ルートマップ</div>
                    <div id="map"></div>
                </div>
                <div class="plot-container">
                    <div class="section-title">📊 データグラフ</div>
                    <div id="plotly-div"></div>
                </div>
            </div>
        </div>
    
        <script>
            // トラックポイントデータ
            const trackpoints = {trackpoints_json};
            const timeInterval = {time_interval};
    
            // Leafletマップを初期化
            const map = L.map('map', {{
                dragging: true,
                scrollWheelZoom: true,
                zoomControl: true,
                doubleClickZoom: false,
                touchZoom: true,
                boxZoom: true,
                keyboard: true
            }}).setView([{center_lat}, {center_lon}], 13);
    
            // 国土地理院の地図タイル
            L.tileLayer('https://cyberjapandata.gsi.go.jp/xyz/std/{{z}}/{{x}}/{{y}}.png', {{
                attribution: '<a href="https://maps.gsi.go.jp/development/ichiran.html" target="_blank">国土地理院</a>',
                maxZoom: 18
            }}).addTo(map);
    
            // 全ルートを青色で描画
            const allRouteLayer = L.polyline(trackpoints, {{
                color: 'blue',
                weight: 4,
                opacity: 0.7
            }}).addTo(map);
    
            // ハイライト用のレイヤー
            let highlightLayer = null;
            let startMarker = null;
            let endMarker = null;
    
            // マップを更新する関数
            function updateMap(xMin, xMax) {{
                if (highlightLayer) {{
                    map.removeLayer(highlightLayer);
                }}
                if (startMarker) {{
                    map.removeLayer(startMarker);
                }}
                if (endMarker) {{
                    map.removeLayer(endMarker);
                }}
    
                // 時間インデックスに変換
                const startIdx = Math.max(0, Math.floor(xMin / timeInterval));
                const endIdx = Math.min(trackpoints.length - 1, Math.ceil(xMax / timeInterval) + 1);
    
                // 選択範囲のトラックポイントを抽出
                const highlightPoints = trackpoints.slice(startIdx, endIdx);
    
                if (highlightPoints.length > 0) {{
                    // 赤色でハイライト
                    highlightLayer = L.polyline(highlightPoints, {{
                        color: 'red',
                        weight: 6,
                        opacity: 0.9
                    }}).addTo(map);
    
                    // 開始マーカー
                    startMarker = L.marker(highlightPoints[0], {{
                        icon: L.icon({{
                            iconUrl: 'https://raw.githubusercontent.com/pointhi/leaflet-color-markers/master/img/marker-icon-2x-green.png',
                            shadowUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/0.7.7/images/marker-shadow.png',
                            iconSize: [25, 41],
                            iconAnchor: [12, 41],
                            popupAnchor: [1, -34],
                            shadowSize: [41, 41]
                        }})
                    }}).addTo(map).bindPopup(`開始: ${{startIdx}}s`);
    
                    // 終了マーカー
                    endMarker = L.marker(highlightPoints[highlightPoints.length - 1], {{
                        icon: L.icon({{
                            iconUrl: 'https://raw.githubusercontent.com/pointhi/leaflet-color-markers/master/img/marker-icon-2x-red.png',
                            shadowUrl: 'https://cdnjs.cloudflare.com/ajax/libs/leaflet/0.7.7/images/marker-shadow.png',
                            iconSize: [25, 41],
                            iconAnchor: [12, 41],
                            popupAnchor: [1, -34],
                            shadowSize: [41, 41]
                        }})
                    }}).addTo(map).bindPopup(`終了: ${{endIdx}}s`);
    
                    // マップの表示範囲を調整
                    map.fitBounds(highlightLayer.getBounds(), {{padding: [20, 20]}});
                }}
            }}
    
            // マップを全体表示に戻す（ハイライトとマーカーを削除）
            function resetMap() {{
                if (highlightLayer) {{
                    map.removeLayer(highlightLayer);
                    highlightLayer = null;
                }}
                if (startMarker) {{
                    map.removeLayer(startMarker);
                    startMarker = null;
                }}
                if (endMarker) {{
                    map.removeLayer(endMarker);
                    endMarker = null;
                }}
                map.fitBounds(allRouteLayer.getBounds(), {{padding: [20, 20], animate: false}});
            }}
    
            // プロットを全体表示に戻す（全軸をオートスケール）
            function resetPlot() {{
                const update = {{}};
                Object.keys(plotlyDiv.layout).forEach(function(k) {{
                    if (/^[xy]axis\\d*$/.test(k)) {{
                        update[k + '.autorange'] = true;
                    }}
                }});
                Plotly.relayout(plotlyDiv, update);
            }}
    
            // 初期表示
            map.fitBounds(allRouteLayer.getBounds(), {{padding: [20, 20]}});
    
            // Plotlyグラフを描画
            const plotlyData = {fig.to_json()};
            const plotlyDiv = document.getElementById('plotly-div');
    
            Plotly.newPlot('plotly-div', plotlyData.data, plotlyData.layout, {{
                responsive: true,
                doubleClick: 'reset'
            }}).then(function() {{
                // Plotlyのrelayoutイベントを監視
                plotlyDiv.on('plotly_relayout', function(eventData) {{
                    console.log('relayout:', eventData);
    
                    // X軸の範囲が変更された場合
                    if (eventData['xaxis.range[0]'] !== undefined && eventData['xaxis.range[1]'] !== undefined) {{
                        const xMin = eventData['xaxis.range[0]'];
                        const xMax = eventData['xaxis.range[1]'];
                        updateMap(xMin, xMax);
                    }}
                    // オートスケール（リセット）の場合
                    else if (eventData['xaxis.autorange']) {{
                        resetMap();
                    }}
                }});
    
                // プロット上のダブルクリック: マップもリセット
                plotlyDiv.on('plotly_doubleclick', function() {{
                    console.log('Plot double-clicked: resetting map');
                    resetMap();
                }});
            }});
    
            // マップ上のダブルクリック: マップとプロットの両方をリセット
            map.getContainer().addEventListener('dblclick', function() {{
                resetPlot();
                resetMap();
            }}, true);
        </script>
    </body>
    </html>
    '''
    return html_template, speeds_kmh, cumulative_distance, time, start_timestamp_jst

if __name__ == '__main__':
    if len(sys.argv) > 1:
        data_files = tuple(
          p.strip() for arg in sys.argv[1:] for p in arg.split(",") if p.strip()
        )
#        data_files = tuple(sys.argv[1:])
    else:
        data_files = select_file()  # or filedialog.askopenfilenames(...)

    for data_file in data_files:
        html_template, speeds_kmh, cumulative_distance, time, start_timestamp_jst = fit_define(data_file)
        stamp = start_timestamp_jst.strftime('%Y%m%d_%H%M') if start_timestamp_jst else 'unknown'
        print(f"開始時間: {stamp}")
        output_file = 'OUT' + stamp + '.html'

        with open(output_file, 'w', encoding='utf-8') as f:
            f.write(html_template)
        print(f"保存完了: {output_file}")
        print("統計情報:")
        print(f"最大速度: {np.max(speeds_kmh):.2f} km/h")
        print(f"平均速度: {np.mean(speeds_kmh):.2f} km/h")
        print(f"総距離: {cumulative_distance[-1]/1000:.2f} km")
        print(f"総時間: {time[-1]:.0f} 秒 ({time[-1]/60:.1f} 分)\n")
