# 005資料模型

LowBar(date,low:Fraction,available_at)不可變，與收盤價Bar分開。日期唯一遞增、正數、同市場session，session.closed_at<=available_at<=cutoff。
Low映射可缺整檔或日期，核心保留缺漏診斷；未知symbol、重複日期、未來available_at是格式錯誤。每檔日曆同Market，不跨市場拼接。
ResearchLowInput回傳Market、lows映射、snapshot_id、quality；min／Low為零或close為零時留缺值，不偽造低點；低價大於收盤價拒絕。
Pivot輸出日期及精確分數low；compare結果包含兩基準點、參數、benchmark_state、逐股兩選點／原因／matches及matched_symbols。
status=complete代表足以判斷此研究請求，不代表價格口徑或全市場已驗證；incomplete時清單與所有matches為null，保留逐股原因。
