# Latest Relay Handoff（所有 Agent 開工必讀此置頂區）

- **Updated at**: `2026-11-19T23:37+08:00`
- **Last Agent**: `Antigravity`（修復前端兩項實測問題：桌面滿版深色看盤去白邊＋`/sectors/` 跳轉 `/screener/?sector=...` 卡住載入中，並推送部署至 Railway）
- **Branch / Latest Commit**: `main`；見 `git log -1`（緊接 `e975cc9` 後提交前端修復並推送 `origin/main` 觸發 CI 與 Railway Wait-for-CI 自動部署）。待審重構 `chore/maintainability-refactor`（`48ac4ec`）完全未動。
- **Completed Scope (Frontend UI & Sector Deep-Link Fix)**:
  - **去白邊滿版深色工作區（`webapp/static/webapp/app.css`）**：將 `html:has(.market-workspace)`、`body:has(.market-workspace)`、`main.wide-main` 與 `footer` 的滿版深色 `#0b141e` 無側邊留白樣式延伸至全桌面尺寸（對齊 `.top` 導覽列 `padding: 14px 24px`），消除寬螢幕看盤／族群統計／自選清單左右與底部白邊，保留平板與手機響應式內距，非工作區頁面（登入／密碼／圖表）不受影響。
  - **修復族群統計點入看盤卡住（`webapp/static/webapp/screener.mjs`）**：根因為使用者已有 `localStorage` 草稿或預設條件組合時，由 `/sectors/` 帶 `?sector=...` 跳轉會呼叫 `applyConfig(..., { applySector: false, applyFilters: false, runRemote: false })`，因跳過 `if (applyFilters)` 區塊導致從未呼叫 `updateList()`，畫面永久卡在「載入中／載入標的」。已抽出 `resolveScreenerHydrationPlan` 與 `hydrateInitialScreenerView`，讓 `applyConfig` 明確回傳 `{ applied, listUpdated }`，凡未更新清單即必走 `renderMeta(); updateList({ skipDraftSave: true })`；同步更新 `specs/026-daily-screener-website/spec.md` 與 `tests/chart_model.test.mjs`（4 情境回歸測試）。
- **Live Cloud & Local Data State（雙邊實盤一致，本輪未觸動快取）**:
  - Railway `/data/local/` 與本機 Mac `data/local/` 均已同步至 TW `2026-11-19`（2,724 檔、364 ETF、`0050` 339 根）／US `2026-11-18`（12,213 檔、`GM`/`EP`/`ITGR`/`CMS`/`PCG` 全數恢復，三張核心表 SHA-256 100% 一致）；Mac `launchd` `local.daily-stock-report.sync`（`09:00`/`16:00`/`18:00`/`20:30` 台北）已啟用，Railway 排程（`08:30`/`15:30`/`17:30`）正常待命。**切勿刪除本機或雲端快取**。
- **Verification (After Last Edit)**:
  - `sh scripts/check.sh`：**1,107 Python tests passed in 7.86s**＋Django `check`（0 issues）＋`makemigrations --check --dry-run`（`No changes detected`）＋`check_frontend.sh`（**24 JS tests passed in 63.98ms**，含新深連回歸測試）＋`uv build`，exit 0。
  - `STOCK_REPORT_STATE_DIR=/tmp/daily-stock-http-ui-20261119 STOCK_REPORT_SMOKE_PORT=8777 sh scripts/check_web_http.sh`：`"status": "passed"`（11 項端點／認證／篩選／自選冒煙全過，暫存目錄已清除）。
  - `git diff --check`：0 錯誤；推後將確認 Railway 新部署 `[SUCCESS]` 與 `/healthz/`、`app.css`/`screener.mjs` `200`。
  - **未驗證**：真實桌面瀏覽器實機視覺驗收與次日 `08:30`/`09:00` 跨日排程接力。
- **Next / Constraints**:
  1. 請使用者重新整理 Railway 網站確認看盤滿版深色無白邊，以及從「族群統計」點選任意族群能立即載入標的清單與 K 線圖。
  2. 嚴守不可併發 Fugle/Massive 抓價 worker；待審重構 `chore/maintainability-refactor`（`48ac4ec`）未獲明確批准前不可動。
