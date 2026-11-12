# 操作與邊界

本機登入→設定→更新股票清單→執行紀錄→「預覽 Gmail／LINE／Notion 報表」。所有成員唯讀可看，不連接收件帳號，不發送。舊版run保持舊名稱／結果。

純套件：`from daily_stock_report.notifications import build_report, gmail_preview, line_batches, notion_batches`，輸入見contracts/reports.md。Gmail無From／To；LINE無to；Notion無parent，只是格式內容，不能當已接通服務。

`uv run --locked pytest tests/test_notification_reports.py tests/test_report_previews.py`；`sh scripts/check.sh`；實際HTTP在合成demo使用`scripts/smoke_web.py --port 8765`。對外發送、Notion表格形狀、收件人授權與隔離、重試／去重仍待後續。
