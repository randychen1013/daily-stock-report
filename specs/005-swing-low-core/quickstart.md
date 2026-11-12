# 005操作

所有數值是研究請求，沒有自動預設或保存。

```sh
uv run --locked stock-report swing-research data/local/finmind-pilot-20261111 --market US --benchmark QQQ --first 2026-07-29 --second 2026-11-05 --left 2 --right 2 --radius 3
```

這組已下載資料的基準前提通過，但radius3的完整個股窗口尚未到齊，預期退出1、status=incomplete、清單null；明示改radius2可完成研究比較。這不會替你保存或採用任何正式預設。證據見validation.md。

```python
from daily_stock_report.market_data import build_research_low_input
from daily_stock_report.swings import compare_swing_lows
from datetime import date

source = build_research_low_input("data/local/finmind-pilot-20261111", "US")
result = compare_swing_lows(source.market, source.lows, "QQQ", date(2026, 7, 29), date(2026, 11, 5), left=2, right=2, radius=3)
```

資料不完整時不發確定清單，必要窗口未到齊會等待確認；本機研究尚非設定頁、正式策略或每日排程。
