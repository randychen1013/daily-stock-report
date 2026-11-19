# Latest Relay Handoff（所有 Agent 開工必讀此置頂區）

- **Updated at**: `2026-11-19T22:10+08:00`
- **Last Agent**: `Antigravity`（依使用者拍板完成全專案「只做減法」瘦身：Tier 1–4＋矛盾 #1–#8＋DB 遷移 `0008`）
- **Branch / Latest Commit**: `main`（FF 合併 `chore/codebase-slimming`）；程式／測試／規格瘦身 commit **`d857035`**（386 檔變更、`+629 / -19,891` 行、刪 306 檔），本交接與對話紀錄提交見 `git log -1`。**尚未 `git push` 至 `origin/main`**；Railway 線上仍為 `b3d855f`（T014 後 TW 2,724 / US 12,201 / TW ETF 364 / `0050` 337 根）。待審重構 `chore/maintainability-refactor`（`48ac4ec`）完全未動。
- **Completed Scope (`d857035`)**:
  - **Tier 1（死系統與歷史檔）**：刪除舊 Node `scripts/verification-workbook/*`（＋2 `.mjs` 測試）、`tw_source_audit.py`、`docs/development-status.md`、`docs/egm/reviews/concept-001/*` 與早期探索／競品／原型檔、`specs/001`–`024`、`specs/025/{progress,mvp-delivery,validation}.md`、`specs/026/validation.md`、`temp.ipynb`、`初步專案想法.md`；將 `sample_rankings` 併入 `verification.py` 並刪 `verification_mvp.py`；精簡 `docs/development-handoff.md` 歷史快照（舊快照保留於 Git 歷史）。
  - **Tier 2–3（死碼、脆弱測試、微檔合併與去重）**：刪除零呼叫函式／常數（`preflight_daily_verification`、`collect_after_primary`/`main`、`latest_closed_us_session`、`load_gmail*_credentials`、`BENCHMARK_NAME`、`INTERVAL` 等）與死 CSS；合併 `csrf.py`＋`api_input.py`＋共用驗證／成員守衛至 `webapp/api_common.py`、刪 `asgi.py`；`scripts/check_frontend.sh` 補入 `watchlists.mjs`；移除 `test_screener_web.py` 原始碼字串 grep、`test_ci_smoke_setup.py` YAML 切片等脆弱測試，修正 `test_mixed_universe_pr.py:255` 漏傳 `sleep`（pytest 42.8s→**7.83s**）。
  - **Tier 4（整塊刪除舊子系統＋前向遷移 `0008`）**：刪除 `notifications/policy.py`（矛盾 #2）、整套 LINE Webhook／綁定系統（矛盾 #3：`integrations/`、`webapp/line_*.py`、`api_line_views.py`、4 模板、9 測試檔）、舊 Strategy／Preview／SavedRun／NotificationPreview／FinMind pilot／`stock-report` CLI 系統（19 測試檔、12 模板）；保留 `demo.py`、`candles.py` 與 `webapp/models.py` 的 `preview_expiration`（相容 `0001_initial.py` 重播）；新增前向遷移 `webapp/migrations/0008_remove_legacy_strategy_and_line_models.py`（逆向 FK `DeleteModel`），`/` 與登入重導改指 `/screener/`。
  - **矛盾 #1、#4–#8 收斂**：主 PR 預設統一改為混排（`MIXED_EXCLUDED_KINDS = ("index",)`）＋純個股對照 `equity_pr`（`rs.py`、`verification.py`、`verification_to_dict`）；對齊 `daily-automation-mac.md`、`requirements-summary.md`、`config/daily-update.example.json`、`cloud-deployment.md`（`create_member`）、`AGENTS.md`、`README.md`、`.specify/feature.json`（→`specs/026-daily-screener-website`）與快照橫幅（`每日驗證快照 · 股本事件還原價`）。
- **Untracked `data/local/` & Cloud State**: 本機 `data/local/` 與雲端 `/data/local/` 皆**完全未觸動**，未打行情 API、未連 SSH。**切勿刪除本機或雲端快取**，勿重抓既有 Fugle/Massive 原始檔。
- **Verification (After Last Code/Spec Edit)**:
  - `sh scripts/check.sh`（BypassSandbox 因 `~/.local/bin/uv`）：**1,093 Python tests passed in 7.83s**＋Django `check`（0 issues）＋`makemigrations --check --dry-run`（`No changes detected`）＋`check_frontend.sh`（含 `watchlists.mjs` 語法檢查與 **23 JS tests passed**）＋`uv build`（sdist/wheel），全部 exit 0。
  - `STOCK_REPORT_STATE_DIR=/tmp/daily-stock-http-slim-20261119 STOCK_REPORT_SMOKE_PORT=8775 sh scripts/check_web_http.sh`（BypassSandbox 因 loopback port）：`"status": "passed"`（11 組核心檢核全過，已清除暫存目錄）。
  - 全倉活躍 `.md` 相對連結檢查：**0 斷鏈**；`git diff --check`：**0 錯誤**。
  - **未驗證**：`git push`、GitHub CI、Railway 部署執行遷移 `0008`、實盤排程與會員真實瀏覽器畫面。
- **Next / Constraints**:
  1. **部署前提醒**：推送 `main` 至 `origin` 將觸發 GitHub Actions 與 Railway Wait-for-CI 部署，並執行 `0008_remove_legacy_strategy_and_line_models` 刪除線上舊 Strategy／LINE 資料表（`ScreenerPreset`、`Watchlist`、`WatchlistItem` 與 `auth_user` 不受影響）；需確認使用者同意再推送。
  2. 不可併發 Fugle/Massive 下載 worker；未經使用者明確批准，不可繼續、合併或部署待審重構 `chore/maintainability-refactor`（`48ac4ec`）。
