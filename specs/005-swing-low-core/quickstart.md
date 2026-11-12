# 005操作

所有數值是研究請求，沒有自動預設或保存。

```sh
uv run --locked stock-report swing-research data/local/finmind-pilot-20261111 --market US --benchmark QQQ --first 2026-07-30 --second 2026-11-06 --left 2 --right 2 --radius 3
```

以上日期只示範命令，須檢查benchmark_state與確認狀態，不能當作已驗證有效低點或推薦。真實驗證日期與結果見validation.md。

```python
from daily_stock_report.market_data import build_research_low_input
from daily_stock_report.swings import compare_swing_lows
from datetime import date

source = build_research_low_input("data/local/finmind-pilot-20261111", "US")
result = compare_swing_lows(source.market, source.lows, "QQQ", date(2026, 7, 30), date(2026, 11, 6), left=2, right=2, radius=3)
```

資料不完整時不發確定清單，必要窗口未到齊會等待確認；本機研究尚非設定頁、正式策略或每日排程。
