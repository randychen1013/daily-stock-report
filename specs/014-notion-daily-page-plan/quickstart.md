# 每日Notion頁面預覽

登入本機網站→設定→更新清單→執行紀錄→預覽Gmail／LINE／Notion。Notion區為每日頁面標題／來源及TW／US完整表格，未知與未定／0檔分開。這是目的地無關預覽，不會真正寫入Notion。

純API：`from daily_stock_report.notifications import notion_daily_page_plan`；傳入build_report產生的結構化Report。回傳page內容與各市場table.create／append_batches，契約見contracts/notion-page.md。無parent／token／page_id，未來transport須綁定授權母頁並保存各階段回傳id，不猜測create-page children IDs，不盲目重送。

`uv run --locked pytest tests/test_notion_daily_page.py tests/test_report_previews.py`；完整`sh scripts/check.sh`。舊Report(subject,text)與文字三格式仍可用，缺結構者不能建立每日頁面計畫。
