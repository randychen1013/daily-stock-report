# Hermes 新專案交接

這份文件供開發交接。本機可以直接讀股票專案的文件，或把所需的分工和驗收步驟整理進 Hermes 自己的 repo。雲端 Hermes 只需要股票站公開的 HTTPS `/mcp/` URL 和 MCP Bearer Token。股票站在 Railway 讀取自己的快照，本機路徑、股票 repo 和 SQLite 都不需要掛到 Hermes 的部署環境。

## 分工

- 股票專案維護行情抓取、快照更新、指標、股票網站、唯讀 MCP 與看盤連結。交接時的最近已驗證正式程式版本為 `34acd96`。權威契約見 [027 規格](../../specs/027-readonly-mcp-server/spec.md) 與 [實作](../../src/daily_stock_report/mcp_server.py)。
- Hermes 新專案維護 MCP 客戶端設定、自然語言查詢、研究流程、自有題材與狀態，日後由同一專案接 Telegram。兩個專案各自管理 Git 與部署。正式整合依賴股票站公開 HTTPS `/mcp/` 的唯讀介面。合成資料測試可獨立使用股票專案的 demo server。
- 股票站與 Hermes 以獨立的 MCP Bearer 憑證連線。憑證經各自執行環境的秘密設定提供，Git、提示詞與驗收紀錄只記變數名稱。

## 首輪待辦

- [ ] 在 Hermes 新專案根目錄的 `AGENTS.md` 記下兩邊分工，並在 Hermes repo 保留去除秘密的設定範例與驗收步驟。從 Hermes 新專案目錄啟動 Hermes。
- [ ] 如需本機離線驗收，依 [串接指南](hermes-mcp-setup.md) 第 5 節使用 `python -m daily_stock_report.mcp_server --demo` 作為 stdio server。透過 Hermes 查 `tools/list`，跑 `get_pipeline_status`、`describe_screener_schema` 和一次 `screen_stocks`。在回答中帶出工具回傳的 `as_of` 和 `deep_link`，並驗證零筆能和查詢失敗區分。合併多次查詢結果前核對 `source_id`。
- [ ] 參考 [股票研究技能範本](hermes-skill-daily-stock/SKILL.md)。採用前以 `tools/list` 和 schema 核對實際參數。`screen_stocks` 單次最多 100 筆。
- [ ] 正式 Bearer 配置就緒後，用實際 Hermes 版本對公開 HTTPS `/mcp/` 驗收工具清單、一次唯讀查詢與看盤連結。記錄日期、版本、已測項目和待解問題。股票專案 [T008](../../specs/027-readonly-mcp-server/tasks.md) 仍待驗收。最近紀錄只有未帶憑證請求回 `404` 的證據，正式授權連線尚未確認。
- [ ] 後續在 Hermes 專案接 Telegram，使用同一條已驗證的查詢流程。以允許的帳號私聊驗收查詢結果、行情日期和看盤連結。

## 跨專案交接

Hermes 設定、研究邏輯與 Telegram 問題由 Hermes 專案處理。工具 schema、行情快照、指標或看盤連結問題交由股票專案處理。需要另一邊接手時，在負責的 repo 留一張 issue 或一筆 Git 交接，提供 Hermes 版本、股票端版本（若已知）、工具名、移除敏感資料的輸入、輸出或錯誤碼、預期行為，及 `as_of`／`source_id`（若有）。讓接手方可重現後，再以驗收結果與 commit 或 issue 連結回覆。Hermes 專案的開發工作只寫自己的工作樹。
