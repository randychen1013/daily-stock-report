# 實作與驗證任務追蹤（027 雲端純唯讀 MCP Server）

- [x] T001 釐清方案甲（100% 純唯讀、題材存 Hermes 端、無狀態網址交接）需求邊界，完成紅隊風險審查與 UX 微調定案 `spec.md`、`plan.md`、`tasks.md`（零 `pyproject.toml` 異動、同步 `.mjs` 快取版號、200 檔日 K 上限、RS 快取＋限流、`demo` 模式防 `500` 與預設 `hidden` 返回提示條）。
- [x] T002 以 TDD 建立 `tests/test_mcp_server.py` 並實作 `src/daily_stock_report/mcp_server.py`（8 個純唯讀工具、`?mode=ro` 防護、三值邏輯保留、通用 `filters` 引擎、`symbols` 快速路徑＋16 組 LRU 快取 RS 比較、200 檔日 K 上限與 `python -m daily_stock_report.mcp_server --demo` CLI）。
- [x] T003 以 TDD 建立 HTTP 端點安全與限流測試並實作 `src/daily_stock_report/webapp/mcp_views.py` 與 `urls.py` 路由（未設 Token `404`、錯 Token／Cookie-only `401`、非 POST `405`、Notification `202`、一般 60/分與全市場 RS 30/分超頻 `429`、`demo`/未配置狀態防 `500`、64KB 上限）。
- [x] T004 以 TDD 擴充前端 Node 測試與 `chart-model.mjs`／`screener.mjs`／`screener.html` 無狀態 Deep Link 解析（左側清單頂部預設 `hidden` 之 `#external-filter-banner` 含返回按鈕、`skipDraftSave: true` 不覆蓋原草稿，並同步升版全部 `.mjs` 內部 `?v=` 版號）。
- [x] T005 新增 `docs/integrations/hermes-mcp-setup.md`（明確規範雲端走公開 HTTPS 網址避開 `ALLOWED_HOSTS`/`301` 內網陷阱）與 `docs/integrations/hermes-skill-daily-stock/SKILL.md`。
- [x] T006 執行全套後端 `pytest`（1,143 passed）、前端 `check_frontend.sh`（32 passed）、Django `check`／`makemigrations --check` 與 loopback HTTP 冒煙驗證，更新交接紀錄並向使用者回報（待確認後再決定是否推送 Railway）。
