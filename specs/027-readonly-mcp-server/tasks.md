# 實作與驗證任務追蹤（027 雲端純唯讀 MCP Server）

- [x] T001 釐清方案甲（100% 純唯讀、題材存 Hermes 端、無狀態網址交接）需求邊界，並完成紅隊風險審查強化 `spec.md`、`plan.md`、`tasks.md`（排除 `pyproject.toml` 鎖檔異動、補齊 `.mjs` 快取版號防白屏、Gunicorn 限流與 50 檔日 K 上限、`demo` 模式防 `500` 及零 `screener.html` 結構修改）。
- [ ] T002 以 TDD 建立 `tests/test_mcp_server.py` 並實作 `src/daily_stock_report/mcp_server.py`（8 個純唯讀工具、`?mode=ro` 防護、三值邏輯保留、通用 `filters` 引擎、`symbols` 快速路徑 RS 比較、50 檔日 K 上限與 `python -m daily_stock_report.mcp_server --demo` CLI）。
- [ ] T003 以 TDD 建立 HTTP 端點安全與限流測試並實作 `src/daily_stock_report/webapp/mcp_views.py` 與 `urls.py` 路由（未設 Token `404`、錯 Token／Cookie-only `401`、非 POST `405`、Notification `202`、超頻 `429`、`demo`/未配置狀態防 `500`、64KB 上限）。
- [ ] T004 以 TDD 擴充前端 Node 測試與 `chart-model.mjs`／`screener.mjs` 無狀態 Deep Link 解析（不改 `screener.html`、複用既有 `applyConfig` 與 `#preset-status`、確保 `skipDraftSave: true` 不覆蓋原草稿，並同步升版全部 `.mjs` 內部 `?v=` 版號與建立一致性測試）。
- [ ] T005 新增 `docs/integrations/hermes-mcp-setup.md`（明確規範雲端走公開 HTTPS 網址避開 `ALLOWED_HOSTS`/`301` 內網陷阱）與 `docs/integrations/hermes-skill-daily-stock/SKILL.md`。
- [ ] T006 執行全套後端 `pytest`、前端 `check_frontend.sh`、Django `check`／`makemigrations --check` 與 loopback HTTP 冒煙驗證，更新交接紀錄並向使用者回報（待確認後再決定是否推送 Railway）。
