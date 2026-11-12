# 組合預覽

先有004下載的本機資料。此增量是套件API；不是新增網頁或命令列子命令。

```python
from datetime import date
from daily_stock_report import parse_snapshot
from daily_stock_report.market_data import build_research_snapshot, build_research_low_input
from daily_stock_report.preview import SwingRule, preview

path = "data/local/finmind-pilot-20261111"
base = build_research_snapshot(path)
low = build_research_low_input(path, "US")
assert low.snapshot_id == base.snapshot["snapshot_id"]
result = preview(parse_snapshot(base.snapshot),
    swing_rules={"US": SwingRule("QQQ", date(2026,7,29), date(2026,11,5), 2,2,3)},
    lows={"US": low.lows})
```

上例US等待確認；TW低點未啟用，仍使用原RS／均線結果。明示改radius2可完成研究交集，不自動保存設定。來源口徑、樣本及授權限制沿用004／005。
