# Daily Stock Report

台股與美股選股專案。第一個可執行增量是**離線計算核心**，以明示虛構資料驗證主 RS、RS 線與均線條件。
這不是完整日用產品，示例不是行情或投資推薦。

## 開始使用

需要 uv；專案固定 Python 3.14.10。

```sh
uv sync --locked
uv run --locked stock-report demo
uv run --locked stock-report demo --snapshot > /tmp/stock-report-demo.json
uv run --locked stock-report screen /tmp/stock-report-demo.json
sh scripts/check.sh
```

`demo` 用固定虛構日曆及價格，TW／US 各四股及一個指數。四股 RS 預期為 1、33、66、99。
`demo --snapshot` 可查看完整輸入；`screen` 只讀指定本機 JSON，不下載、不修改資料、不發通知。
正常完成含零結果 exit 0，資料不完整 exit 1，格式／設定錯誤 exit 2。報告 stdout、錯誤 stderr。

## 計算與 API

主 RS 使用從當日回看的 63／126／189／252 交易日累積報酬，原權重 40／20／20／20。
上市歷史不足時，只取已具備的完整窗口，按原權重比例歸一化後，與同市場其他股票一起排名。
最短窗口需要 64 個日收盤價。供應商漏資料不能當成新股或自動縮短公式。
排序分數以 12 位半入，百分位映射到 1–99；原始加權報酬不是 RS 評分。

RS 線為股票／同市場基準，252 個交易日比值可選觸及前高或嚴格突破。
均線條件為 `close > SMA50 > SMA150 > SMA200`；不足／不符合／關閉分開呈現。
採拆股等股本事件調整的價格報酬，現金股利不再投入；快照宣告口徑，核心不驗證供應商調整因子。

```python
from daily_stock_report import load_snapshot, screen, report_to_dict

report = screen(load_snapshot("/tmp/stock-report-demo.json"))
result = report_to_dict(report)
```

模組責任、輸入格式、版本、時間與錯誤契約見
[core-api.md](specs/003-offline-screening-core/contracts/core-api.md) 及
[data-model.md](specs/003-offline-screening-core/data-model.md)。
報告包含母體／日曆／規則版本、逐股期間／權重／狀態與 `matched_symbols`。
只驗證宣告快照，並不證明真實交易日曆或全市場完整性。缺必要來源資料時，該市場評分與符合清單被阻擋，另一市場可獨立完成。

## 測試與後續

`scripts/check.sh` 執行鎖檔同步、行為測試與套件建置。計算與輸入驗證採 TDD，驗收案例涵蓋正常、拒絕與資料不足。
既有 Python 3.9 環境保留於忽略的 `.venv-python39-backup-20261112/`；新的 `.venv/` 用 3.14.10。

尚待完成：低點判定／選點、正式行情與授權、帳號及唯讀分享、設定預覽保存、網頁／Android、同步圖表、Gmail／Notion／LINE、遠端 CI/CD 與手機測試／正式環境。
完整需求見 [需求摘要](docs/requirements-summary.md)，開發原則見 [constitution](.specify/memory/constitution.md)。
