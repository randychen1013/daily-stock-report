# 實作技術計畫（027 雲端純唯讀 MCP Server）

在不改動既有計算邏輯、不新增第三方套件、不產生任何 Django Migration 的前提下，以高內聚、低耦合的純增量模組擴充系統：

- **零外部依賴 MCP 核心（`src/daily_stock_report/mcp_server.py`）**：
  - 使用 Python 標準庫實作 JSON-RPC 2.0 協議分派（`initialize`、`notifications/initialized`、`ping`、`tools/list`、`tools/call`）與嚴格輸入驗證。
  - 直接複用既有 `web_bundle.py`（`resolve_bundle_path`、`load_screener_version`、`load_screener_overview`、`load_bundle_rs_comparison`、`_connect_readonly`）與 Python 版通用條件過濾器（100% 對齊 `chart-model.mjs` 之 `matchesScreenerCondition` 與 `sortScreenerStocks` 語意），確保 MCP 與網站篩選結果分毫不差。
  - 內建 `stdio` 迴圈與 `--demo` 合成快照啟動支援（註冊於 `pyproject.toml` `[project.scripts]` 之 `stock-report-mcp`）。
- **Django 無狀態 Streamable HTTP 端點（`src/daily_stock_report/webapp/mcp_views.py` ＋ `urls.py` 單行路由）**：
  - 掛載 `re_path(r"^mcp/?$", mcp_views.mcp_endpoint, name="mcp-endpoint")`。
  - 標註 `@login_not_required` 與 `@csrf_exempt`，強制只認環境變數 `STOCK_REPORT_MCP_TOKEN`（長度 `>= 32`，`hmac.compare_digest` 常數時間驗證），未設定回 `404`、驗證失敗回 `401`、非 `POST` 回 `405`、JSON-RPC notification 回 `202`，並套用 `private, no-store` 與 `64 KB` 請求上限。
- **看盤前端無狀態 URL 深連結（`chart-model.mjs` ＋ `screener.mjs` ＋ `screener.html` 輕量提示列）**：
  - 於 `chart-model.mjs` 純新增純函式 `parseScreenerUrlOverrides(searchStr)` 與 `buildScreenerDeepLink(...)`（方便雙端共用與 Node 單元測試），擴充 `filterScreenerStocks` 支援選填 `symbolSet`。
  - 於 `screener.mjs` 初始化時檢查 `urlOverrides`：有外部參數時以 `skipDraftSave: true` 單次套用並顯示外部清單提示列與「清除外部清單」按鈕；無外部參數時 100% 維持既有草稿／預設 Preset 流程。
- **測試與資源評估（遵循憲章原則 II 與 VII）**：
  - 精確平台剩餘配額不可直接讀取，採保守分階段交付：全部工作拆為 5 個可獨立驗證的小增量（後端核心 TDD → HTTP 端點 TDD → 前端深連結 TDD → Hermes `SKILL.md` 與文件 → 全套回歸驗證），預估總開發與驗證工時約 3–4 小時，保留充足測試與收尾餘裕。
  - 執行完整 `pytest`、`sh scripts/check_frontend.sh`、`stock-report-web check`、`makemigrations --check --dry-run` 與 `sh scripts/check_web_http.sh` 驗證通過後，先停留在本地分支／`main` 向使用者回報，待使用者明確指示後才推送 `origin` 部署 Railway。
