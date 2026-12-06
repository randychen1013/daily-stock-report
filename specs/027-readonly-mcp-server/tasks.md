# 實作與驗證任務追蹤（027 雲端純唯讀 MCP Server）

- [x] T001 釐清方案甲（100% 純唯讀、題材存 Hermes 端、無狀態網址交接）需求邊界並撰寫 `spec.md`、`plan.md`、`tasks.md` 供使用者審閱。
- [ ] T002 以 TDD 建立 `tests/test_mcp_server.py` 並實作 `src/daily_stock_report/mcp_server.py`（8 個純唯讀工具、`?mode=ro` 防護、三值邏輯保留、通用 `filters` 引擎、`stdio`／`--demo` CLI）。
- [ ] T003 以 TDD 建立 HTTP 端點安全測試並實作 `src/daily_stock_report/webapp/mcp_views.py` 與 `urls.py` 路由（未設 Token `404`、錯 Token `401`、拒絕 Cookie-only 驗證、非 POST `405`、Notification `202`、64KB 上限）。
- [ ] T004 以 TDD 擴充前端 Node 測試與 `chart-model.mjs`／`screener.mjs` 無狀態 Deep Link 解析（`symbols`、`label`、`mode`、`min_pr`、`sort`、`filters`、`rs_*`，確保 `skipDraftSave: true` 不覆蓋原草稿）。
- [ ] T005 新增 `docs/integrations/hermes-mcp-setup.md` 與 `docs/integrations/hermes-skill-daily-stock/SKILL.md`（含雲端 Hermes 串接、本地題材增量維護與 VCP 兩階段日 K 精算 SOP），並同步更新 `docs/requirements-summary.md`。
- [ ] T006 執行全套後端 `pytest`、前端 `check_frontend.sh`、Django `check`／`makemigrations --check` 與 `check_web_http.sh` 冒煙測試，更新交接紀錄並向使用者回報（待確認後再決定是否推送 Railway）。
