# 離線核心驗證指南

這是實作後的驗證契約，完成狀態見 tasks.md。示例為虛構資料。

```sh
uv sync --locked
uv run --locked stock-report demo
uv run --locked stock-report demo --snapshot > /tmp/stock-report-demo.json
uv run --locked stock-report screen /tmp/stock-report-demo.json
uv run --locked pytest
sh scripts/check.sh
```

TW／US 各四股，H=64／127／190／253；raw=30%、36⅔%、45%、56%，RS=1／33／66／99。
預設 RS≥85、SMA、RS 線觸及／創高，各市場完整歷史示例符合。連跑兩次一致。
刪必要序列使該市場不完整、停止評分，另一市場不受影響；exit 1。
無效價格、未知欄位／版本或未來資料：stderr JSON 錯誤、exit 2；正常完成含零檔 exit 0。

uv build 後把 wheel 裝入乾淨暫存環境，stock-report demo 必須與開發版一致。
格式見 [契約](contracts/core-api.md)。本輪不含正式行情、低點、帳號／設定、網頁／Android、通知或部署。
