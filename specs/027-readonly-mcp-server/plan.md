# 實作技術計畫（027 雲端純唯讀 MCP Server — 風險強化版）

在不改動既有計算邏輯、**不修改 `pyproject.toml`／`uv.lock`／`Dockerfile`**、不新增第三方套件、且不產生任何 Django Migration 的前提下，兼顧最小爆炸半徑與流暢手機體驗：

- **零外部依賴、零鎖檔異動之 MCP 核心（`src/daily_stock_report/mcp_server.py`）**：
  - 使用 Python 標準庫實作 JSON-RPC 2.0 協議分派（`initialize`、`notifications/initialized`、`ping`、`tools/list`、`tools/call`）與嚴格輸入驗證。
  - 複用既有 `web_bundle.py`（`resolve_bundle_path`、`load_screener_version`、`load_screener_overview`、`load_bundle_rs_comparison`、`_connect_readonly`）；當 `compare_relative_strength` 帶有 `symbols` 白名單時僅查詢指定代碼之日 K（全市場路徑另附 16 組記憶體 LRU 快取），`get_stock_candles` 支援單次 `<= 200` 檔 × `<= 120` 根以完整涵蓋初篩強勢股池。
  - CLI／面試離線模式直接以 `python -m daily_stock_report.mcp_server --demo` 啟動，**完全不觸碰 `pyproject.toml` 與 `uv.lock`**，杜絕 `uv sync --locked`／`--frozen` 部署失敗風險。
- **Django 無狀態 Streamable HTTP 端點（`src/daily_stock_report/webapp/mcp_views.py` ＋ `urls.py` 單行路由）**：
  - 掛載 `re_path(r"^mcp/?$", mcp_views.mcp_endpoint, name="mcp-endpoint")`。
  - 標註 `@login_not_required` 與 `@csrf_exempt`，強制只認環境變數 `STOCK_REPORT_MCP_TOKEN`（長度 `>= 32`，`hmac.compare_digest` 常數時間驗證），未設定回 `404`、驗證失敗或僅帶 Cookie 回 `401`、非 `POST` 回 `405`、JSON-RPC notification 回 `202`、超頻回 `429`（保護 `2 workers × 4 threads` Gunicorn 看盤資源），並安全處理 `STOCK_REPORT_SOURCE == "demo"` 或未就緒狀態（絕不因 `STOCK_REPORT_OUTPUT_DIR = None` 拋出 `500`）。
- **看盤前端無狀態 URL 深連結與預設隱藏返回條（`chart-model.mjs` ＋ `screener.mjs` ＋ `screener.html` 單行 `hidden` 橫幅）**：
  - 於 `screener.html` 左側清單區新增預設 `hidden` 的 `#external-filter-banner`（含「✕ 返回全部」按鈕，無外部參數時完全隱藏不影響既有版面）；於 `chart-model.mjs` 純新增 `parseScreenerUrlOverrides(searchStr)`、`buildScreenerDeepLink(...)` 與 `filterScreenerStocks` 之選填 `symbols` 白名單過濾。
  - 於 `screener.mjs` 僅在 `location.search` 帶有新增深連結參數時，以 `skipDraftSave: true` 套用並顯示 `#external-filter-banner`；無新增參數時執行路徑與現行版本 100% 一致。
  - **強制同步升版所有 `.mjs` 內部匯入版號（`?v=20261206`）**，防止瀏覽器快取舊版 `chart-model.mjs` 造成匯入語法錯誤白屏。
- **回滾保證與完整驗證閘門（遵循憲章原則 II、VI、VII）**：
  - 因零資料庫 Migration、零快取格式變更、零套件鎖檔變更，任何時刻皆可單一 `git revert` 無損回退。
  - 精確平台剩餘配額不可直接讀取，採小步可驗證交付：通過全套 `pytest`、`sh scripts/check_frontend.sh`、`.mjs` 匯入版號一致性檢查、`stock-report-web check`、`makemigrations --check --dry-run` 與真實 loopback HTTP 冒煙測試後先向使用者回報，待確認後才推送 `origin`。
