# 本機操作

`uv run --locked stock-report-web migrate --noinput`後啟動本機伺服器。登入→既有設定→更新我的股票清單→執行詳情。其他成員能看歷史但不能更新，同日相同結果沿用。

`uv run --locked stock-report-web run_saved_strategies`一次執行有效成員設定；先看not_ready／conflicts，不要以有紀錄當作已投遞。此命令不下載行情也不安裝排程。

驗證：`uv run --locked pytest tests/test_saved_runs.py`、`sh scripts/check.sh`；demo伺服器執行`scripts/smoke_web.py --port 8765`；隔離CI HTTP用`sh scripts/check_web_http.sh`。測試帳密只從忽略的私有state檔讀取。
