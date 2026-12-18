# Latest Relay Handoff（所有 Agent 開工必讀此置頂區）

- **Updated at** `2026-12-18T22:18+08:00`
- **Last Agent** `Antigravity`
- **Branch / Commit** `main` 修復提交 `da1d0d6`（經短壽命 `fix/preserve-fractional-volume` 快轉合併並已刪分支，本輪未推送）。目前 `main` 領先 `origin/main`（`e31a341`，Railway 現役部署 `dc92ef57-57d0-461d-b0dc-973b933c7255`，`web-bundle-v3`）共 7 筆（含尚未授權上線之另案 `feat/volatility-c` `bc54be6`／`03aafa7`）。
- **Scope** 026 `T030`。完成今日（2026-12-18）台美行情未發布根因診斷與修復：Railway 09:30／17:30 排程其實皆已抓到原始資料（`TW-2026-12-18`、`US-2026-12-17`；15:30 班 `acquisition_failed` 保留舊版），但因今日 `US` 有 3 檔母體內反向拆股（`PMAX` 4:1、`MEGL` 100:1、`DPU` 50:1）觸發 `adjusted_history_refreshed=true`，Massive 重傳 `RUBI` 歷史還原 K 線（2026-06-16 前 84.9x 縮放），61 根歷史棒成交量從 `>= 0.5` 降至 `0 < v < 0.5`（如 `2025-10-31` `2.689105 -> 0.031674`、`n=7646`）。`src/daily_stock_report/web_bundle.py` 原以 `round(raw[4])` 序列化並維持 `source_volume=True`，將其四捨五入為 `0`（含 Python `round(0.5)==0`），觸發 `792484c` 新增之零成交回退防線（`held_history_regression`，`US` `truncated_count=1`，`sample_symbols=["RUBI"]`），因單一快照同包發布而連帶擋下台股 `2026-12-18` 與美股 `2026-12-17`（且未執行 `capture_momentum`）。修正：新增 `_serialize_source_volume` 保留 `0 < v < 1` 正浮點數、`v >= 1` 維持 `round()`、`v == 0` 維持整數 `0`；`raw[3] <= 0` 未使用時強制 `source_volume=False`；升版 `WEB_BUNDLE_VERSION` 為 `web-bundle-v5` 以自動觸發離線 `startup_rebuild` 並作廢舊 `last-held-fingerprint.json`。同步更新 `specs/026-daily-screener-website/{spec,plan,tasks}.md`、`docs/requirements-summary.md` 與 5 份測試（`tests/test_web_bundle.py`、`tests/test_market_history_readiness.py`、`tests/test_cloud_scheduler.py`、`tests/test_momentum_journal.py`、`tests/chart_model.test.mjs`）。
- **Untracked `data/local/` & Railway state** 本機 `data/local/` 全程未修改、未重抓、未刪檔；保留 `daily-web-bundle.sqlite3`（`592,375,808` bytes，`web-bundle-v4`，`daily-tw-2026-12-17-us-2026-12-16-e51d5ca50504e5a00574`）、`last-held-fingerprint.json`、`runs/20261218T080119381015Z/`、`.gitignore` 既有修改與 `mcp_feature_task.md`。本機 `sync.out.log` 16:00 班同步後同樣因 `RUBI` 遭 `held_history_regression`，後續兩次（至 20:31）回 `sync_failed`（無時間戳、Railway 無對應 SSH 連線）。Railway 唯讀確認（短效 SSH 金鑰 `dsr-ro-diag-1218` 已撤銷 `temporary_key_revoked=True`）：`web` `RUNNING`，`/data` 實測 `2,864 / 4,686 MB`（可用 `1,805 MB`；平台回報 `3,209.18 / 5,000 MB`），現役 `daily-web-bundle.sqlite3` 為 `web-bundle-v3`、`TW 2026-12-17 / US 2026-12-16`（`quick_check=ok`）；`TW-2026-12-18`（七表與預告齊全、`conflicts=[]`、`unavailable=[]`、檢出 `6108` 減資明細）與 `US-2026-12-17` 均已就緒；`runs/20261218T093016222489Z/` 暫存 `456 MB`（`TW 2026-12-18 / US 2026-12-17`），前次 09:30 暫存包已自動回收。勿刪任何 `daily-sources/` 或 `runs/`。
- **Verification** TDD 先紅後綠（`test_candle_serialization_...`、`test_history_guard_allows_reverse_split_fractional_volume_...`、`test_startup_rebuild_triggers_when_current_sources_ahead_...` 均先見預期失敗，修正後 4 passed）。最後程式修改後執行：`sh scripts/check.sh` → 1,203 Python passed（11.36s）、Django `check` 0 issues、`makemigrations --check` No changes、43 Node passed、`uv build`（sdist + wheel）成功；`env STOCK_REPORT_STATE_DIR=/private/tmp/dsr-frac-vol-1218-http STOCK_REPORT_SMOKE_PORT=8793 sh scripts/check_web_http.sh` → passed。隔離真實資料離線重播（`/private/tmp/dsr-frac-vol-1218-replay`，`cp -c` 複製現役 `v4` 庫與 `current-sources.json`／`last-held-fingerprint.json`，記憶體停用 prune，以 `TW-2026-12-17 + US-2026-12-17` 跑 `run_daily_update(refresh=False, send=False)`）：`needs_rebuild` 由 `True -> False`、舊 held 指紋 `5192d3fe2d80 -> 1ac55bdf8667` 作廢並自動刪除、`status=complete`、`website.status=published_local`（`daily-tw-2026-12-17-us-2026-12-17-619c6ccf42f122fcb3f6`，`web-bundle-v5`，205.4s，564.93 -> 565.22 MiB，+0.29 MiB）、`quick_check=ok`、`RUBI` 314 根中 102 根 `0 < v < 1` 完整保留且 `is_zero_volume_source_bar=0`（`CLIM` `2026-05-28` `4e-06` 保留；全美 `is_zero_volume_source_bar=0`）；與同日 `runs/20261218T080119381015Z`（`v4`）全庫比對：僅 165 檔美股共 1,359 根 `0 < v < 1` 之 `bar[5]` 變更（`unexpected=0`），`stocks`（15,070）、`volatility`（15,069）、`stock_details`（15,069）、`sectors`（267）全表完全一致；`load_bundle_chart_payload` 與 `ReadOnlyStockMcpServer.get_stock_candles`（首次誤傳 `bars=350` 觸發上限 120 驗證錯誤，重跑 `bars=120` 驗證 `RUBI` 與 `SXTC 2026-07-13=0.545661`）通過。`https://web-production-19dd57b3.up.railway.app/healthz/` 回 200。未驗證：真實瀏覽器渲染、實體手機、正式帳號登入、Railway 實際部署或 `TW-2026-12-18` 實檔重播（本機尚未同步 `TW-2026-12-18`）。
- **Next / Constraints** **待使用者拍板部署方式**（未經指示不可推送 `origin`）：(A) 推送 `main`（含 `feat/volatility-c` `v4` 欄位 + 本次 `v5` 修正，注意 SQLite 由 ~453 MiB 增至 ~565 MiB，Railway `/data` 現餘 ~1.8 GB 足夠但部署後需監控）；或 (B) 從 `e31a341` 單獨 cherry-pick 本修正（需改版本號避免與 `v4` 撞名）以維持未發布方案 C。部署後容器會自動離線 `startup_rebuild`（零 API 重抓）發布 `TW 2026-12-18 / US 2026-12-17` 並執行 `capture_momentum`（美股 `12/17` 訊號之次交易日收盤為台北 `12/19 05:00`；台股 `12/18` 為 `12/21 13:30`），隨後 Mac 執行 `railway_sync` 即可對齊。**另發現但未擅改之獨立異常／後續提案**：1. `US-2026-12-17` 原始 Massive 回應於 `2026-04-28`–`2026-06-16`（台北 `12/18 10:01–10:06` 倒序抓取期間）對 `AZI`、`COOT`、`DCX`、`RUBI`、`WFF`、`ZNB` 6 檔出現 1x 與 5x–84.9x 交錯（18 段跳動，影響該 6 檔歷史長天期指標，不影響 `06-17` 後價格）；2. 未來若極端反拆導致 Massive 6 位小數本身下溢為 `v=0` 且 `n>0`（`RUBI` 已達 `0.000271`、`CLIM` `4e-06`），需另行評估拆股佐證規則；3. 單市場隔離發布（避免美股 1 檔擋下台股）、`formatVolume` 子 1 股顯示精度、`held_*` 主動告警與 `railway_sync` 失敗時間戳。勿並行編輯或併發 Fugle／Massive 工作者。

---

## Previous handoff · 2026-12-18T01:34+08:00

- **Updated at** `2026-12-18T01:34+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main` 交接前 HEAD `f06f468`，本輪股本核對與正式 Railway 版本 `e31a341`，GitHub Checks `50111039547` 成功，部署 `dc92ef57-57d0-461d-b0dc-973b933c7255` SUCCESS。另案的 C 方案 `bc54be6`／`03aafa7` 已在本機合併，尚未發布，本輪未推送該案。
- **Scope** 026 T028。見 [逐檔證據及換算](data-quality/2026-12-18-tw-actions.md)、tw_event_audit.py、tw_event_terms.py、tw_reconciliation.py、verification_runner.py、web_bundle.py、momentum.html 與測試。逐筆認購、無償配股、減資、ETF 和興櫃比對，還原後才排名。七張區間表、ETF 預告和興櫃公告在既有排程重查，衝突或缺明細保留停判。12/18 01:24 台北時間完成啟動重建及訊號留存，舊資料仍帶一次 twse_reduction 失敗，補跑官方表及離線發布後已清除。09:30、15:30、17:30 三個時段不變，下一班 09:30 尚未執行。
- **Untracked `data/local/` state** 網站、Mac 最新快照同為 `daily-tw-2026-12-17-us-2026-12-16-e51d5ca50504e5a00574`，daily-technical-v7，正式 web-bundle-v3，本機因另案為 v4。已更新 TW-2026-12-17 每日公告證據與 SQLite/XLSX，本機保留 outputs/runs/20261217T172647241272Z 及前次輸出。未重抓 Fugle／Massive，未改原始行情、未發送通知。勿刪快取、舊試算或改動 .gitignore、mcp_feature_task.md。
- **Verification** 正式提交的 `sh scripts/check.sh` 通過 1,198 Python、41 Node、Django、遷移及打包。`env STOCK_REPORT_STATE_DIR=/private/tmp/dsr18_http STOCK_REPORT_SMOKE_PORT=8788 sh scripts/check_web_http.sh` passed。`.venv/bin/python /private/tmp/dsr18_replay.py` 與 `.venv/bin/python /private/tmp/dsr18_daily_check.py` 確認實際公式與報表。`.venv/bin/python /private/tmp/dsr18_stage.py 1`、`.venv/bin/python /private/tmp/dsr18_compare.py 1` 逐筆驗算 6,585 根事件前價格、15,050 條其他序列不變，20 檔解除停判。`.venv/bin/python /private/tmp/dsr18_web.py` 和 `.local-tools/node-v24.22.3/bin/node /private/tmp/dsr18_browser/check.cjs` 驗證隔離登入、20 筆清單、台美切換及 1440／390px。未用正式帳號或實體手機。
- **Live verification** `.venv/bin/python /private/tmp/dsr18_cloud_reports.py` 及 `.venv/bin/python /private/tmp/dsr18_watch_only.py` 正式機查至 12/17，七表與預告、興櫃公告均取得，無衝突。使用每日鎖補跑 `.venv/bin/python /private/tmp/dsr18_republish.py` 與 `.venv/bin/python /private/tmp/dsr18_republish_mac.py` 皆 complete / published_local。`.venv/bin/python /private/tmp/dsr18_prod.py` 唯讀檢查 20 檔全序列雜湊皆相符，待核 0、未取得 0、每日紀錄 6 筆重複 0，兩庫 quick_check ok。短效金鑰均撤銷。urllib 健康與登入頁 200，版本符合，未登入的動能與選股頁 302。文件後執行 `git diff --check -- docs/conversation-log.md docs/development-handoff.md specs/026-daily-screener-website/tasks.md`。
- **Next / Constraints** 五檔因真實停牌缺口，20 日新高維持未知。T025b 母體及跨板別仍待獨立確認，興櫃新公告若無確切比例需人工驗證。另案 v4 等使用者要求部署，見下方。使用獨立工作樹，不並行 Fugle／Massive 工作者。

---

## Previous handoff · 2026-12-18T01:26+08:00

- **Updated at** `2026-12-18T01:26+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main` 已快轉合併 `feat/volatility-c`。基準 `e31a341`，評估 `b7a5503`，功能 `bc54be6`，清單修正 `03aafa7`。本輪未推送或部署。
- **Scope** 使用者確認 C，026 第 15–17 點及 T029、需求摘要、momentum.py、web_bundle.py、選股器查詢／預設／範本與前端、測試和 HTTP 冒煙。新增日均真實波幅（含跳空）及預設關閉、可獨立套用的區間振幅限制。維持既有算法、草稿、動能追蹤和歷史。已修正長清單擠掉數值的問題。
- **Untracked `data/local/` state** 在主工作樹使用隔離分支的 `.venv/bin/python -B -` 執行 `run_daily_update(cfg, refresh=False, send=False)`，記憶體關閉 prune_old_run_bundles 及 prune_old_daily_sources。離線發布成功，web-bundle-v4、daily-technical-v7，快照 `daily-tw-2026-12-17-us-2026-12-16-7f30a388cea7dd569fc9`。保留 outputs/runs/20261217T172019334969Z 的 SQLite、XLSX 和摘要及先前快取。勿重抓或刪除。未改會員庫或寄送通知。
- **Verification** 合併後 `sh scripts/check.sh` 通過 1,201 Python、43 Node、Django、遷移差異和兩種建置。`env STOCK_REPORT_STATE_DIR=/private/tmp/dsr-option-c-1218-http-final STOCK_REPORT_SMOKE_PORT=8791 sh scripts/check_web_http.sh` 通過。隔離分支 Python 執行 `-B /private/tmp/dsr-volatility-verify-1218.py`，SQLite quick_check ok、舊波動欄位差異 0，6241 被兩個新條件排除。
- **Browser** 隔離開發站 127.0.0.1:8792，`STOCK_REPORT_STATE_DIR=/private/tmp/dsr-option-c-1218-browser STOCK_REPORT_SOURCE=verification-daily node /private/tmp/dsr-option-c-1218-browser.cjs` 通過 1440／390px、交集、跨市場、預設、錯誤重試、清除及文字邊界。未測實體手機、投資績效或 Railway。文件後 `git diff --check -- docs/conversation-log.md docs/development-handoff.md` 通過。
- **Next / Constraints** 等待發布要求。正式使用新條件需 v4，部署時確認 startup_rebuild、儲存空間與快照。既有 v3 可查原算法。保留其他工作中的 .gitignore 與 mcp_feature_task.md，T025b／T028 另案。分離工作樹，不並行 Fugle／Massive 抓取。

---

## Previous handoff · 2026-12-18T01:10+08:00

- **Updated at** `2026-12-18T01:10+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `docs/contraction-review-1218`，評估基準 `0bc794f`。主工作樹另有進行中的 026 修改，使用隔離分支記錄。
- **Scope** 使用者要求檢視波動收縮，改前先確認。本次只更新兩份交接文件。建議選股器保留兩算法，另可選近期整段高低幅度上限，未核准、未改規格、程式或動能追蹤。
- **Untracked `data/local/` state** 唯讀主工作樹的 daily-web-bundle.sqlite3，快照 `daily-tw-2026-12-17-us-2026-12-16-4d3aedc5eda3780d3cae`。未抓取、重建或改動本機資料，保留所有快取。
- **Verification** 主工作樹 `.venv/bin/python -B -m pytest -q tests/test_momentum.py -k 'window_offsets or log_return or longest_volatility'` 4 passed、5 deselected。兩次 `.venv/bin/python -B -` 記憶體試算，方法與數量見對話紀錄。隔離分支文件編輯後 `git diff --check -- docs/conversation-log.md docs/development-handoff.md` 通過。未驗證交易績效、全套、HTTP、瀏覽器、部署。
- **Next / Constraints** 先等使用者確認用途與範圍，才更新需求摘要、026 與測試。主工作樹同步變動中，整合時保留較新的交接和其他人的工作。禁止共用工作樹或並行 Fugle／Massive 抓取。

---

## Previous handoff · 2026-12-18T01:05+08:00

- **Updated at** `2026-12-18T01:05+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，本次紀錄前 HEAD `e0825fa`，上線版本仍以先前驗收的 `b1db5e4` 為準。
- **Scope** 釐清選股器「日均振幅」與 ATR 的差異。核對 momentum.py 的 daily_volatility 與 Contraction，僅更新兩份交接文件，未變更需求或程式。
- **Untracked `data/local/` state** 本次未抓取、重建或改動快取與會員庫，保留現有資料、.gitignore 修改和 mcp_feature_task.md。
- **Verification** `.venv/bin/python -m pytest -q tests/test_momentum.py::test_window_offsets_gap_exact_threshold_missing_and_zero_baseline` 1 passed。文件編輯後 `git diff --check -- docs/conversation-log.md docs/development-handoff.md` 通過。未跑全套、Node、HTTP、瀏覽器或雲端檢查。
- **Next / Constraints** 此問答無待實作項目。延續 T025b 核對板別、ETF、興櫃和還原因子。各 agent 使用獨立工作樹，不並行 Fugle／Massive 抓取。

---

## Previous handoff · 2026-12-17T20:08+08:00

- **Updated at** `2026-12-17T20:08+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`。初次發布 `37a89ab`，驗收紀錄 `b23aef0`，進場時間修正 `b1db5e44949e27278b1c9854e823bbdd3775bc4e` 已推送，GitHub Actions `50048673403` 成功，Railway production web `36c6ada1-1fd6-4877-8694-e85d4b4eb31e` 成功。
- **Scope** 026 T027 與需求摘要。momentum_journal.py、webapp/models.py、0010 遷移、momentum_tracking.py、momentum_views.py、momentum.html 及 tests/test_momentum_journal.py。保留未及時確認的名單，只根據有時區的次交易日收盤評估能否計入報酬。舊紀錄以遷移時刻保守確認，新紀錄存首次確認時間。顯示不計原因，GET 不改紀錄。
- **Production** 12/17 台北 20:07 完成啟動檢查，下一次 12/18 09:30。原排程 09:30、15:30、17:30。正式行情與會員庫 quick_check 均 ok，0010 已套用。每日組合 6 筆全數保留，重複 0。用已部署函式核對，只有台股 12/16 的整理與突破兩份名單標為 late_capture，台股 12/17 與美股 12/16 共四份等待後續交易日。未產生足期實績。
- **Untracked `data/local/` state** 本機 18:16 排程與 Railway `daily-tw-2026-12-17-us-2026-12-16-4d3aedc5eda3780d3cae` 一致，web-bundle-v3、daily-technical-v6，20 檔台股未完成股本事件核對。本次只讀現有快照，未手動抓取或重建、未改本機會員庫。隔離測試使用 /private/tmp/dsr-release-entry-1217-*。保留原資料快取、.gitignore 變更與 mcp_feature_task.md。
- **Verification** `.venv/bin/python -m pytest -q tests/test_momentum_journal.py --tb=short` 9 passed，先見 4 項失敗再修正。最後執行 `sh scripts/check.sh`，1,191 Python、41 Node、Django 檢查、遷移差異、sdist 和 wheel 均通過。`env STOCK_REPORT_STATE_DIR=/private/tmp/dsr-release-entry-1217-http STOCK_REPORT_SMOKE_PORT=8784 sh scripts/check_web_http.sh` passed。隔離帳號依序讀 12/16、12/17 快照執行 `capture_momentum`，台美各新增 4 筆後台股加 4、美股 0。`.local-tools/node-v24.22.3/bin/node /private/tmp/dsr-release-entry-1217-browser/check.cjs` 以本機 8785 通過日期、遲到標示、私有設定與 1440/390px。首次定位日期採 ISO 格式失敗，後依頁面實際中文日期查驗。未用實體手機或正式會員帳號登入。
- **Live verification** `railway status --project 2eec6278-cad7-4bae-8278-70039455f96b --environment production --json` SHA 一致，/data READY 2,490/5,000 MB。`railway logs 36c6ada1-1fd6-4877-8694-e85d4b4eb31e --project 2eec6278-cad7-4bae-8278-70039455f96b --environment production --service web --lines 1000 --json` 安全投影確認 ready 及 waiting。切換時 urllib 曾逾時，完成後重試 /healthz/ 和 /login/ 200 且版本一致，/momentum/ 和 /screener/ 302 至登入。`.venv/bin/python /private/tmp/dsr_entry_verify_1217.py` 唯讀核對，短效金鑰已撤銷。`git diff --check 34acd96..HEAD` 通過。
- **Next / Constraints** T025b 持續核對全板別、ETF、興櫃及還原因子，不擅改未驗證的價格或分母。若需回復功能，保留 0010 欄位寫入相容性，勿以舊程式直接新增缺少確認時間的紀錄。現有本機開發站下次按標準啟動腳本執行遷移。各 agent 使用獨立工作樹，不並行 Fugle／Massive 抓取。

---

## Previous handoff · 2026-12-17T20:01+08:00

- **Updated at** `2026-12-17T20:01+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main` 已推送 `37a89ab`，含 `6a910fd` 動能工作區。GitHub CI `50002597562` 成功，Railway production web `0801e314` 已核對完整 SHA，部署成功。前版 `f935c7fb` 可供回復。
- **Completed scope** 026 T026 驗收。使用者選擇依建議在揭露部分覆蓋及未還原事件停判下發布，並要求可重現驗證。新增 tests/test_cloud_scheduler.py 的 7 種留存邊界和 tests/test_web_bundle.py 的未還原事件隔離及解除檢查。15:49 完成離線升級及首次留存。17:38 自動發布台股 12/17、美股 12/16 並再次留存，下一班 12/18 09:30。此前 15:30 舊版取得資料失敗，依規保留快照。
- **Untracked `data/local/` state** 本機排程已同步至正式 `daily-tw-2026-12-17-us-2026-12-16-4d3aedc5eda3780d3cae`，web-bundle-v3、daily-technical-v6。台股 20 檔有待核股本事件。未手動重抓或覆蓋，保留每日快取、既有 .gitignore 與 mcp_feature_task.md。
- **Verification** `sh scripts/check.sh` 通過 1,185 Python、41 前端、Django 檢查及套件。先前隔離 HTTP 與桌機、手機寬度測試見下方。查 `railway status --environment production --json`，磁碟 READY 2,490/5,000 MB，`railway logs 0801e314-cd51-4fce-b3da-c811aabe7870 --environment production --service web --lines 1000 --json` 僅取安全排程欄位。Python urllib 檢查 /healthz/、/login/ 200 與完整 SHA，/momentum/、/screener/ 302 至登入。未登入正式帳號。`.venv/bin/python /private/tmp/dsr_release_verify_1217.py` 唯讀 quick_check 均 ok，臨時金鑰已撤，兩市場兩組合共 6 筆每日紀錄、重複 0。Mac SQLite mode=ro quick_check ok。
- **Next / Constraints** 首次 TW 12/16 名單於 12/17 收盤後才留存，需避免計入已錯過的進場，補跨日及績效測試。T025b 仍待完整名冊與股本因子核對。不要並行編輯同一工作樹或另啟 Fugle／Massive 工作者。

---

## Previous handoff · 2026-12-17T14:57+08:00

- **Updated at** `2026-12-17T14:57+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`。規格 `a874599`，發版與零成交防護 `792484c`，圖表、草稿、自選與唯讀查詢一致性 `85c53a3`，動能工作區 `6a910fd`。
- **Completed scope** 026 T022–T024、T025a。新增登入後動能主頁、兩組跨市場獨立參數、每日入選／退出與 5／10／20 日次收盤假設追蹤。使用者選擇可編輯預設及上線日起累積。六份 TWSE／TPEx 區間公告可自動重試，已知未調整事件讓突破停判。台股公司名冊檢查能分辨缺列與轉板，歷史推定與分母維持證據標準。正式去漏、全板別修復及適用調整因子仍屬 T025b。
- **Auto-update check** 正式 Railway `f935c7fb` 舊版健康。台北 12/17 09:30 班於 09:42:49 成功發布台美 12/16 收盤，下班 15:30。行情、網站快照會自動更新。既有母體及股本調整核對仍至 11/13。先前存量約 2,481／5,000 MB。GitHub main 與正式前版 `34acd96` 一致。
- **Untracked `data/local/` state** 此階段人工作業只讀原始資料，複製現有來源指標至 `/private/tmp/dsr-momentum-1217-stage/state/` 後以 `run_daily_update(config, refresh=False, send=False)` 重建隔離版。`daily-tw-2026-12-16-us-2026-12-16-6aacdeabf766582efe2e`，TW/US 12/16，`daily-technical-v6`，452.5 MiB，20 檔標為未核對股本事件。。公司名冊日期 12/15，法人成分保留原始標記；TPEx 7848、7869、7889 板別待核。當日本機排程曾因開發中的參數錯置而保留原 v4；已修正並以隔離重建驗證。不要刪除或重抓原始快取；未部署、未推送、未發送。保留既有 `.gitignore` 與 `mcp_feature_task.md`。
- **Verification** `sh scripts/check.sh` → 1,177 Python、41 Node，Django system／migration 和 sdist/wheel 成功。`env STOCK_REPORT_STATE_DIR=/private/tmp/dsr-momentum-1217-http STOCK_REPORT_SMOKE_PORT=8782 sh scripts/check_web_http.sh` → passed。`.venv/bin/python /private/tmp/dsr_tw_event_contract_1217.py` → 六份官方報表日區間與 18 筆事件符合；另交叉查兩 ETF 與一興櫃公告。`.local-tools/node-v24.22.3/bin/node /private/tmp/dsr-momentum-1217-browser-final/check.cjs` → 1440px、390px 登入、兩頁切換、私有組合、逐日留存及寬度通過。`capture_momentum` 首次台美各 4 筆，重跑各 0 筆。SQLite quick_check OK。正式 `/healthz/` 回 200。`git diff --check 73b0370..HEAD` 與交接差異檢查通過。
- **Next / Constraints** 你已要求依建議完成後部署。因完整還原對帳尚未完成，已請你選擇先上線部分覆蓋或等資料核對完成。建議先上線已驗證版並持續補。若獲准階段發布，確認目標 SHA 及 GitHub Actions Wait for CI、Railway 部署狀態、空間與 v6 成功發布和留存事件。若選完整核對，先處理有出處的 18 筆上市櫃事件、2 筆 ETF、1 筆興櫃，獨立新增更完整的興櫃或 ETF 報表驗收。各 agent 使用獨立工作樹，不並行 Fugle／Massive 工作者。

---

## Previous handoff · 2026-12-16T23:48+08:00

- **Updated at** `2026-12-16T23:48+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** 本機 `main` 已快轉合併 `feat/momentum-filters`。規格 `83ed350`、功能 `1da1198`、審查 `ba6ea17`。未 push 或部署。
- **Completed scope** 026 T019–T021。網站「篩選條件 → 動能選股」支援含今日嚴格收盤新高 2–1000 日、可調兩段日均振幅／對數報酬樣本標準差收縮。`momentum.py`、`technical_indicators.py`、`web_bundle.py` 的波動資料表、登入保護 `/screener/contraction/`、前端、草稿、組合驗證、測試與操作說明。排除明示零成交，修正交易所殘留、單圖草稿及遠端篩選／空清單狀態。詳見 [審查](research/momentum-review-2026-12-16.md)。
- **Untracked `data/local/` state** `sh scripts/run_daily_verification.sh --preflight --no-refresh --no-send` → ready。以 `.venv/bin/python -` 執行 `run_daily_update(config, refresh=False, send=False)`，本次在記憶體關閉 `prune_old_run_bundles` 與 `prune_old_daily_sources`，保留舊檔。離線發布 `daily-tw-2026-12-16-us-2026-12-15-ac4e96cccf58882e120f`，`web-bundle-v3`／`daily-technical-v4`。SQLite 約 440 MiB，另有 `outputs/runs/20261216T153444806410Z/` SQLite、XLSX、摘要。未下載或發送，勿刪除或重抓原始快取。本機快照 ID 可與未部署新版的 Railway 不同。
- **Verification** 最後程式修改後 `sh scripts/check.sh` → 1,167 Python、40 Node 通過，Django 無問題、無遷移、sdist/wheel 成功。`env STOCK_REPORT_STATE_DIR=/private/tmp/dsr-momentum-1216-http-final STOCK_REPORT_SMOKE_PORT=8779 sh scripts/check_web_http.sh` → passed。`.local-tools/node-v24.22.3/bin/node /private/tmp/dsr-momentum-1216-ui/check.cjs` → 隔離帳號、8778 連本機行情，無頭 Edge 1440×930／390×844，跨市場、儲存／還原、清空、單圖外鏈、取消與失敗重試通過，8778 已停止。SQLite quick_check OK，37 日搭配預設收縮台 7／美 28（僅個股 6／15），固定三期逐檔比對一致。未驗實體手機、正式機或交易績效。
- **Local web** `sh scripts/run_screener_web.sh` 啟動 127.0.0.1:8000。`curl -fsS --max-time 5 -w ' HTTP %{http_code}\n' http://127.0.0.1:8000/healthz/` → 200，`curl -sS --max-time 5 -o /dev/null -w 'HTTP %{http_code} %{redirect_url}\n' http://127.0.0.1:8000/screener/` → 302 登入。最後 `git diff --check -- docs/development-handoff.md docs/conversation-log.md` 及 `git diff --check 4703f60..HEAD` 核對差異。
- **Next / Constraints** 台股母體和股本事件證據截至 11/13，落後 33 天。兩市場為樣本 PR。優先評估對帳、同日成交變零的發布防護及逐日訊號紀錄。建議未核定，無重構授權。保留原有 `.gitignore` 與 `mcp_feature_task.md`。使用獨立工作樹，勿並行 Fugle／Massive 抓取。正式部署須另行授權，先核對磁碟餘量和快照版本。

---

## Previous handoff · 2026-12-14T08:48+08:00

- **Updated at** `2026-12-14T08:48+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，本輪查核基準 `49a112f`。Railway 現役版本為 `34acd96`。
- **Completed scope** 唯讀查核 Railway 正式 `web`。部署 `f935c7fb` 為 `SUCCESS`，單一實例 `RUNNING`，`/healthz/` 回 200。`stock-data` 掛載於 `/data`，狀態 `READY`，已用 2,476.77 MB／5,000 MB（49.54%），餘 2,523.23 MB。目前空間充足。12/12 11:09 發布台美 12/11 快照，週末排程順利保留。12/09–12/11 的 15:30 班有 `acquisition_failed`，各日 17:30 班皆成功發布。
- **Untracked `data/local/` state** 本機未讀取或修改。正式僅讀平台狀態、日誌與公開 HTTP，未補跑、重抓、清理、擴容或部署。保留 `.gitignore` 既有修改及未追蹤 `mcp_feature_task.md`。
- **Verification** `railway status --project 2eec6278-cad7-4bae-8278-70039455f96b --environment production --json` 確認部署、實例與卷用量。`railway logs f935c7fb-226e-4fc6-9fc9-00588c6cad67 --project 2eec6278-cad7-4bae-8278-70039455f96b --environment production --service web --lines 220 --json` 以 `jq` 擷取排程欄位。`curl -fsS --max-time 12 -w '\nHTTP %{http_code}, %{time_total}s\n' https://web-production-19dd57b3.up.railway.app/healthz/` → 200；`curl -fsS --max-time 12 -o /dev/null -L -w 'HTTP %{http_code}, %{num_redirects} redirect(s), %{time_total}s\n' https://web-production-19dd57b3.up.railway.app/screener/` → 一次轉址後 200。最後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md` 並檢閱差異。未登入或直接驗證正式 SQLite、MCP 及執行容器內磁碟檢查。
- **Next / Constraints** 當時日誌下一班為 12/14 09:30（台北）。15:30 班的抓取失敗原因尚未核實，12/08 長期處置與 027 T008 依既有範圍待辦。各 agent 使用獨立工作樹，避免並行 Fugle／Massive 下載。

---

## Previous handoff · 2026-12-13T23:32+08:00

- **Updated at** `2026-12-13T23:32+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，本輪查核基準 `131c9a8`。
- **Completed scope** 說明 MCP 服務與 Agent 的分工。`initialize` 交付使用提示，`tools/list` 交付工具說明與輸入 schema，`tools/call` 由股票端驗證參數、查詢快照、執行篩選等規則並回傳結果。Agent 負責理解自然語言、選工具、填參數及呈現結果。只更新交接與對話紀錄。
- **Untracked `data/local/` state** 未存取、下載或重建。離線展示使用臨時合成快照。保留現役快照、既有 `.gitignore` 修改及未追蹤的 `mcp_feature_task.md`。
- **Verification** `nl -ba src/daily_stock_report/mcp_server.py | sed -n '836,877p;1102,1167p'` 核對流程。`env PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B -` 驅動 stdio `--demo`，驗證握手提示、八個工具定義、選股結果及無效市場錯誤。最後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`、檢閱差異並檢查暫存。未測正式 HTTP 或 Hermes。
- **Next / Constraints** 正式 Hermes 串接按 027 T008 驗收。缺 K 線指標口徑和 12/08 長期處置依既有範圍待辦。各 agent 使用獨立工作樹，避免並行 Fugle／Massive 下載。

---

## Previous handoff · 2026-12-13T23:30+08:00

- **Updated at** `2026-12-13T23:30+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，本輪查核基準 `7b3222d`。
- **Completed scope** 回答 Hermes 如何連上股票 MCP 及取得工具。補上 `docs/integrations/hermes-mcp-setup.md` 第 3 節的環境變數引用、POST-only 端點的 `skip_preflight`、`hermes mcp test daily_stock` 與 `get_pipeline_status` 首次查詢。技能範本供研究流程選用。只有文件變更。
- **Untracked `data/local/` state** 未存取、下載或重建。保留現役快照、既有 `.gitignore` 修改及未追蹤的 `mcp_feature_task.md`。
- **Verification** 核對 `mcp_views.py`、`mcp_server.py` 與 Hermes 官方 MCP 設定及操作文件。`ruby -ryaml` 解析指南的 YAML 範例並比對端點、布林值與憑證引用。`env PYTHONPATH=src .venv/bin/python -B -` 直接查本機 `tools/list`，確認八個名稱與 `inputSchema`。最後執行 `git diff --check -- docs/integrations/hermes-mcp-setup.md docs/development-handoff.md docs/conversation-log.md`，檢閱差異並檢查暫存。未測正式 HTTP 或 Hermes，未讀取秘密設定。
- **Next / Constraints** 正式 Hermes 串接按 027 T008 驗收。缺 K 線指標口徑和 12/08 長期處置依既有範圍待辦。各 agent 使用獨立工作樹，避免並行 Fugle／Massive 下載。

---

## Previous handoff · 2026-12-13T23:17+08:00

- **Updated at** `2026-12-13T23:17+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，本輪查核基準 `469daeb`。
- **Completed scope** 整理一張面試投影片的三個 Railway 上線後實例：11/20 舊 JavaScript 子模組快取卡住看盤頁（`91134e5`），11/30 零量 K 線撤回及 SQLite 暫存堆積擋住發布（`ca6bc47`），12/08 台股漏更後補跑發布並確認 Railway／Mac 快照 ID 一致（`2020620`）。12/08 長期重試及補跑仍為提案，逾時為推測。
- **Untracked `data/local/` state** 未存取、下載或重建。保留現役快照、既有 `.gitignore` 修改及未追蹤的 `mcp_feature_task.md`。
- **Verification** 核對三個提交的 `git show --stat`，對照 11/20、11/30、12/08 當時驗證紀錄，並以 `git merge-base --is-ancestor 91134e5 dbe98b4` 及 `git merge-base --is-ancestor dbe98b4 origin/main` 確認前端修復的已知主線歷史。文件最後編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`、檢閱差異與檢查暫存。未重跑應用測試或連線正式環境。
- **Next / Constraints** 027 T008 正式 Hermes 驗收、缺 K 線指標口徑以及 12/08 長期處置仍依既有範圍待辦。各 agent 使用獨立工作樹，避免並行 Fugle／Massive 下載。

---

## Previous handoff · 2026-12-13T21:21+08:00

- **Updated at** `2026-12-13T21:21+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，本輪查核基準 `ca402d1`。
- **Completed scope** 回答各階段是否足以交付使用者。003 是可執行的技術驗證；11/14 025 曾實際寄出明示資料範圍的 Excel MVP；026 於 11/17 在 Railway 使用真實行情快照，後續驗證日更發布，形成主要日用產品；027 是既有產品的 AI 查詢入口，正式 Hermes T008 仍待驗收。
- **Untracked `data/local/` state** 未存取、下載或重建；保留既有行情資料、`.gitignore` 修改及未追蹤的 `mcp_feature_task.md`。
- **Verification** 核對 `git show 692cc56:specs/003-offline-screening-core/validation.md`、`git show 87a8850:specs/025-full-market-verification/mvp-delivery.md`、025／027 任務及 11/17 起的 Railway 上線、發布紀錄。文件最後編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`、檢閱差異與檢查暫存。未重跑應用測試或連線正式環境。
- **Next / Constraints** 027 T008 正式 Hermes 驗收與缺 K 線指標口徑決策仍待完成。各 agent 使用獨立工作樹，避免並行 Fugle／Massive 下載。

---

## Previous handoff · 2026-12-13T21:17+08:00

- **Updated at** `2026-12-13T21:17+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，本輪查核基準 `66307e1`。
- **Completed scope** 依實際交付回顧四個里程碑：003 離線篩選 CLI、025 行情校驗與獨立 XLSX、026 網站與每日快照、027 唯讀 MCP。區別各有操作或測試入口且可分別驗證，與正式環境共同部署的邊界。003 為歷史交付，舊 CLI 已移除，RS 邏輯仍在；026 網站讀取已發布快照，027 可獨立 stdio demo，正式 HTTP 走同一 Django。
- **Untracked `data/local/` state** 未存取、抓價或重建。測試使用合成資料與暫存，保留現役快照、既有 `.gitignore` 修改及未追蹤的 `mcp_feature_task.md`。
- **Verification** `env PYTHONPATH=src .venv/bin/python -B -m pytest -q -p no:cacheprovider tests/test_rs.py tests/test_workbook_xlsx.py tests/test_screener_web.py::test_screener_and_chart_serve_verification_daily_bundle_when_debug tests/test_daily_update.py::test_no_send_publishes_without_any_external_transport` 回 `36 passed`。以 `env PYTHONPATH=src .venv/bin/python -B -` 驅動 `python -B -m daily_stock_report.mcp_server --demo`，`tools/list` 八項、`get_pipeline_status` 的 `is_demo=true`。文件最後編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`、檢閱差異與檢查暫存。未重跑早期 CLI、完整測試、localhost HTTP、瀏覽器或正式 Hermes。
- **Next / Constraints** 正式 Hermes 依 027 T008 驗收，缺 K 線指標口徑仍待決策。各 agent 使用獨立工作樹，避免並行 Fugle／Massive 下載。

---

## Previous handoff · 2026-12-13T19:57+08:00

- **Updated at** `2026-12-13T19:57+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，本輪查核基準 `9f9aaef`。
- **Completed scope** 為測試投影片選出三個面試案例。MCP 看盤連結 `34acd96` 對應 AI 協作的回歸保護與規格驗收。GitHub Actions 啟動失敗及 Railway 跳過部署、修復 `b4ff49a` 後自動部署，說明部署閘門。IVEA 零量 K 線修復 `ca6bc47` 說明正式故障轉成可重現測試。
- **Untracked `data/local/` state** 未讀取、下載或重建。保留既有行情資料及 `.gitignore` 修改和未追蹤的 `mcp_feature_task.md`。
- **Verification** 核對 `git show --stat --oneline 34acd96 b4ff49a a6d5b58 ca6bc47`、`git show 34acd96 -- tests/chart_model.test.mjs`、`git show b4ff49a -- tests/test_ci_smoke_setup.py`、GitHub Actions 工作流程、HTTP 冒煙腳本及快照測試。文件最後編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md` 並檢閱差異及檢查暫存。未重跑應用測試或查線上部署。
- **Next / Constraints** 027 T008 正式 Hermes 客戶端驗收與缺 K 線指標口徑決策仍待完成。各 agent 使用獨立工作樹，避免並行 Fugle／Massive 下載。

---

## Previous handoff · 2026-12-13T19:53+08:00

- **Updated at** `2026-12-13T19:53+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，本輪查核基準 `2ba70ee`。
- **Completed scope** 依主線歷史及規格回顧專案從離線選股核心、台美行情驗證和 Excel、每日看盤網站與上線維運，到八個唯讀 MCP 工具。開發流程以規格和驗收情境帶動，部分核心及修復有先紅後綠的 TDD 證據。提供可用於面試的說法，細節見 `docs/conversation-log.md`。
- **Untracked `data/local/` state** 未存取、下載或重建。保留既有行情資料及 `.gitignore` 修改和未追蹤的 `mcp_feature_task.md`。
- **Verification** 查閱 `git log --first-parent --reverse --date=short --format='%h %ad %s' main`、`git show d14630e:specs/003-offline-screening-core/progress.md`，對照 025／026／027 及 11/30 修復紀錄。文件最後編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`、檢閱差異及檢查暫存。沒有重跑應用程式、HTTP、瀏覽器或正式端點測試。
- **Next / Constraints** 027 T008 仍待用正式 Hermes 客戶端驗收，缺 K 線指標口徑仍待決策。各 agent 使用獨立工作樹，避免並行 Fugle／Massive 下載。

---

## Previous handoff · 2026-12-13T19:46+08:00

- **Updated at** `2026-12-13T19:46+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，本輪查核基準 `b90aa57`。
- **Completed scope** 回答正式 MCP Tool 原始碼位置。`src/daily_stock_report/mcp_server.py` 的 `TOOL_DEFINITIONS` 是八個工具名稱、說明及 `inputSchema` 的來源。`tools/list` 直接回傳此清單，`call_tool` 分派至各 `_tool_*`。正式 HTTP 入口由 `webapp/urls.py` 路由至 `webapp/mcp_views.py` 的 `mcp_endpoint`。僅更新交接與對話紀錄。
- **Untracked `data/local/` state** 未存取、抓價或重建。保留現役快照、快取及既有 `.gitignore` 修改和未追蹤的 `mcp_feature_task.md`。
- **Verification** `rg -n` 和 `sed -n '836,901p' src/daily_stock_report/mcp_server.py` 核對位置。`env PYTHONPATH=src .venv/bin/python -B -` 直接向 `handle_message` 查 `tools/list`，回應與 `TOOL_DEFINITIONS` 一致，共八項。`git diff --stat 34acd96 HEAD -- src/daily_stock_report/mcp_server.py src/daily_stock_report/webapp/mcp_views.py src/daily_stock_report/webapp/urls.py` 無差異。文件編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md` 並檢閱暫存差異。未測正式 HTTP、Hermes 或瀏覽器。
- **Next / Constraints** 正式 Hermes 串接依 027 T008 驗收。缺 K 線指標口徑仍待決策。各 agent 使用獨立工作樹，避免並行 Fugle／Massive 下載。

---

## Previous handoff · 2026-12-13T19:30+08:00

- **Updated at** `2026-12-13T19:30+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，最新前置提交 `327231f`。
- **Completed scope** 回答網站及 MCP 所稱「官方族群」來源。台股以櫃買中心產業價值鏈及交易所產業代碼，美股以 Massive 個股資訊的 SEC SIC 與公司描述為輸入。程式以規則整理小類，另自訂大類／中類導航，可多重歸類。ETF 有單獨分類規則。僅更新對話及交接文件。
- **Untracked `data/local/` state** 唯讀查詢台美皆為 2026-12-11 的現役 SQLite，未抓價、更新快取、重建或同步。保留既有 `.gitignore` 修改及未追蹤的 `mcp_feature_task.md`。
- **Verification** 查核 `nl -ba src/daily_stock_report/verification_runner.py | sed -n '333,403p'`、`nl -ba src/daily_stock_report/market_data/sector_taxonomy.py | sed -n '277,470p'`、`nl -ba src/daily_stock_report/sector_hierarchy.py | sed -n '1,175p'` 及對應官方資料文件。以 `sqlite3 -readonly data/local/outputs/daily-web-bundle.sqlite3` 查 `meta` 和 `stock_details.sector_paths_json`，確認台股與美股 taxonomy 版本及 2330、8299、MU、VRT、NVDA 分類。編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`、檢視差異並以 `git diff --cached --check` 驗證。未執行應用測試、正式 HTTP 或瀏覽器驗收。
- **Next / Constraints** 正式 Hermes 串接仍按 027 T008 驗收。缺 K 線指標口徑仍待決策。各 agent 使用獨立工作樹，避免並行 Fugle／Massive 下載。

---

## Previous handoff · 2026-12-13T19:28+08:00

- **Updated at** `2026-12-13T19:28+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，最新前置提交 `92c77a6`。指南與本交接同一提交。
- **Completed scope** 新增 `docs/integrations/stock-mcp-user-guide.md` 並加入 README 入口。指南整理八個唯讀工具、日期與缺值、查詢上限、RS 口徑、看盤連結和十個可直接問的問題。這一輪是現有功能文件，沒有需求或程式變更。
- **Untracked `data/local/` state** 唯讀查詢現役 `outputs/daily-web-bundle.sqlite3` 與同目錄的更新狀態，台股與美股交易日皆為 `2026-12-11`。未抓價、重建、同步或改寫，保留現役快照及快取，以及既有的 `.gitignore` 修改和未追蹤的 `mcp_feature_task.md`。
- **Verification** `env PYTHONPATH=src .venv/bin/python -B -` 以 `ReadOnlyStockMcpServer.call_tool` 核對同一現役快照的十個情境，涵蓋全八個工具。21 個交易日 RS 範例查得 3,920 筆符合、回傳 10 筆。代理另用 `env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -` 驅動 `--demo` stdio，確認工具清單及九次查詢成功。`.venv/bin/python -B -` 檢查指南十題、八個工具列及相對連結。最後以 `git diff --check`、`git diff --cached --check` 及檔案差異完成文件驗證。未執行完整應用測試、正式 HTTP、Hermes 或瀏覽器驗收。
- **Next / Constraints** 正式 Hermes 串接仍按 027 T008 驗收。缺 K 線指標口徑仍待決策。各 agent 使用獨立工作樹，避免並行 Fugle／Massive 下載。

---

## Previous handoff · 2026-12-13T19:26+08:00

- **Updated at** `2026-12-13T19:26+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `fcce4af`。
- **Completed scope** 說明 Caddy 是網站伺服器與反向代理。在此專案的 Railway 容器直接供應靜態檔、壓縮回應，並將應用程式請求轉給 Gunicorn／Django。補充 Railway 對外 HTTPS 和容器內代理的分工，供面試追問。
- **Untracked `data/local/` state** 未存取。保留現役快照、原始快取，以及既有的 `.gitignore` 修改和未追蹤的 `mcp_feature_task.md`。
- **Verification** `nl -ba deploy/Caddyfile`、`nl -ba deploy/Caddyfile.vps`、`nl -ba scripts/cloud_entrypoint.py | sed -n '509,531p'` 查核路由與程序。文件編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`、`git diff -- docs/development-handoff.md docs/conversation-log.md` 與 `git diff --cached --check`。未執行應用測試、正式站或瀏覽器驗證。
- **Next / Constraints** 面試維持三頁主講，正式 Hermes 驗收和缺 K 線指標口徑仍待處理。各 agent 使用獨立工作樹，避免並行 Fugle／Massive 下載。

---

## Previous handoff · 2026-12-13T19:24+08:00

- **Updated at** `2026-12-13T19:24+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `52833db`。
- **Completed scope** 依實際依賴、前端、每日更新和部署程式整理五分鐘面試的網站技術棧。重點為 Django 模板搭配原生 JavaScript／Canvas 2D、兩個用途分離的 SQLite 檔、驗證後原子切換行情快照及 CI/CD。提供第二頁濃縮版與口頭講法，本輪僅更新交接及對話紀錄。
- **Untracked `data/local/` state** 未存取或重建。保留現役快照與原始快取，以及既有的 `.gitignore` 修改和未追蹤的 `mcp_feature_task.md`。
- **Verification** 以 `nl -ba pyproject.toml`、`nl -ba Dockerfile`、`nl -ba .github/workflows/checks.yml`、`nl -ba src/daily_stock_report/daily_update.py | sed -n '267,326p'` 及 `rg -n 'canvas|getContext' src/daily_stock_report/webapp/static/webapp/chart-renderer.mjs` 核對實作。文件編輯後以 `git diff --check -- docs/development-handoff.md docs/conversation-log.md` 及 `git diff -- docs/development-handoff.md docs/conversation-log.md` 檢查，並以 `git diff --cached --check` 查暫存差異。未執行應用測試或驗證正式站／瀏覽器。
- **Next / Constraints** 面試沿用三頁主講，正式 Hermes 串接驗收仍列為 027 T008 待辦。缺 K 線的指標口徑仍待決策。各 agent 使用獨立工作樹，避免並行 Fugle／Massive 下載。

---

## Previous handoff · 2026-12-12T18:15+08:00

- **Updated at** `2026-12-12T18:15+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `d30e71d`。
- **Completed scope** 依使用者補充的五分鐘時限，建議三頁主講、4 分 25 秒及轉場緩衝。明確說明可壓成兩頁及可用第四頁作備用的情況。更新 `docs/conversation-log.md` 及本交接。
- **Untracked `data/local/` state** 未存取。保留既有快照及快取。保留工作樹已有的 `.gitignore` 修改與未追蹤的 `mcp_feature_task.md`。
- **Verification** 讀取前一輪面試建議及交接，核對 `50 + 100 + 115 = 265` 秒。文件編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。未重跑應用測試或操作網站。
- **Next / Constraints** 尚無投影片製作要求。缺 K 線的相關決策仍待確認；依下方交接處理。各 agent 使用獨立工作樹，避免競爭 Fugle／Massive 下載。

---

## Previous handoff · 2026-12-12T15:32+08:00

- **Updated at** `2026-12-12T15:32+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `a97c9c1`。
- **Completed scope** 提供 Daily Stock Report 三頁面試介紹建議，含看盤使用流程、每日更新與 SQLite 發布流程、12/08 漏更復原，並提供各頁版面與講稿。僅更新交接和對話紀錄。
- **Untracked `data/local/` state** 未存取。保留快照及快取，無同步或重抓。保留未追蹤的 `mcp_feature_task.md`。
- **Verification** `sed -n '260,326p' src/daily_stock_report/daily_update.py` 核對發布門檻、原子替換和回讀；比對 README、025／026 規格、網站操作及 12/08 復原紀錄。文件編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。未重跑應用測試、查網站或擷取畫面。
- **Next / Constraints** 如製作投影片，使用遮蔽私密資訊的看盤截圖並確認個人分工。缺 K 線的 PR 與均線口徑仍待確認；後續依下列前次交接處理。各 agent 使用獨立工作樹，避免競爭 Fugle／Massive 下載。

---

## Previous handoff · 2026-12-12T15:27+08:00

- **Updated at** `2026-12-12T15:27+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `6366f51`。
- **Completed scope** 依使用者要求先討論缺 K 線的 PR 與均線行為。確認 `rs.py` 的 PR 需要固定收盤端點，但目前檢查整段連續性；`verification.py`、`technical_indicators.py` 與前端圖表需要完整均線視窗。方案和本機覆蓋數列於 [對話紀錄](conversation-log.md)，待使用者決定均線口徑，本輪僅更新交接文件。
- **Untracked `data/local/` state** 唯讀核對台股 12/11、美股 12/10 的本機 SQLite 及 6865 的既有 Fugle 原始檔。保留快照及快取，未補抓、重建或同步。根目錄未追蹤的 `mcp_feature_task.md` 保留。
- **Verification** `sqlite3 -readonly data/local/outputs/daily-web-bundle.sqlite3` 核對日期及排名狀態。`python3 -B -` 以唯讀 SQLite 計數固定端點皆有收盤但無樣本 PR 者，台股 380、美股 295，並核對原始快取確實沒回 6865 的 10 個日期。文件編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。未查官方成交、正式站或瀏覽器，未執行應用程式測試。
- **Next / Constraints** 確認 PR 端點與均線停牌口徑後，先更新需求摘要與 025／026 驗收，再加測試及實作。先用缺日清單驗 6865 的 06/09、10/13，依來源查得的真實成交或停牌證據處理。各 agent 使用獨立工作樹，避免同時啟動競爭的 Fugle／Massive 下載。

---

- **Updated at** `2026-12-08T22:49+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，本輪起點 `9bd4d54`。最近記錄的已驗證 Railway 程式版本 `34acd96`。
- **Completed scope** 更新 [Hermes 交接](integrations/hermes-handoff.md)，釐清本機路徑僅供開發交接或選用離線 demo；雲端透過股票站 HTTPS `/mcp/` 和專用 Bearer Token 查詢。
- **Untracked `data/local/` state** 未存取、同步或重建。保留既有快照及快取。
- **Verification** 核對串接指南的 HTTPS 與 Bearer 設定；最後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md docs/integrations/hermes-handoff.md`。未測試正式連線或執行應用程式測試。
- **Next / Constraints** 正式憑證就緒後執行 027 T008。各 agent 使用自己的工作樹，避免競爭行情下載。

---

- **Updated at** `2026-12-08T22:48+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `55fff38`。最近記錄的已驗證 Railway 程式版本 `34acd96`。
- **Completed scope** 說明正式 MCP 專用 Token 的 288 位元隨機強度、完整字串比對及外洩後兩端換值。僅更新交接與對話紀錄。
- **Untracked `data/local/` state** 本輪未存取或改動，保留既有快照及行情快取。
- **Verification** 查閱 Python `secrets` 文件。以 `python3 -` 斷言 `len(secrets.token_urlsafe(36)) == 48` 且解碼後長 36 位元組，只印尺寸。以 `rg -n 'MIN_MCP_TOKEN_LENGTH|_verify_bearer_token|compare_digest|Unauthorized' src/daily_stock_report/webapp/mcp_views.py` 核對完整 Bearer 比對。最後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。未查正式金鑰及部署設定。
- **Next / Constraints** 開通後依 [027 T008](../specs/027-readonly-mcp-server/tasks.md) 驗收實際 Hermes。各 agent 使用獨立工作樹並避免競爭行情下載。

---

- **Updated at** `2026-12-08T22:46+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `ee3994e`。最近記錄的已驗證 Railway 程式版本 `34acd96`。
- **Completed scope** 回答專用 MCP token 由專案管理者產生或沿用既有值，並說明 Railway 與 Hermes 注入位置。僅更新交接與對話紀錄。
- **Untracked `data/local/` state** 本輪未存取或改動，保留既有快照及行情快取。
- **Verification** `rg -n 'STOCK_REPORT_MCP_TOKEN|_MIN_TOKEN|compare_digest' src/daily_stock_report/webapp/mcp_views.py docs/integrations/hermes-mcp-setup.md` 核對設定名稱與比對方式，查閱 Railway Variables 與 Hermes MCP 官方文件。最後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。未查環境金鑰、未重測正式 HTTP 或 Hermes。
- **Next / Constraints** 開通後依 [027 T008](../specs/027-readonly-mcp-server/tasks.md) 實際驗收 Hermes。各 agent 使用獨立工作樹並避免競爭行情下載。

---

- **Updated at** `2026-12-08T22:42+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `e4afb9a`。最近記錄的已驗證 Railway 程式版本 `34acd96`。
- **Completed scope** 整理 Hermes 雲端串接最小交接：正式 HTTPS MCP URL、Streamable HTTP 及以環境變數引用的 Bearer token。連線後由 `tools/list` 取得工具和參數，先用 `get_pipeline_status` 驗收。自訂族群表由 Hermes 持有。
- **Untracked `data/local/` state** 本輪未存取或改動，保留既有快照及行情快取。
- **Verification** 比對 `docs/integrations/hermes-mcp-setup.md`、027 規格、MCP 程式與 Hermes 官方設定參考。無憑證執行 `curl -sS --max-time 10 -o /dev/null -w '%{http_code}\n' -X POST https://web-production-19dd57b3.up.railway.app/mcp/ -H 'Content-Type: application/json' --data '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'` 回 `404`，符合預設關閉行為。最後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。未修改正式服務設定、未做經驗證的 HTTP 或實際 Hermes 測試。
- **Next / Constraints** 決定開通後，在 Railway web 與 Hermes 執行環境分別配置相同專用 token，執行 [027 T008](../specs/027-readonly-mcp-server/tasks.md)。族群排行期間與最小覆蓋門檻待確認。各 agent 使用獨立工作樹並避免競爭行情下載。

---

- **Updated at** `2026-12-08T22:29+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `1c10263`。最近記錄的已驗證 Railway 程式版本 `34acd96`。
- **Completed scope** 說明上一輪測試的實際入口、兩種 `compare_relative_strength` 參數、六組輸出與排序口徑。只有一種工具共呼叫 12 次，直接用本機 Python 入口，未經 HTTP／Hermes。
- **Untracked `data/local/` state** 本輪未存取或改動，保留既有快照及行情快取。
- **Verification** `rg -n 'def call_tool|def _tool_compare_relative_strength|MAX_SCREEN_SYMBOLS|rs_pass' src/daily_stock_report/{mcp_server,rs}.py` 核對入口、批次上限與門檻行為。引用上一輪本機測試結果，本輪未重跑。最後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。
- **Next / Constraints** 依 [027 T008](../specs/027-readonly-mcp-server/tasks.md) 驗收實際 Hermes；動態族群的排序期間與覆蓋門檻維持待確認。各 agent 使用獨立工作樹並避免競爭行情下載。

---

- **Updated at** `2026-12-08T22:27+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `3c9cee2`。最近記錄的已驗證 Railway 程式版本 `34acd96`。
- **Completed scope** 驗證 Hermes 已有股票到族群對照表時，可用現有 RS 工具按成分股取得有效與跑贏基準的總檔數，在 Hermes 端排序。回傳 100 檔上限不限制命中總數。大規模查詢仍可另議唯讀批次聚合。本輪僅評估。
- **Untracked `data/local/` state** 唯讀本機美股 12/07 快照。未抓價、同步或重建。
- **Verification** `env PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -` 對 6 個模擬族群、各 300 檔，以同快照 US／QQQ 查 11/06 至 12/07。每組 `limit=1`，`min_gain_pct=-100` 回有效數，省略門檻回嚴格跑贏數，以比例取前五。12 次直接工具呼叫均成功，未測正式 HTTP、Hermes 或真實族群表。最後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。
- **Next / Constraints** 依 [027 T008](../specs/027-readonly-mcp-server/tasks.md) 驗收實際 Hermes，待確認排名視窗及覆蓋門檻再定案。台股盤後改善仍依前次紀錄等待確認。各 agent 使用獨立工作樹並避免競爭行情下載。

---

- **Updated at** `2026-12-08T22:24+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `149950b`。最近記錄的已驗證 Railway 程式版本 `34acd96`。
- **Completed scope** 查核 100 檔是首版前 N 摘要設計，未見數值 100 的效能推導。量測同一 RS 條件的全量回應體積，確認掃描先於截斷，主要增加序列化、傳輸及客戶端處理。僅評估。
- **Untracked `data/local/` state** 唯讀 12/07 美股快照，未修改、抓價或重建；以記憶體模擬輸出。
- **Verification** `git log --oneline -S 'MAX_SCREEN_LIMIT = 100' -- src/daily_stock_report/mcp_server.py` 定位 `ab20b58`；`git show 52c029e:specs/027-readonly-mcp-server/spec.md` 核對初始前 N 設計。用 `env PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -` 比對美股 1,736 檔範例，100 檔 JSON-RPC 77,514 bytes、全量同欄位 1,329,158 bytes、全量三欄 CSV 28,634 bytes。斷言模擬的前 100 筆與實際工具精確一致。最後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。未測 HTTP 傳輸、Hermes 模型上下文或正式負載。
- **Next / Constraints** 待確認 Hermes 全量輸出形式及快照一致性驗收，正式串接見 [027 T008](../specs/027-readonly-mcp-server/tasks.md)。台股盤後改善仍依前次紀錄等待確認。各 agent 使用獨立工作樹並避免競爭行情下載。

---

- **Updated at** `2026-12-08T22:23+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `79a8449`。最近記錄的已驗證 Railway 程式版本 `34acd96`。
- **Completed scope** 確認 `compare_relative_strength` 最多回 100 檔且無分頁，無法透過一次 MCP 查詢交付全量命中名單給 Hermes。看盤頁會持同一查詢條件按開啟時快照重算，顯示總數並可逐步展開。討論一次取得完整 CSV 或供後續計算的結果參照，未定案或實作。
- **Untracked `data/local/` state** 未存取或改動。保留既有快照及行情快取。
- **Verification** 檢查 MCP 參數、看盤 RS 入口、前端切片與「顯示更多」。`env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_mcp_server.py -k test_mcp_rs_link_preserves_small_threshold_in_website_request` → 1 passed、21 deselected。最後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。未重新測正式 HTTP、瀏覽器或 Hermes。
- **Next / Constraints** 若確認 Hermes 必須取全量，先定義完整輸出形式與快照一致性驗收。既有正式串接驗收見 [027 T008](../specs/027-readonly-mcp-server/tasks.md)。台股盤後改善仍依前次紀錄等待確認。各 agent 使用獨立工作樹並避免競爭行情下載。

---

- **Updated at** `2026-12-08T22:17+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `1b0d166`。最近記錄的已驗證 Railway 程式版本 `34acd96`。
- **Completed scope** 驗證現有 `compare_relative_strength` 可單次掃描全市場的兩交易日相對表現，依最低 RS 增幅篩選，再回傳依增幅排序的前 N 檔、命中總數與看盤連結。不需新增工具。僅更新交接及對話紀錄。
- **Untracked `data/local/` state** 唯讀本機美股 12/07 快照，未抓價、同步或重建。延續已核對的台股 12/08 資料已補發。
- **Verification** 用 `env PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -` 直接呼叫現有工具，US／QQQ、11/06 至 12/07、`min_gain_pct=5`、`limit=20`，命中 1,736 檔，按 RS 降序回 20 檔。首次 2.210 秒，同進程同參數快取命中 0.004 秒。最後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。未測正式 HTTP、並行負載或實際 Hermes。
- **Next / Constraints** 正式 Bearer 就緒後完成 [027 T008](../specs/027-readonly-mcp-server/tasks.md)。台股盤後漏更改善仍依前次交接等待確認。各 agent 使用獨立工作樹並避免競爭行情下載。

---

- **Updated at** `2026-12-08T22:02+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `2020620`，最近記錄的 Railway 正式程式版本 `34acd96`。
- **Completed scope** 檢討 12/08 收盤漏更及 12/09 復發風險。兩班皆取得 12/08 Fugle 指數。17:30 班對應櫃買中心的 HTTPS 連線約 30 秒後收尾，最符合讀取逾時；缺原始例外及 HTTP 路徑，無法證實精確端點或 15:30 同因。程式可重試部分 HTTP／`URLError`，但直接在讀取時拋出的 `TimeoutError`／連線中斷類例外可跳過重試。最後一班後只排明日，無以資料日期驗收的補救。正式 12/08 已補發，現行程式仍可能復發。
- **Untracked `data/local/` state** 本輪未讀寫快照或行情快取；延續上一階段已核對的台股 12/08、美股 12/07 正式與本機一致狀態。
- **Verification** 以 `sed -n '261,289p' src/daily_stock_report/market_data/tw_daily_batch.py`、`sed -n '428,458p' scripts/cloud_entrypoint.py`、`sed -n '73,99p' src/daily_stock_report/market_data/daily_sync.py` 核對讀取重試、排程迴圈及台股候選日期只判斷工作日的邊界。`rg --files tests` 確認有 `test_tw_daily_batch.py`、`test_cloud_scheduler.py`、`test_daily_update.py` 既有入口。最後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。本輪未重查正式環境或重跑測試。
- **Next / Constraints** 建議優先修台股官方盤後表讀取的有限退避重試及脫敏結構化日誌；驗證首次逾時後成功、耗盡仍保留既有快照、401 直接回報。下一步加最後一班後按正式行情日期、可信交易日及既有鎖觸發最多一次補跑，休市／已發布跳過，仍落後一次告警；覆蓋服務重啟與並行。待使用者確認才動程式。暫以 12/09 最後一班後核對正式台股日期為人工應對，未安排監控。

---

## Previous handoff · 2026-12-08T21:50+08:00

- **Updated at** `2026-12-08T21:50+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `a3541bd`。Railway 正式程式版本 `34acd96`。
- **Completed scope** 使用者授權補資料至正式機與本機。Railway 用既有更新流程及鎖，停用通知，台北 21:39:24 開始，21:47:05 完成 `complete / published_local`。Mac 接著同步並離線重建。兩端快照 ID 相同，台股 `2026-12-08`、美股 `2026-12-07`，ID `daily-tw-2026-12-08-us-2026-12-07-d5a262401f6b2d21dc2d`。程式、部署和憑證沒有改動，臨時 SSH 金鑰均撤銷。
- **Untracked `data/local/` state** Mac 同步 14 份檔案、重用 22 份，已重建 `outputs/daily-web-bundle.sqlite3` 及 `outputs/runs/20261208T134729530920Z/daily-screening-tw-2026-12-08-us-2026-12-07.xlsx`。保留新現役快照與正式機、Mac 原始快取。勿重抓 12/08 台股。
- **Verification**
  - 透過正式 `railway ssh` 執行 `/opt/venv/bin/python -u -c` 內的 `daily_update.main(['--config','/data/local/daily-update.json','--no-send'])`，使用 SQLite `mode=ro` 核對發布前後資料日期及 ID。`curl -fsS --max-time 12 -w '\nHTTP %{http_code}\n' https://web-production-19dd57b3.up.railway.app/healthz/` → 200。
  - `env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m daily_stock_report.railway_sync --project-id 2eec6278-cad7-4bae-8278-70039455f96b --environment-id production --service-id web` → `synced`、`snapshot_match: true`、`temporary_key_revoked: true`。
  - `sqlite3 -readonly data/local/outputs/daily-web-bundle.sqlite3` 檢查 `PRAGMA quick_check` → `ok`，比對 ID 並讀 `json_extract(series_json,'$[#-1]')` 確認 `2330`、`IX0001` 最後日 K 都為 12/08。`unzip -tq data/local/outputs/runs/20261208T134729530920Z/daily-screening-tw-2026-12-08-us-2026-12-07.xlsx` 完整性正常。未驗證正式登入頁內的個股流程。文件編輯後跑 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。
- **Next / Constraints** 官方表重試、逾時日誌與按日期補跑仍為討論案，待使用者授權才改動。保持 Railway 單一抓價端，Mac 只同步；避免同工作樹併發修改。

---

## Previous handoff · 2026-12-08T21:35+08:00

- **Updated at** `2026-12-08T21:35+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `584a53e`。最近記錄的已驗證 Railway 程式版本 `34acd96`。
- **Completed scope** 量測 12,306 筆美股的兩種相對強度讀取成本。已存純個股有效 PR 可直接讀；任選兩交易日相對 QQQ 則需讀價、比較並快取。建議跨題材聚合只回彙總，固定週期可隨每日快照預算。本輪僅評估。
- **Untracked `data/local/` state** 唯讀本機 12/07 快照，無抓價、同步或重建。排名標記 `blocked_incomplete`，`equity_eff_pr` 有效 4,701 筆、正式 `equity_pr` 0 筆。
- **Verification** 以 `env PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -` 量測唯讀三欄 SQLite 查詢 18.1 ms、103 個模擬群組依均值聚合 0.4 ms。直接呼叫 MCP `compare_relative_strength` 比較 11/06 至 12/07、QQQ，首次 1.855 秒、同進程同參數命中快取 0.011 秒、外部回傳上限 100。另驗證底層 `load_bundle_rs_comparison` 有效 11,818 筆、6,350 檔跑贏 QQQ。最後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。未驗收 Railway 負載、HTTP 或 Hermes。
- **Next / Constraints** 確認動態題材採純個股 PR 或固定期間對 QQQ 的相對表現，再決定聚合工具；正式 Hermes 驗收仍見 [027 T008](../specs/027-readonly-mcp-server/tasks.md)。保持單一抓價端並避免同工作樹並行修改。

---

- **Updated at** `2026-12-08T21:32+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `c7dc01d`。最近記錄的已驗證 Railway 程式版本 `34acd96`。
- **Completed scope** 評估美股萬筆下的前五強族群方案。官方分層排行可由現有工具一次讀取。Hermes 動態題材可先按唯一成分股分批及依快照快取；若名單長期涵蓋近全市場，建議另議股票端唯讀群組聚合工具。僅討論，未變更規格與功能。
- **Untracked `data/local/` state** 唯讀本機台美 12/07 現役快照；未補跑、抓價、同步或重建。
- **Verification** `env PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -` 確認美股候選 12,306 筆、`blocked_incomplete`，官方大／中／小類各回五筆且共用同一快照。另核對 `screen_stocks` 回傳上限及 HTTP 速率、請求大小限制。最後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。未測正式 HTTP、吞吐或 Hermes。
- **Next / Constraints** 正式 Bearer 就緒後完成 [027 T008](../specs/027-readonly-mcp-server/tasks.md)。大規模自訂排行待確認實際題材覆蓋與聚合口徑。任何 12/08 台股補跑照前次交接，保持單一抓價端並避免同工作樹並行修改。

---

- **Updated at** `2026-12-08T21:31+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `1d2eefe`，最近記錄的 Railway 正式程式版本 `34acd96`。
- **Completed scope** 討論恢復 12/08 收盤資料及避免再漏更。建議在 Railway 以現有鎖、正常抓價及停用通知單次補跑，確認正式 SQLite 台股行情日為 12/08、快照發布及 `/healthz/`。長期提案為官方表單次請求辨識暫時性逾時、斷線和不完整回應後有限重試，僅記錄來源、錯誤類型、次數與耗時；下午最後一班後若正式台股日期落後預期交易日，限定一次補跑，持續落後再告警。401 或完整性失敗維持專門處置與既有發布保護。使用者要求先討論，未確認新規格或實作。
- **Untracked `data/local/` state** 未讀寫或補跑，保留 12/08 診斷時的台美 12/07 正式與本機快照及 12/08 原始快取。
- **Verification** `rg -n 'DEFAULT_TAIPEI_SLOTS|def _official_get|except URLError|def fetch_tw_daily_batch|sources_ok|def _scheduler_loop|_safe_failure_reason|previous_result_retained' src/daily_stock_report/cloud_runtime.py src/daily_stock_report/market_data/tw_daily_batch.py src/daily_stock_report/daily_update.py scripts/cloud_entrypoint.py` 核對既有排程、重試區塊與保留舊版行為。最後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。本輪未重查正式環境或執行程式測試。
- **Next / Constraints** 補跑及實作均待使用者選定。若確認變更，先對齊現役規格與測試，覆蓋首次逾時後成功、持續失敗保留舊版、已發布／休市跳過及無重複抓價。保持唯一抓價執行點，依既有規則避免同工作樹並行修改。

---

## Previous handoff · 2026-12-08T21:30+08:00

- **Updated at** `2026-12-08T21:30+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `26ecd73`。最近記錄的 Railway 正式程式版本 `34acd96`。
- **Completed scope** 核對 027 MCP 能提供動態題材排行所需的逐股資料。官方族群工具不讀 Hermes 題材表，跨題材聚合與強勢定義由 Hermes 負責。本輪僅評估，未確認新產品規則或改功能。
- **Untracked `data/local/` state** 唯讀本機現役 SQLite，台股快照 12/07，`ranking_status=blocked_incomplete`。未抓價、同步或重建。
- **Verification** `env PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -` 直接呼叫 `screen_stocks`，以 5 批確認 420 個代碼完整回傳且共用快照，用 9 個模擬題材做本機前五名聚合。未測 HTTP、Railway 負載、實際 Hermes 或使用者題材表。文件編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。
- **Next / Constraints** 正式 Bearer 就緒後，依 [027 T008](../specs/027-readonly-mcp-server/tasks.md) 驗收實際 Hermes。動態排行需確認強勢定義與缺資料處理，再於 Hermes 專案實作及驗收。各 agent 使用獨立工作樹，避免競爭 Fugle／Massive 下載。

---

- **Updated at** `2026-12-08T21:23+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，查核基準 `7ba5966`。最近記錄的 Railway 正式程式版本 `34acd96`。
- **Completed scope** 唯讀診斷 12/08 台股未發布。09:30 班於台北 10:49:48 成功發布台美 12/07。15:30、17:30 班各在 15:31:14、17:31:34 回 `acquisition_failed` / `unexpected_failure` / `previous_result_retained`。兩次 Fugle `IX0001` 原始快取皆有 12/08。17:31:03 至 17:31:33 的同條 HTTPS 連線目的位址符合櫃買中心 DNS，約 30 秒收尾即發生失敗，符合官方表讀取逾時。正在線日誌未保存實際例外及 HTTPS 路徑。事後從同一 Railway 容器驗證上市、上櫃、興櫃三張 12/08 官方表都可取得並解析，既有 2,723 檔母體缺漏 0。
- **Untracked `data/local/` state** 本機及 Railway 已發布 SQLite 仍是台美 12/07，`daily-tw-2026-12-07-us-2026-12-07-9c6074924b3edd8e3b94`。保留 Railway 兩次已下載的 Fugle 指數快取。本輪沒有補跑、重建或同步，臨時 SSH 金鑰已撤銷。
- **Verification**
  - `railway logs --project 2eec6278-cad7-4bae-8278-70039455f96b --environment production --service web --since 2026-12-08T01:20:00Z --lines 100 --filter '@schema:cloud-scheduler-v1' --json` → 09:30 成功，下午兩班抓取失敗。相同 Railway 範圍以 `--dns --since 2026-12-08T09:31:02Z --until 2026-12-08T09:31:05Z --lines 20 --json` 與 `--network --direction egress --since 2026-12-08T09:31:02Z --until 2026-12-08T09:31:35Z --lines 30 --json` 比對 TPEx DNS 與 30 秒連線。
  - 正式機以 `railway ssh` 執行 `/opt/venv/bin/python -u -c` 查 SQLite `mode=ro`、`daily-update-status.json`、12/08 Fugle 索引及查三張官方公開表。`curl -fsS --max-time 12 -w '\nHTTP %{http_code}\n' https://web-production-19dd57b3.up.railway.app/healthz/` → 200。本機用 `sqlite3 -readonly data/local/outputs/daily-web-bundle.sqlite3 "SELECT * FROM meta WHERE key IN ('snapshot_id','as_of_TW','as_of_US');"` → 台美 12/07。
  - `env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -` 用 mock 對 `_official_get` 的 `response.read()` 注入 `TimeoutError`、`ConnectionResetError`；兩者都在第一次嘗試向外拋出。文件最後編輯後跑 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。未重跑完整更新或應用程式測試。
- **Next / Constraints** 本輪只查因。下一次排程 12/09 09:30。日後若授權補跑或處理官方表的讀取逾時，需保持唯一抓價執行點，保留快取與已發布快照。避免多代理同時編輯同一工作樹。

---

## Previous handoff · 2026-12-08T21:18+08:00

- **Updated at** `2026-12-08T21:18+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，本輪查核基準 `999bb75`，最近記錄的已驗證 Railway 程式版本 `34acd96`。
- **Completed scope** 核對 027 MCP 的功能規格、Python 工具定義、HTTP 入口與 Hermes 串接指南位置，並提供閱讀順序。僅更新交接與對話紀錄。
- **Untracked `data/local/` state** 未存取或更新，保留現役快照及快取。
- **Verification** 以 `rg -n` 核對規格章節、工具定義及 HTTP 入口。最後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。未執行應用程式測試或查詢正式站。
- **Next / Constraints** 依 [Hermes 新專案交接](integrations/hermes-handoff.md) 先以合成資料驗收。正式 Bearer 就緒後完成 [027 T008](../specs/027-readonly-mcp-server/tasks.md)，再接 Telegram。各 agent 使用獨立工作樹，避免競爭 Fugle／Massive 下載。

---

- **Updated at** `2026-12-08T21:16+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，本輪查核基準 `18390e3`，最近記錄的已驗證 Railway 程式版本 `34acd96`。
- **Completed scope** 核對並說明 027 唯讀 MCP 已實作的 8 個工具與三個應用情境，並查明 Hermes 正式串接狀態。僅更新交接與對話紀錄。
- **Untracked `data/local/` state** 未存取或更新，保留現役快照及快取。
- **Verification** 核對 `mcp_server.py` 的工具定義與分派、027 規格、待辦與 Hermes 交接。最後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`，無空白錯誤。未執行應用程式測試或重查正式 MCP 端點。
- **Next / Constraints** 依 [Hermes 新專案交接](integrations/hermes-handoff.md) 先以合成資料驗收。正式 Bearer 就緒後完成 [027 T008](../specs/027-readonly-mcp-server/tasks.md)，再接 Telegram。各 agent 使用獨立工作樹，避免競爭 Fugle／Massive 下載。

---

- **Updated at** `2026-12-07T22:40+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，本輪起點 `97c673c`，最近驗證的 Railway 正式程式版本 `34acd96`。
- **Completed scope** 建立 [Hermes 新專案交接](integrations/hermes-handoff.md)，整理獨立專案分工、合成資料至正式 MCP 驗收順序、Telegram 後續工作及跨 repo 回報方式。
- **Untracked `data/local/` state** 未讀、抓價、同步或重建。保留現役快照及快取。
- **Verification** `git diff --check -- docs/development-handoff.md docs/conversation-log.md docs/integrations/hermes-handoff.md`，另以 Python 檢查新交接的相對連結與 Markdown 檔案格式。核對 027 規格、待辦、實作與 Hermes 官方文件。未執行應用程式測試、Hermes、正式 Bearer 查詢或 Telegram 驗收。
- **Next / Constraints** 新專案先做 Hermes 合成資料驗收。正式 Bearer 就緒後完成 [027 T008](../specs/027-readonly-mcp-server/tasks.md)，再接 Telegram。各 agent 寫自己的工作樹，避免競爭 Fugle／Massive 下載。

---

- **Updated at** `2026-12-07T22:23+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，診斷基準 `50515d4`，最近驗證的 Railway 正式程式版本 `34acd96`。
- **Completed scope** 唯讀查核 6865 圖表斷線。比對 `chart-model.mjs`、`chart-renderer.mjs`、`screener.mjs`、`web_bundle.py` 與本機 12/07 快照。252 日視窗中 6865 缺 10 根日 K，基準 IX0001 無缺。SMA50 與成交量 20MA 要求完整滾動視窗，RS 僅缺日中斷。未改程式。
- **Untracked `data/local/` state** 唯讀查詢現役 SQLite；未抓價、同步或重建。12/07 正式補跑及 Mac 同步已完成，保留現役快照及快取。
- **Verification** `sqlite3 -readonly data/local/outputs/daily-web-bundle.sqlite3` 核對 schema 和快照；`python3 -B -` 以唯讀 SQLite 的 `sessions_TW`、`candles.series_json` 重算 SMA50／150／200、量20、RS 可用區間，游標 SMA50 46.122、均量 44885.55、收盤 48.55 和量 2323 與圖一致。Node 未安裝；未查即時瀏覽器或上游歷史缺日原因。文件最後以 `git diff --check -- docs/development-handoff.md docs/conversation-log.md` 檢查。
- **Next / Constraints** 本次診斷完成。若後續需追溯缺日原因，可核對個股官方歷史與供應商原始資料。保持單一抓價點，避免同工作樹並行編輯及競爭 Fugle／Massive 下載。

---

- **Updated at** `2026-12-07T22:22+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，前一提交 `2f460de`。最近驗證的 Railway 正式程式版本 `34acd96`。
- **Completed scope** 使用者已更新 Mac Fugle 金鑰。Mac 及 Railway 正式容器的 Fugle `IX0001` 12/07 歷史日 K 均回 200 且有當日日 K。僅原子更新 Railway private Volume 憑證檔的 `FUGLE_API_KEY`；正式單次補跑 `complete / finished`，台股 12/07、美股 12/04。Mac 隨後離線重建，兩端 snapshot ID 均為 `daily-tw-2026-12-07-us-2026-12-04-211e9d9c9413bdef208d`。無程式或部署改動，無對外通知。
- **Untracked `data/local/` state** 正式已抓價；Mac 經同步下載 10 檔、複用 21 檔，發布同一快照的 SQLite 與 `outputs/runs/20261207T141941990309Z/daily-screening-tw-2026-12-07-us-2026-12-04.xlsx`。保留現役快照、憑證與原始快取，無須再補抓 12/07。
- **Verification** 以 HTTPS 單筆測 Mac 新金鑰，Railway 僅由 SSH stdin 接收 Fugle 值且驗證後寫入。正式 `python3 -m daily_stock_report.daily_update --config /data/local/daily-update.json --no-send` exit 0；本機依 LaunchAgent 的 ProgramArguments 執行 `daily_stock_report.railway_sync` exit 0、`snapshot_match=true`。兩把操作用臨時 SSH 公鑰均已撤銷。發布後 `curl --silent --show-error --fail --max-time 12 https://web-production-19dd57b3.up.railway.app/healthz/` 成功；以 Python `sqlite3` 唯讀驗證市場日與 snapshot、`zipfile.is_zipfile` 驗證 Excel 容器、`git diff --check -- docs/development-handoff.md docs/conversation-log.md`。未做正式登入或應用程式測試。
- **Next / Constraints** 12/07 收盤補跑完成，恢復例行 Railway 抓價與 Mac 同步。快照仍標示全市場 PR 覆蓋未完整，台股有 2,042／2,723 檔具完整或部分 PR 成分。保持單一抓價點，禁止並行編輯同一工作樹或競爭 Fugle／Massive 下載。

---

- **Updated at** `2026-12-07T22:00+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，前一提交 `07694de`。最近驗證的 Railway 正式程式版本 `34acd96`。
- **Completed scope** 查核 Fugle 行情金鑰有無進入 GitHub。現有本機 Fugle 值在本機 `origin/main` 1,606 個及全部本機 refs 1,661 個可達 blob 精確比對均 0；部署紀錄確認經 SSH 搬入 Railway Volume。
- **Untracked `data/local/` state** 未修改；記憶體比對，僅輸出計數，未抓價或重建。
- **Verification** `git check-ignore -v data/local/market-data-credentials/keys.json` 顯示忽略；`git ls-files -- data/local/market-data-credentials/keys.json` 與 `git log --all --oneline -- data/local/market-data-credentials/keys.json` 均空。以 `git rev-list --objects --no-object-names` 加 `git cat-file` 精確比對；`git ls-remote origin HEAD` 因 DNS 失敗；未查 GitHub 線上設定、Actions 日誌或未同步 refs。最後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。
- **Next / Constraints** 待有效 Fugle 金鑰配置後驗證 `IX0001` 並補跑 12/07。保留現役快照與本機快取，避免同工作樹並行修改及競爭 Fugle／Massive 下載。

---

- **Updated at** `2026-12-07T21:58+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，前一提交 `cc02fd2`。最近驗證的 Railway 正式程式版本 `34acd96`。
- **Completed scope** 追溯 2026-11-17 Railway 首次上線。Antigravity 透過 Railway CLI 裝置授權後，把 Mac 行情憑證檔與快取打包經 SSH 傳入 `stock-data` Volume。本機與雲端於初次複製時來源相同。現值未比對，且紀錄未見後續輪替。下午修復的是匯入檔案的 ownership。
- **Untracked `data/local/` state** 無變更，未讀憑證值、抓價、同步或重建。
- **Verification** 核對上線日與匯入權屬修復的對話紀錄及 `docs/integrations/cloud-deployment.md`。本目錄 `railway status` 回覆未連結專案。最後編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。現值相等性與應用程式未實測。
- **Next / Constraints** 待有效 Fugle 行情金鑰配置後驗證 `IX0001` 並補跑 12/07。保持單一抓價執行點，保留現役快照與本機快取。避免同工作樹並行編輯或競爭 Fugle／Massive 下載。

---

- **Updated at** `2026-12-07T21:50+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，前一提交 `63e719d`。最近驗證的 Railway 正式程式版本 `34acd96`。
- **Completed scope** 使用者確認先前的 Fugle 行情 API 到期，詢問 Railway 儲存與 Mac 共用金鑰的安全性。現行正式抓價讀 private Volume 的 `market-data-credentials/keys.json`，Mac 同步與離線重建無須 Fugle 金鑰。建議更換時讓 Railway 正式服務獨用新行情金鑰，有直接開發測試需求再使用獨立金鑰（依 Fugle 帳戶可用設定）。若未來改為 Railway Sealed Variable，可降低介面與 API 端讀回風險，執行中的服務仍可讀取，現有程式未接入此機制。未有新的實作決策。
- **Untracked `data/local/` state** 本機金鑰檔權限 `0600`，未列於 Git；僅查檔案中繼資料。沒有讀取、比對或更換任一行情金鑰，本輪未抓價、同步或重建。12/07 補跑受阻與 12/04 現役快照證據見下一份交接。
- **Verification** `git check-ignore -v data/local/market-data-credentials/keys.json` → `.gitignore:18:data/local/`；`git ls-files -- data/local/market-data-credentials/keys.json` → 空白；`stat -f '%Sp' data/local/market-data-credentials/keys.json` → `-rw-------`。核對 `cloud_runtime.py`、`daily_inputs.py`、`market_data/daily_sync.py`、Mac 同步指南和 [Railway Variables](https://docs.railway.com/variables)、[Railway Security](https://docs.railway.com/enterprise/security)、[Fugle 行情 API](https://developer.fugle.tw/docs/data/http-api/getting-started/)。文件最後編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。未確認兩端金鑰內容是否相同、未驗證新憑證或重跑測試。
- **Next / Constraints** 待有效的 Fugle 行情金鑰由使用者經安全途徑提供或配置後，依先前流程驗證 `IX0001` 並補跑 12/07。Mac 維持由 Railway 同步；保持抓價單一執行點、保留現役快照與快取。Hermes 規劃與重構核准依前次交接。

---

## Previous handoff · 2026-12-07T21:44+08:00

- **Updated at** `2026-12-07T21:44+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，前一提交 `14025dc`。Railway 正式程式版本 `34acd96`。
- **Completed scope** 依使用者指示於正式 Railway `web` 單次補跑，沿用正式並行鎖與設定，停用通知。21:42:27 開始，21:43:09 在抓價階段失敗。單次行程的診斷確認 Fugle `GET /marketdata/v1.0/stock/historical/candles/IX0001` 回 HTTP `401`。補跑結束後，持同一正式鎖對相同 Fugle 端點做單次查核，HTTP 和 JSON 狀態碼皆為 `401`、回應為 `Unauthorized`。依 [Fugle 官方錯誤代碼](https://developer.fugle.tw/docs/data/error_codes/)，正式環境現用的行情金鑰無法通過驗證；回應沒有說明金鑰為何失效。補跑前後均未改程式、切換部署或更換行情金鑰。
- **Untracked `data/local/` state** 本機快取未寫入。正式機保留台美 `2026-12-04` 已發布快照 `daily-tw-2026-12-04-us-2026-12-04-bad6c31a0692a03ebfed`。補跑依原流程寫入新的失敗狀態及本次抓價暫存紀錄，未發布 12/07。兩把臨時 Railway SSH 金鑰均已撤銷。
- **Verification**
  - 透過 `railway ssh` 在正式機以 `/opt/venv/bin/python -u -c` 呼叫既有 `daily_update.main(['--config','/data/local/daily-update.json','--no-send'])`，僅在記憶體附加 HTTP 狀態與端點診斷。退出碼 1，`acquisition_failed` / `provider_rejected` / `previous_result_retained`。
  - 再以 `railway ssh` 使用 `/opt/venv/bin/python -u -c` 讀正式 SQLite `mode=ro` 的 `snapshot_id`、`as_of_TW`、`as_of_US`，並以 `X-API-KEY` 向 `IX0001` 送一次 `from=2026-12-07&to=2026-12-07` 日 K 查核，HTTP 401、JSON 401。正式 SQLite 與 `sqlite3 -readonly data/local/outputs/daily-web-bundle.sqlite3 "SELECT * FROM meta WHERE key IN ('snapshot_id','as_of_TW','as_of_US');"` 都是台美 12/04。
  - `curl -fsS --max-time 12 -w '\nHTTP %{http_code}\n' https://web-production-19dd57b3.up.railway.app/healthz/` → 200。文件最後編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。未執行程式測試或驗證新的行情金鑰。
- **Next / Constraints** 解除阻礙需在 Fugle 行情 API 帳戶取得有效金鑰，經安全途徑更新 Railway 的 Fugle 行情憑證，先以 `IX0001` 確認 HTTP 200 再補跑。保留已發布快照與快取，禁止同時啟動競爭的 Fugle／Massive 抓價。Hermes 待辦見下方交接。

---

## Previous handoff · 2026-12-07T21:40+08:00

- **Updated at** `2026-12-07T21:40+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，本輪起點 `ef46acc`，上次確認的 Railway 股票站程式版本 `34acd96`。
- **Completed scope** 使用者重視長期獨立發版。建議從 Hermes 首版起使用獨立 Git repo、CI 與部署，Railway 可沿用同一 workspace 下的獨立 Project。股票端保有行情、篩選與公開唯讀 MCP 契約。Hermes 端保有技能、Telegram、排程、題材、對話與持久狀態。雙方以 HTTPS MCP 與服務憑證串接，Hermes 使用工具提供的看盤網址。建議仍待使用者決定。
- **Untracked `data/local/` state** 純架構討論，未讀寫市場快照、未抓取行情。保留快取與未追蹤筆記。12/07 台股更新診斷與後續條件見下方上一份交接。
- **Verification** 核對 `mcp_server.py` 的協議協商、工具清單、輸出欄位與單次 100 檔限制，`mcp_views.py` 的 HTTP 邊界、027 T008、Hermes skill 範本、`.github/workflows/checks.yml` 與 [Hermes MCP 官方文件](https://hermes-agent.nousresearch.com/docs/user-guide/features/mcp)。最後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md` 並檢閱差異。未執行應用程式測試、開通正式 MCP 或建立 Git repo／雲端部署。
- **Next / Constraints** 拍板後先定義 Hermes 首版使用的業務契約、合成資料與故障隔離驗收；固定已實測 Hermes 版本，分別測試股票端候選版和 Hermes 候選版對既有正式介面的相容性。正式 T008 與 Bearer 啟用仍待辦。抓價、同工作樹與待審重構沿用既有規則。

---

## Previous handoff · 2026-12-07T21:37+08:00

- **Updated at** `2026-12-07T21:37+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，前一提交 `7e99394`。Railway 正式程式版本 `34acd96`。
- **Completed scope** 唯讀診斷 12/07 台股收盤快照未發布。Railway 開機離線重建占用 15:30，於 15:31:36 完成發布台美 12/04。17:30 正常啟動並於 17:30:49 在 `acquisition` 回報 `provider_rejected`、`previous_result_retained`。同一時段在失敗前約 5 秒兩次成功解析 `api.fugle.tw`，加上當時已有美股 12/04 資料及台股抓價的執行路徑，證據指向 Fugle 台股 API。保存的日誌省略原始端點及 HTTP 狀態碼。20:46 新部署啟動後僅執行啟動檢查，下一班仍為 12/08 09:30（台北時間）。
- **Untracked `data/local/` state** SQLite 唯讀查得台美日期仍為 `2026-12-04`、快照 `daily-tw-2026-12-04-us-2026-12-04-bad6c31a0692a03ebfed`。未抓價、補跑、同步或重建；保留所有快取與既有未追蹤筆記。
- **Verification**
  - `railway logs 4cd2d79e-4388-447d-90dd-f96b98fcd79f --project 2eec6278-cad7-4bae-8278-70039455f96b --environment production --service web --since 2026-12-07T07:25:00Z --lines 80 --filter '@schema:cloud-scheduler-v1' --json` → 12/04 發布、17:30 抓價失敗及次日 09:30。
  - `railway logs --project 2eec6278-cad7-4bae-8278-70039455f96b --environment production --service web --since 2026-12-07T06:55:00Z --lines 60 --filter '@schema:cloud-scheduler-v1' --json` → 新部署啟動檢查及次日 09:30。
  - `railway logs --project 2eec6278-cad7-4bae-8278-70039455f96b --environment production --service web --dns --since 2026-12-07T09:30:08Z --until 2026-12-07T09:30:50Z --lines 100 --json | jq -c '{timestamp,qname,rcode}'` → 兩筆 Fugle DNS `NOERROR`。
  - `curl -fsS --max-time 12 -w '\nHTTP %{http_code}\n' https://web-production-19dd57b3.up.railway.app/healthz/` → 200。`sqlite3 -readonly data/local/outputs/daily-web-bundle.sqlite3 "SELECT * FROM meta WHERE key IN ('snapshot_id','as_of_TW','as_of_US');"` → 台美 12/04。
  - 文件最後編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`。未驗證供應商原始 HTTP 回應及正式站登入後頁面，應用程式未變更，未重跑測試。
- **Next / Constraints** 本輪只診斷。待下一次排程結果再辨別是否持續發生；後續若獲授權追查原始回應，應保留目前已發布快照及原始快取，禁止同時啟動競爭的 Fugle／Massive 抓價或與其他代理編輯同一工作樹。Hermes 與 MCP 待辦見下方交接。

---

## Previous handoff · 2026-12-07T21:35+08:00

- **Updated at** `2026-12-07T21:35+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，本輪起點 `13ad4a9`，Railway 股票站程式版本仍為 `34acd96`。
- **Completed scope** 使用者先討論 Hermes 開發位置與雲端主機選擇。建議首版沿用現有 Git repo 的技能、工具契約與驗收資料，在同一 Railway workspace 建獨立 Project 與 Hermes 常駐服務，採官方固定版映像、獨立 `/opt/data`、Telegram 單一輪詢程序和指定使用者白名單。透過公開 HTTPS 加 Bearer 呼叫既有唯讀 MCP。遠端模型 API、單人 Telegram 與輕量查詢優先 Railway；實測長期成本或本機轉錄、瀏覽器、主機控制需求成立後再評估 VPS。建議仍待使用者選定，未新增程式、雲端資源、憑證或自動化。
- **Untracked `data/local/` state** 純需求討論，未查寫本機快照或發出行情請求。保留現役快取、報表與既有未追蹤筆記。
- **Verification** 查閱 [Hermes Docker](https://hermes-agent.nousresearch.com/docs/user-guide/docker)、[Hermes MCP](https://hermes-agent.nousresearch.com/docs/user-guide/features/mcp)、[Railway 計價](https://docs.railway.com/pricing/plans) 與 [DigitalOcean Droplet 計價](https://www.digitalocean.com/pricing/droplets)，對照 `027`、部署指南和 GitHub CI。最後編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md` 並檢閱差異。本輪未執行應用程式測試、實測 Hermes 用量或正式連線。
- **Next / Constraints** 使用者選定之後，先定義 `027` T008 的 Telegram 端到端與失敗驗收，再處理獨立 worker、測試環境、正式 Bearer 規劃與手機看盤。技能範本初篩上限應對齊 `screen_stocks` 的 100。第一輪串接以合成資料驗證測試環境，正式啟用與憑證只在指定環境處理。工作樹、抓價並行與重構核准依既有規則。

---

## Previous handoff · 2026-12-07T20:48+08:00

- **Updated at** `2026-12-07T20:48+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，程式與驗收提交 `34acd96` 已推送 `origin/main` 並部署至 Railway。Antigravity 先前完成的 `history-guard-v3`、`027` 首版與 12/04 同步證據收錄於下方上一份交接。
- **Completed scope** 接手時發現 Antigravity 下午已完成原中斷階段。復驗後修正 [027](../specs/027-readonly-mcp-server/spec.md) 的看盤交接。預設與只指定族群的選股連結明示 `mode=all`。外部條件無成分時顯示零筆，重新載入快照仍保留條件。返回原草稿時取消待處理的搜尋與篩選，保留原設定。雙日期 RS 的同分順序、帶標點的代碼排序與科學記號門檻在主流程對齊網站與 MCP。修改限於 `mcp_server.py`、看盤 view／模組、測試與 027 規格文件。
- **Untracked `data/local/` state** 使用 `sqlite3 -readonly data/local/outputs/daily-web-bundle.sqlite3` 確認 `PRAGMA quick_check = ok` 及台美 12/04 快照 `daily-tw-2026-12-04-us-2026-12-04-bad6c31a0692a03ebfed`，既有同步紀錄為 `already_synced`。本輪未啟動抓價、快照重建或同步，保留現役資料與根目錄的未追蹤檔 `mcp_feature_task.md`。
- **Verification**
  - `env PYTHONDONTWRITEBYTECODE=1 STOCK_REPORT_STATE_DIR=/private/tmp/daily-stock-relay-pytest-20261207 .venv/bin/python -m pytest -q -p no:cacheprovider` → `1158 passed`。 `sh scripts/check_frontend.sh` → `36 pass, 0 fail`。
  - `.venv/bin/stock-report-web check --settings=daily_stock_report.webapp.settings.test` → 0 issues，`.venv/bin/stock-report-web makemigrations --check --dry-run --settings=daily_stock_report.webapp.settings.test` → No changes detected，`uv build --out-dir /private/tmp/daily-stock-relay-dist-20261207` → wheel、sdist 成功。
  - `env PYTHONDONTWRITEBYTECODE=1 STOCK_REPORT_STATE_DIR=/private/tmp/daily-stock-relay-http-final-20261207 STOCK_REPORT_SMOKE_PORT=8776 sh scripts/check_web_http.sh` → 11 項 passed。以 `scripts/prepare_web_smoke.py --synthetic-bundle` 建隔離環境，在本機瀏覽器核對預設連結 4 檔、返回 Minervini 草稿、無成分族群／交易所／類別均 0 檔，以及 `1e-7` 雙日期 RS 比較成功並與工具同為 4 檔。
  - [GitHub Checks 47823238204](https://github.com/randychen1013/daily-stock-report/actions/runs/47823238204) 同 SHA 成功。Railway 正式 `web` 部署 `7f659a5b-1af8-41fb-8550-667dbb59c427` 為 `SUCCESS`、舊版已退出。正式 `GET /healthz/` → 200，`GET /login/` → 已核對完整 build SHA，無 Bearer 的 `POST /mcp/` → 404。
  - 交接與對話紀錄最後編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`，Hermes 客戶端與正式站登入後的看盤流程尚未驗收。
- **Next / Constraints** `027` 的 T008 是外部 Hermes 正式串接。待指定 Hermes 環境並啟用 Railway 的 `STOCK_REPORT_MCP_TOKEN` 後，以受控憑證驗證握手、八項工具和看盤連結。禁止併發啟動 Fugle／Massive 抓價或多個代理編輯同一工作樹。待審重構 `48ac4ec` 維持既有核准規則。

---

## Previous handoff · 2026-12-07T15:50+08:00

- **Updated at** `2026-12-07T15:50+08:00`
- **Last Agent** `Antigravity`
- **Branch / Commit** `main` 功能提交並已推送部署 `ade72bf`（含 `ab20b58` `027` 雲端純唯讀 MCP Server、`891c9c8` `history-guard-v3` 有界法人改制重掛牌防線與 `ade72bf` 跨執行期深連結對齊及審視測試；`origin/main` = `ade72bf`）＋本交接與對話紀錄提交（純文件提交依規範不重推遠端避免無謂重部署）。
- **Completed scope** 依使用者指示一次完成 `history-guard-v3` 修復、`027` 唯讀 MCP Server 嚴格三連審補測試、Railway 正式機部署上線與本機 `12/04` 快照同步：
  1. **`history-guard-v3` 有界同代碼改制重掛牌放行**（[daily_update.py](../src/daily_stock_report/daily_update.py#L129-L216)、[026 規格](../specs/026-daily-screener-website/spec.md)）：非基準標的於新舊版皆具已驗證 `stocks.listed_on`、`new_listed_on > old_listed_on` 落在交易日曆內、新版具 `>= new_listed_on` 非零量有效棒且 `>= new_listed_on` 既有觀測日 100% 零缺漏時，豁免 `< new_listed_on` 舊法人歷史棒（如美股 `PBT` 改制為 `PBT Land and Minerals, Inc.`），並設每市場單次 `<= 5` 檔上限防系統性誤改。
  2. **部署前嚴格審視與連續三輪零瑕疵補測試**（[mcp_server.py](../src/daily_stock_report/mcp_server.py)、[chart-model.mjs](../src/daily_stock_report/webapp/static/webapp/chart-model.mjs)、[screener.mjs](../src/daily_stock_report/webapp/static/webapp/screener.mjs)）：前期審查攔截並修復 `FILTER_SCHEMA_CATALOG` 欄位對齊（`rs_today_at_high`／`rs_today_breakout` 等 47 欄全實測校驗）、`partitionConfigFiltersForDom` 保留 `gt`/`lt`/`known` 非表單條件、`?exclude=` 深連結雙端一致與嚴格字串參數檢查後歸零重算；隨後連續通過 Audit A／B／C 三輪零生產瑕疵審查並逐輪新增邊界、混合歸責復原與 Python↔Node 跨執行期等價測試。
  3. **正式機與本機雙端上線同步**：Railway 部署 `4cd2d79e`（`ade72bf`）達 `SUCCESS`，`startup_rebuild` 自動離線發布 `TW 2026-12-04 / US 2026-12-04`，`/mcp/` 在未設 `STOCK_REPORT_MCP_TOKEN` 下預設安全回 `404`。
- **Untracked `data/local/` state** **Railway 雲端與本機 Mac 現已完全同步並發布最新快照 `daily-tw-2026-12-04-us-2026-12-04-bad6c31a0692a03ebfed`（`TW 2026-12-04 / US 2026-12-04`）**，零外部行情 API 重抓；兩端 `last-held-fingerprint.json` 已自動清除並更新 `last-published-fingerprint.json`，保留現役快取、最近 7 份 `.xlsx` 與根目錄未追蹤檔 `mcp_feature_task.md`（**請勿誤刪或重抓 API**）。
- **Verification**
  - 程式碼最後修改後：`PYTHONDONTWRITEBYTECODE=1 STOCK_REPORT_STATE_DIR=/tmp/stock-full-pytest .venv/bin/python -m pytest -p no:cacheprovider` **`1150 passed in 9.59s`**；`sh scripts/check_frontend.sh` **`34 pass, 0 fail`**；Django `check`（`0 issues`）、`makemigrations --check --dry-run`（`No changes detected`）、`uv build` 通過；`STOCK_REPORT_STATE_DIR=/tmp/stock-http-smoke sh scripts/check_web_http.sh` 真實跨程序 HTTP 冒煙 `"status": "passed"`。
  - 線上與同步實測：Railway 部署 `4cd2d79e` `SUCCESS`，`startup_rebuild` 於 `2026-12-07T07:31:36Z` 完成 `"status": "complete", "website_status": "published_local", "market_dates": {"TW": "2026-12-04", "US": "2026-12-04"}`；`curl /healthz/` 回 `200`、`POST /mcp/` 回 `404`；本機執行 `railway_sync` 回傳 `"status": "synced", "snapshot_match": true, "temporary_key_revoked": true`；本機 `daily-web-bundle.sqlite3` `PRAGMA quick_check = ok` 且 `ReadOnlyStockMcpServer` 實庫唯讀查核通過；`git diff --check` 通過。
- **Next / Constraints** 下次雲端排程為今日 `2026-12-07T17:30:00+08:00`（抓取今日 12/07 台股收盤）。若要啟用雲端 Hermes 連線正式機 `/mcp/`，只需依 [hermes-mcp-setup.md](integrations/hermes-mcp-setup.md) 於 Railway Variables 設定 `>= 32` 字元之 `STOCK_REPORT_MCP_TOKEN` 即可開通。既有維運優化待辦與待審重構（`48ac4ec`）維持原交接，嚴禁同時編輯同一工作樹或併發執行 Fugle／Massive 抓價。

---

## Previous handoff · 2026-12-07T08:59+08:00

- **Updated at** `2026-12-07T08:59+08:00`
- **Last Agent** `Antigravity`
- **Branch / Commit** `main`（查核基準 `ab20b58`，提交診斷紀錄 `626f99c`）。
- **Completed scope** 完成 Railway 正式機未更新 `12/04` 行情之唯讀根因診斷：確認線上存活與磁碟空間健康，定位美股 `PBT`（`Permian Basin Royalty Trust`）改制重組為新法人 `PBT Land and Minerals, Inc.` 並重設 `list_date: "2026-12-02"`，觸發 `held_history_regression`。
- **Untracked `data/local/` state** 純唯讀查核，未異動快取或資料庫。
- **Verification** 正式站 `/healthz/` `200`、`railway logs --since 96h`、新舊 SQLite 與 Massive 快取比對及 `git diff --check` 通過。
- **Next / Constraints** 待使用者授權實作 `history-guard-v3` 並連同 `027` 部署上線。

---

## Previous handoff · 2026-12-07T00:33+08:00

- **Updated at** `2026-12-07T00:33+08:00`
- **Last Agent** `Antigravity`
- **Branch / Commit** `main`（實作前基準 `b952f0e`，正式站已部署功能基準仍為 `ca6bc47`；本輪於本機 `main` 完成 `027` 雲端純唯讀 MCP Server 與無狀態看盤深連結完整實作與測試提交 `ab20b58`，**依規範尚未推送 `origin`**）。
- **Completed scope** 依使用者授權完成 [027 規格](../specs/027-readonly-mcp-server/spec.md)（方案甲：100% 純唯讀、零鎖檔與零 Migration 異動）全部 TDD 實作與文件交付：
  1. **零依賴純唯讀 MCP 核心**（[mcp_server.py](../src/daily_stock_report/mcp_server.py)）：實作 JSON-RPC 2.0 協議分派與 8 個純唯讀工具（`get_pipeline_status` 含脫敏 `regression_summary` 與基準轉折點、`describe_screener_schema`、`get_top_sectors`、`resolve_stocks`、`get_stock_detail`、`screen_stocks`、`compare_relative_strength` 含 `symbols` 快速路徑＋16 組 LRU 快取、`get_stock_candles` 單次 200 檔 × 120 根），嚴格維持 `file:...?mode=ro` 與三值 `None` 語意，並支援 `python -m daily_stock_report.mcp_server --demo` 離線合成資料模式（`pyproject.toml`/`uv.lock`/`Dockerfile` 0 修改）。
  2. **Django 無狀態 Streamable HTTP 端點**（[mcp_views.py](../src/daily_stock_report/webapp/mcp_views.py)、[urls.py](../src/daily_stock_report/webapp/urls.py)）：掛載 `re_path(r"^mcp/?$")`，未設 `STOCK_REPORT_MCP_TOKEN`（`>= 32` 字元）回 `404`、`hmac.compare_digest` 常數時間 Bearer 驗證（拒絕純 Cookie 防 CSRF）回 `401`、非 `POST` 回 `405`、Notification 回 `202`、滑動視窗限流（一般 60/分、未快取全市場 RS 30/分）回 `429`，並安全支援 `demo` 模式。
  3. **看盤前端無狀態 Deep Link 與返回條**（[chart-model.mjs](../src/daily_stock_report/webapp/static/webapp/chart-model.mjs)、[screener.mjs](../src/daily_stock_report/webapp/static/webapp/screener.mjs)、[screener.html](../src/daily_stock_report/webapp/templates/webapp/screener.html)、[app.css](../src/daily_stock_report/webapp/static/webapp/app.css)）：支援 `symbols`、`label`、`mode`、`min_pr`、`sort`、`filters`、`rs_*` 單次套用且不覆蓋原 `localStorage` 草稿，新增預設 `hidden` 之 `#external-filter-banner` 一鍵返回條，並同步升版全部 `.mjs` 內部匯入為 `?v=20261207`（新增版本一致性斷言）。
  4. **Hermes 串接指南與技能檔**：新增 [hermes-mcp-setup.md](integrations/hermes-mcp-setup.md) 與 [SKILL.md](integrations/hermes-skill-daily-stock/SKILL.md)，更新 [requirements-summary.md](requirements-summary.md) 與 [tasks.md](../specs/027-readonly-mcp-server/tasks.md)。
- **Untracked `data/local/` state** 僅以 `?mode=ro` 唯讀冒煙查核本機既有快照 `daily-tw-2026-12-03-us-2026-12-02-05ea4a610858be4f334c`（TW `2026-12-03`），**未異動任何快取、SQLite、報表或會員 DB**；保留根目錄未追蹤檔 `mcp_feature_task.md` 原狀；零外部行情 API 請求。
- **Verification** 最後編輯後執行：
  - `PYTHONDONTWRITEBYTECODE=1 STOCK_REPORT_STATE_DIR=/tmp/stock-mcp-pytest-state .venv/bin/python -m pytest -p no:cacheprovider` → **`1143 passed in 14.49s`**（既有 1,133 項＋新增 [test_mcp_server.py](../tests/test_mcp_server.py) 10 項全綠）。
  - `sh scripts/check_frontend.sh` → **`32 passed, 0 failed`**（含新增深連結與 `.mjs` 版號一致性測試）。
  - `.venv/bin/stock-report-web check --settings=daily_stock_report.webapp.settings.test` → `0 issues`；`makemigrations --check --dry-run` → `No changes detected`；本機真實快照唯讀呼叫 4 工具 `< 1s` 通過；`git diff --check` → 0 錯誤。
  - 沙盒內限制開啟 loopback TCP socket，故真實跨程序 `check_web_http.sh`、真實瀏覽器點擊與 Railway 線上部署待使用者醒來確認後執行。
- **Next / Constraints** 使用者醒來後可先由 Codex 做唯讀 Code Review，確認滿意後再執行 `check_web_http.sh`、推送 `origin` 部署 Railway 並設定 `STOCK_REPORT_MCP_TOKEN`。既有維運待辦與待審重構（`48ac4ec`）維持原交接，嚴禁同時編輯同一工作樹或併發執行 Fugle／Massive 抓價。

---

## Previous handoff · 2026-12-06T13:50+08:00

- **Updated at** `2026-12-06T13:50+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，面試作品探索見 `1f0c563`，半導體 IT 問答見 `3d1c833`，IC 設計 Agent 評估見 `6281bb8`。另提交本次 Hermes／Telegram 選股方向問答。
- **Hermes／Telegram screener** 五小時若要從現有專案做通用 Agent 導入作品，優先考慮用 Telegram 私訊啟動 Hermes，經一個唯讀 MCP 工具在合成 SQLite 快照篩選。首版只示範 `close_above_sma50` 與 `return_1` 排序，附回資料日期、快照版本和採用條件，驗收清楚、模糊、零筆／缺資料與未授權情境。職缺明寫 RTL／EDA Flow 時則以前輪 EDA 案例優先。已核對 `web_bundle.py`、`docs/natural-language-examples.md` 及官方 Telegram 和 MCP 文件。文件最後編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md` 並檢閱差異。未設定 Bot、呼叫模型、執行應用程式測試或異動 `data/local/`。本輪是建議，尚未確認新規格。
- **IC design Agent adoption** 五小時建議獨立做 RTL 回歸失敗分流，使用公開自製 FIFO、正常及故意引入缺陷的兩個版本，經模擬器產生紀錄。Python 對比 baseline 和 candidate，Agent 透過白名單唯讀工具查新失敗與原始 log，並指出可核對的重現與排查步驟。若目標職缺明確偏 APR／EDA Flow，改以同設定的 OpenROAD 指標差異為首選。本機 `PATH` 未找到 `iverilog`、`vvp` 或 `verilator`，真實模擬待驗證。當前只完成建議，沒有 RTL、Agent 或需求實作。詳見 [conversation-log.md](conversation-log.md)。
- **Completed scope** 評估五小時內以 OpenClaw／Nous Hermes Agent 延伸面試作品。首選「資料發布異常調查助理」，以合成 SQLite 重播既有發布防線，呈現正常更新、阻擋遺失歷史日 K 棒的候選版、保留舊版及修正後發布。建議共用單一唯讀 stdio MCP 工具，Hermes 優先做完整實測，OpenClaw 視環境進度做同題驗證。三類職缺的展示切入點、備選方向、時間配置與驗收見 [conversation-log.md](conversation-log.md)。作品範圍仍為提案。
- **Untracked `data/local/` state** 本機快取、SQLite、報表與會員資料皆未讀取或異動。只在系統暫存目錄產生合成 SQLite 並於檢查後自動清理。無外部行情請求，保留既有快取及報表。
- **Verification** 在暫存目錄執行 `env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src .venv/bin/python -`，呼叫 `_write_synthetic_smoke_bundle`、`load_screener_version` 與 `load_screener_shell_summary`，兩市場均回 `synthetic-demo-v1`、`is_demo=True`、各 4 檔。最後文件編輯後執行 `env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_market_history_readiness.py tests/test_daily_update.py tests/test_ci_smoke_setup.py`（32 項通過）和 `git diff --check -- docs/development-handoff.md docs/conversation-log.md` 並檢閱差異。Agent 工具端到端、正式站、瀏覽器、部署及全套回歸未驗證。
- **Next / Constraints** 若進入製作，先將面試 Demo 的驗收寫進作品集需求，再以暫存環境重播發布情境與實作唯讀介面。公開輸出沿用獨立倉庫與合成資料邊界。既有維運事項與待審重構維持原交接，禁止同時編輯同一工作樹或併發執行 Fugle／Massive 抓價。
- **Follow-up** 說明前輪測試的目的，並更正 Demo 的資料用詞。外部行情來源提供每日價格及彙總成交量，發布防線比較新舊快照的日 K 日期。專案是行情分析及發布系統，沒有交易功能。本次檢閱程式與既有測試和修正文件，未重跑應用程式測試或異動 `data/local/`。最後編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md` 並檢閱差異。
- **Semiconductor IT** 五小時仍以同一個合成 Demo 為首選。製造 IT／MES／CIM 強調批次完整性、追溯、攔截與影響範圍，基礎設施／維運強調服務存活與資料新鮮度的差異、復原及交班。只有一個 Agent 走通時，以可重播的發布與診斷為先。模擬晶圓批次僅作為設計類比，見對話紀錄。
- **Current verification and constraints** 檢閱職缺、Icarus Verilog 與 OpenROAD 文件，並執行 `command -v verilator`、`command -v iverilog`、`command -v vvp` 檢查 PATH。最後文件編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md` 並檢閱差異。未安裝工具、執行模擬／應用程式測試或異動 `data/local/`。若進入製作，先確認目標職務是數位驗證還是 APR、工具環境與可公開輸入範圍。既有同工作樹和抓價並行限制繼續適用。

---

## Previous handoff · 2026-12-01T12:52+08:00

- **Updated at** `2026-12-01T12:52+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`（查核基準 `016a417`，正式站上次已確認部署 `ca6bc47`）。本輪另提交交接及對話紀錄。
- **Completed scope** 回答「族群統計有低軌衛星嗎」。台、美股大中小類皆無獨立「低軌衛星」分類。台股「小類・細粒度」可找「航太軍工與無人機衛星」及「光通訊與網通設備」，昇達科（3491）、啟碁（6285）和明泰（3380）皆同時出現在這兩類。查核 [sector_taxonomy.py](../src/daily_stock_report/market_data/sector_taxonomy.py)、[screener_views.py](../src/daily_stock_report/webapp/screener_views.py) 及本機已發布快照。詳見 [conversation-log.md](conversation-log.md)。
- **Untracked `data/local/` state** 唯讀查核快照 `daily-tw-2026-11-30-us-2026-11-27-24766c3ef3f3ca9b9297`（台股 11/30、美股 11/27）。未異動本機資料與快取，未重建或呼叫外部行情 API。保留現役快取及最近 7 份報表。
- **Verification** 使用 `sqlite3 -readonly -header -column data/local/outputs/daily-web-bundle.sqlite3` 查詢 `sectors` 及 `stocks` 的類名與個股成分。使用 `env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src .venv/bin/python -` 呼叫 `load_screener_overview`，核對台股 113 列及美股 230 列的三層分類。最後文件編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md` 並檢閱差異。未執行應用程式測試套件，也未重測正式站或瀏覽器。
- **Next / Constraints** 本輪無已確認新增分類需求。前次交接的排程重試、PR 缺口、台股股本事件對帳與公開作品集待辦仍在。禁止同時編輯同一工作樹，禁止併發執行 Fugle／Massive 抓價。待審重構 `chore/maintainability-refactor`（`48ac4ec`）須事前核准。

---

## Previous handoff · 2026-11-30T20:28+08:00

- **Updated at** `2026-11-30T20:28+08:00`
- **Last Agent** `Antigravity`
- **Branch / Commit** `main` 功能提交並已部署 `ca6bc47`（`fix: ignore zero-volume source bar removal and reclaim held run bundles`，`origin/main` = `ca6bc47`）＋本交接與對話紀錄提交（文件提交依規範不重推遠端避免無謂重部署）。
- **Completed scope** 依使用者指示完成每日資料更新卡關修復、規格／測試補齊、本機離線發布與正式站自動重編驗證：
  1. **排除零成交量預掛棒移除之假性歷史回退**（[daily_update.py](../src/daily_stock_report/daily_update.py) `HISTORY_GUARD_VERSION = 'history-guard-v2'`）：`_history_regression_report` 對基準指數（`IX0001`、`QQQ`）、真實成交棒（`volume > 0`）與純收盤棒（`source_volume=False`）維持零容忍，僅排除非基準標的 `source_volume=True` 且 `volume == 0` 之預掛棒（如新掛牌 ETF `IVEA` 於 `2026-11-24` 之 `v=0` 棒）被上游重抓時移除的情況。
  2. **建置前後暫存 SQLite 回收與未變 `held_*` 短路**（[daily_update.py](../src/daily_stock_report/daily_update.py)）：建置前先清光舊 `runs/*/daily-web-bundle.sqlite3` 與殘留 `.tmp`、建置失敗自動清殘留半成品、即便 `held_*` 未發布亦僅保留最新 1 份候選 SQLite（同時保護舊 `.xlsx` 目錄與 `daily-sources/` 直至 `published_local`），並以 `last-held-fingerprint.json` 避免相同來源每排程時段重複建置 `~371 MB` SQLite。
  3. **雲端啟動自動補編已就緒新來源**（[cloud_entrypoint.py](../scripts/cloud_entrypoint.py)）：`_published_bundle_needs_rebuild` 新增檢查 `current-sources.json` 之台美 `as_of` 是否超前已發布 `daily-web-bundle.sqlite3`（且未命中同版 `last-held-fingerprint`），上線即自動執行背景 `startup_rebuild`（`--no-refresh --no-send`）。
  4. **規格與 TDD 測試同步**：更新 [026 規格](../specs/026-daily-screener-website/spec.md)、[requirements-summary.md](requirements-summary.md)、[cloud-deployment.md](integrations/cloud-deployment.md) 及 [test_market_history_readiness.py](../tests/test_market_history_readiness.py)、[test_daily_update.py](../tests/test_daily_update.py)、[test_cloud_scheduler.py](../tests/test_cloud_scheduler.py)。
- **Untracked `data/local/` state** **雲端與本機現已完全同步並發布最新快照 `daily-tw-2026-11-30-us-2026-11-27-24766c3ef3f3ca9b9297`（`TW 2026-11-30 / US 2026-11-27`）**，零外部行情 API 請求；兩端皆已清除過期 `runs/*/daily-web-bundle.sqlite3` 與過期 `daily-sources/`（`TW-2026-11-26`、`US-2026-11-24`、`US-ETF-2026-11-24`），保留現役快取與最近 7 份 `.xlsx`（**請勿誤刪或重抓 API**）。
- **Verification**
  - 程式碼最後修改後：`PYTHONDONTWRITEBYTECODE=1 STOCK_REPORT_STATE_DIR=<tmp> .venv/bin/python -m pytest -p no:cacheprovider` **1,133 passed in 9.28s**；`sh scripts/check_frontend.sh` **31 Node JS tests passed**；Django `check` 與 `makemigrations --check --dry-run` 通過；`STOCK_REPORT_STATE_DIR=<tmp> UV_CACHE_DIR=<tmp> sh scripts/check_web_http.sh` 真實 loopback HTTP 冒煙 `"status": "passed"`。
  - 正式站與同步實測：Railway 部署 `9ffd2511`（`ca6bc47`）達 `SUCCESS`，`startup_rebuild` 於 `2026-11-30T12:24:29Z` 完成 `"status": "complete", "website_status": "published_local", "market_dates": {"TW": "2026-11-30", "US": "2026-11-27"}`；正式站 `curl /healthz/` 回 `200`；本機執行 `railway_sync` 回傳 `"status": "already_synced"`（兩端 `snapshot_id` 完全一致，`temporary_key_revoked: true`，`railway ssh keys list` 確認無殘留金鑰）；本機 `daily-web-bundle.sqlite3` `PRAGMA integrity_check = ok`。最後文件編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md` 通過。
- **Next / Constraints** 下次雲端排程為 `2026-12-01T09:30:00+08:00`。既有維運優化待辦（平日 `15:30` 台股三表未齊時優雅延後而非記 `acquisition_failed`、Mac `10:00` 同步碰鎖有界重試、PR 缺口與台股股本事件增量對帳）及公開作品集上傳保留。嚴禁同時編輯同一工作樹或併發執行 Fugle／Massive 抓價程序；待審重構 `chore/maintainability-refactor`（`48ac4ec`）維持事前核准邊界。

---

## Previous handoff · 2026-11-30T19:57+08:00

- **Updated at** `2026-11-30T19:57+08:00`
- **Last Agent** `Antigravity`
- **Branch / Commit** `main`（查核基準 `2147816`，提交 `7ee5ba8`）。
- **Completed scope** 完成雲端與本機每日資料更新唯讀健檢（`11/25–11/30`），定位 `IVEA` `2026-11-24` `v=0` 預掛棒移除觸發 `held_history_regression`、進而因未清理舊 `runs/` SQLite 使 Railway Volume 達 `4,877.49 / 5,000 MB` 轉為 `build_failed` 之兩階段連鎖根因。
- **Untracked `data/local/` state** 唯讀診斷未異動任何快取或資料庫。
- **Verification** 正式站 `/healthz/` `200`、Railway CLI 日誌與 Volume 查詢、本機雙 SQLite `PRAGMA integrity_check` 與 `git diff --check` 通過。
- **Next / Constraints** 待使用者授權執行修復與離線重編發布。

---

## Previous handoff · 2026-11-26T04:48+08:00

- **Updated at** `2026-11-26T04:48+08:00`
- **Last Agent** `Antigravity`
- **Branch / Commit** `main`（起始基準 `38a5f48`，本機 `origin/main` 仍為 `080a622`，依規範未推送遠端；另提交 `2147816`）。
- **Completed scope** 完成專案搭配 **Hermes Agent**（`NousResearch/hermes-agent`）之唯讀架構評估與五大建議方向整理（唯讀本地 MCP＋Telegram 自然語言選股沙盒、零 Token `No-Agent` 巡檢＋異常喚醒診斷、跨日細粒度族群輪動與自選異動簡報 Skill、YouTube 逐字稿實盤數據事實查核、跨對話交易復盤記憶庫），詳見 [conversation-log.md](conversation-log.md)。本輪屬建議討論，無新拍板產品規格或程式碼修改。
- **Untracked `data/local/` state** 完全保留上輪已同步快照 `daily-tw-2026-11-25-us-2026-11-24-896bad8574798d93cdd7`、會員 DB、報表與快取；零外部行情 API 請求、零資料重建或部署。
- **Verification** 本輪僅更新文件，最後編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md` 通過並檢閱差異；未重跑應用程式測試、localhost HTTP、瀏覽器或線上部署驗證。
- **Next / Constraints** 若使用者選定任一 Hermes 整合方向（如 MVP 唯讀本地 MCP Server），先依規範同步更新需求／規格與測試再實作；既有維運待辦及公開作品集上傳仍保留。嚴禁同時編輯同一工作樹或併發執行 Fugle／Massive 抓價程序；待審重構維持事前核准邊界。

---

## Previous handoff · 2026-11-25T19:47+08:00

- **Updated at** 2026-11-25T19:47+08:00
- **Last Agent** Codex
- **Branch / Commit** main 查核基準 c523948，本機 origin/main 為 080a622。本次另提交交接與對話紀錄。
- **Completed scope** 查正式站與本機的行情、會員 SQLite 和看盤請求。使用者回報 K 線已重新顯示。正式站 118 筆台美 K 線請求均回 200。美股清單約 4.32 MB，前端等整份清單下載並解析後才請求 K 線。另有一筆清單在送出回應前中斷（499），兩筆美股圖表回應約 5.5 秒。缺少原始瀏覽器的請求時間軸，單次空白原因待證實。
- **Production** 行情與會員 SQLite 完整性均通過。行情日 TW 11/25、US 11/24，抽測 2330／2033 各 343 根、AAPL／AMPL 各 314 根，四檔均無缺日。正式站靜態檔回 200、雜湊與本機版本相符。唯讀檢查的臨時 SSH 金鑰已撤銷，`railway ssh keys list` 確認無登記金鑰。
- **Untracked data/local/ state** 本機 18:17 已同步同一快照 `daily-tw-2026-11-25-us-2026-11-24-896bad8574798d93cdd7`。本輪保留行情、會員 DB、報表和快取，無外部行情請求、資料重建或部署。
- **Verification** 正式站 `curl -fsS --max-time 12 -w '\nHTTP %{http_code}, %{time_total}s\n' https://web-production-19dd57b3.up.railway.app/healthz/` 回 200。`env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src .venv/bin/python /private/tmp/stock_chart_health_20261125.py` 使用唯讀 `PRAGMA integrity_check` 和正式圖表來源函式通過。使用 `railway logs --project 2eec6278-cad7-4bae-8278-70039455f96b --environment production --service web --http --since 1h --lines 500 --json` 過濾狀態及耗時。本機以唯讀完整性查核及 Django 暫存會員請求驗證，另執行 `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -p no:cacheprovider tests/test_charts.py tests/test_web_bundle.py`（15 項通過）。Edge 正式站分頁到達登入頁，登入後 Canvas 由使用者確認恢復顯示。最後編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md` 並檢閱兩檔差異。
- **Next / Constraints** 若同樣空白再現，依發生時間比對瀏覽器清單及圖表請求、下載與解析耗時、繪圖錯誤。上輪排程、同步與備援待辦見歷史交接。避免同時編輯同一工作樹或執行競爭的 Fugle／Massive 工作，待審重構維持事前核准邊界。

---

## Previous handoff · 2026-11-25T10:45+08:00

- **Updated at** `2026-11-25T10:45+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main` 稽核基準 `3ea367e`。查核時本機 `origin/main` 及正式 Railway 均為 `080a622`，兩版差異僅文件。本交接與對話紀錄提交在 `main`。
- **Completed scope** 檢視 11/22–11/25 的正式 Railway 運作、本機盤後資料與 Mac 同步、PR、CI、網站與備援，整理為三個優先級各五項，詳見 [對話紀錄](conversation-log.md)。本次範圍為診斷與排序，沒有新增已確認需求。
- **Production** 正式網站 `/healthz/` 200，匿名 `/screener/` 302 至登入。11/22 起有 9 次已結束排程（7 次完成、2 次取資料失敗）；11/23 與 11/24 兩次 15:30 失敗皆保留舊快照，由 17:30 時段恢復。最後查核時雲端最近確認發布的行情交易日是 TW 11/24、US 11/23。Volume 用量約 3,020／5,000 MB。
- **Untracked `data/local/` state** 本機已發布行情日 TW 11/24、US 11/23，11/24 18:17 完成，約 359 MiB、14,964 檔。兩市最近六份正式 PR 都停用，最新樣本 TW 2,049／2,723、US 9,254／12,241。Mac 11/24 與 11/25 的 10:00 同步都遇遠端更新鎖。保留現有快取、SQLite、報表與會員資料，本輪無行情 API 請求或資料重建。
- **Verification** 以 `railway status --project 2eec6278-cad7-4bae-8278-70039455f96b --environment production --json`、Railway `logs --since 84h --lines 350 --json` 與 `--since 3h --lines 140 --json` 核對活躍正式部署及排程，使用 `curl` 實測兩個匿名端點。`PYTHONDONTWRITEBYTECODE=1 STOCK_REPORT_STATE_DIR=<暫存目錄> .venv/bin/python -m pytest -p no:cacheprovider` 通過 1,130 項，`sh scripts/check_frontend.sh` 通過 31 項。`stock-report-web check` 與 `makemigrations --check --dry-run`（皆使用 Django test settings）通過。鎖版整套腳本受 uv 家目錄快取寫入限制，改用既有虛擬環境直接測試。最後文件編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md` 並檢閱差異。正式登入後操作、Volume 備份與還原演練待核對。
- **Next / Constraints** 優先定位 15:30 取資料失敗的市場、來源與錯誤分類，建立以交易日為準的發布告警，追 PR 缺口與台股股本事件，再補 Mac 有上限的同步重試和快照驗證。公開作品集仍是空倉庫，候選提交 `dc5e921` 位於 `/private/tmp/daily-stock-portfolio.lYQBv9`。保留原 `origin`；避免同時編輯同一工作樹或執行競爭的 Fugle／Massive 抓價程序。待審重構保留事前核准邊界。

---

## Previous handoff · 2026-11-22T15:42+08:00

- **Updated at** `2026-11-22T15:42+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** 原專案 `main` 起始於 `080a622`。本輪交接前另有面試問答提交 `fe8c8a9`。作品集獨立根提交 `dc5e921`，基於 `080a622` 的程式碼。
- **Completed scope** 確認面試版需求，更新 [requirements-summary.md](requirements-summary.md) 與 [conversation-log.md](conversation-log.md)。已建立公開 `daily-stock-screener`，已在獨立工作樹完成繁中 README、英文摘要、架構圖、合成 Demo、精選程式碼及 CI。正在等待 GitHub 身分驗證以完成上傳。
- **Untracked `data/local/` state** 原專案未異動快取、SQLite／XLSX、會員 DB 或匯出件。無 Fugle／Massive 或其他行情 API 請求。公開候選工作樹位於 `/private/tmp/daily-stock-portfolio.lYQBv9`，HTTP Demo 使用各自暫存目錄。
- **Verification** 作品集的 `git diff-tree --check --root HEAD` 通過。離線鎖版 `sh scripts/check.sh` 通過（1,116 Python、31 Node、Django 系統檢查、遷移一致、套件建置）。`sh scripts/check_web_http.sh` 的 synthetic demo 與 `uv run --locked python scripts/smoke_web.py --port 8768 --mode bundle` 的 synthetic bundle 均通過真實 loopback HTTP。公開 160 檔與 README 相對連結已稽核。GitHub 端尚無作品集提交及 CI 結果。
- **Next / Constraints** 待使用者完成 GitHub 驗證，將獨立 `main` 推至新公開倉庫並撤銷暫時授權；比對遠端提交、README 與公開狀態。保留原專案 `origin`。禁止同時編輯同一工作樹或並行執行競爭的 Fugle／Massive 抓價程序，待審重構仍受事前同意規範。

---

## Previous handoff · 2026-11-22T15:37+08:00

- **Updated at** `2026-11-22T15:37+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main`，面試評估基準 `080a622`，本次交接與對話紀錄另行提交。本機的 `origin/main` 追蹤參照在開工時同為 `080a622`。
- **Completed scope** 依使用者要求，以嚴格工程面試官角度核對並整理題目、可據實回答的示範、追問與證據。範圍涵蓋本人貢獻、PR／RS 與資料缺漏、停機補價、SQLite 發布、前端快取事故、權限與 CSV、測試證據及擴容取捨。基於現有程式與歷史紀錄，未新增產品規格或修改應用程式。
- **Untracked `data/local/` state** 資料目錄仍由 Git 忽略。本輪未重建 bundle、SQLite 或 XLSX，未變更快取或呼叫行情 API。保留既有本機資料。
- **Verification** 文件最後編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md`，無空白錯誤，並檢閱兩檔差異。本輪未執行應用程式測試、localhost HTTP、瀏覽器、Node、負載測試或線上部署驗證。
- **Next / Constraints** 本輪面試問答已完成。若延伸成模擬面試，可由本人先口述貢獻與資料品質案例，再按實際回答追問。不可同時編輯同一工作樹或執行競爭的 Fugle／Massive 下載。待審重構分支仍適用事前同意規則。

---

### Previous Snapshot (2026-11-21T13:11+08:00｜Antigravity)

- **Updated at** `2026-11-21T13:11+08:00`
- **Last Agent** `Antigravity`
- **Branch / Commit** `main` at `dbe98b4`（`feat: add watchlist CSV export with snapshot metrics and formula guard`）＋本交接與對話紀錄提交（`origin/main` 仍為 `b9d103f`，依規範未擅自推送）。
- **Completed scope** 建立自選清單 CSV 匯出功能（後端 API 端點＋前端 `/watchlists/` 與 `/screener/` 一鍵匯出按鈕＋規格與自動測試）：
  - **後端 CSV 匯出與權限／公式注入防護**（[watchlists.py](../src/daily_stock_report/webapp/watchlists.py)、[api_watchlist_views.py](../src/daily_stock_report/webapp/api_watchlist_views.py)、[urls.py](../src/daily_stock_report/webapp/urls.py)）：新增 `GET /api/v1/watchlists/<uuid:watchlist_id>/csv/`（匯出指定自選清單）與 `GET /api/v1/watchlists/csv/?market=TW|US`（匯出本人該市場或全部自選清單）。強制登入（未登入 `401`）與 `owner` 嚴格隔離（跨帳號 `403`、不存在 `404`、非 GET `405`）；輸出帶 UTF-8 BOM（`\ufeff`，Excel 直接開啟中文不亂碼），包含 24 欄（`市場, 自選清單, 股票代碼, 名稱, 交易所, 類型, 細粒度族群, 行情日期, 收盤價, 當日漲跌幅(%), 有效PR, 正式PR, 樣本PR, 純個股PR, 均線多頭排列, 近3月RS創年高, SMA50, SMA150, SMA200, 20日量比, ATR14(%), 備註, 加入時間, 更新時間`）；對文字欄位（含含前導空白之 `=`, `+`, `-`, `@`, `\t`, `\r`）執行試算表公式注入防護（前置 `'`），未知／未上市或快照尚未就緒時優雅退化保留代碼與備註且不偽造數值。
  - **前端看盤頁與自選清單維護頁匯出按鈕**（[chart-model.mjs](../src/daily_stock_report/webapp/static/webapp/chart-model.mjs)、[watchlists.html](../src/daily_stock_report/webapp/templates/webapp/watchlists.html)、[watchlists.mjs](../src/daily_stock_report/webapp/static/webapp/watchlists.mjs)、[screener.html](../src/daily_stock_report/webapp/templates/webapp/screener.html)、[screener.mjs](../src/daily_stock_report/webapp/static/webapp/screener.mjs)）：於 `/watchlists/`（`#wl-page-export-btn`）與 `/screener/` 自選維護面板（`#screener-wl-export`）新增「匯出 CSV」按鈕，共用 `downloadWatchlistCsv`、`watchlistCsvEndpoint` 與 RFC 5987 `parseCsvDownloadFilename`，同步將 `.mjs` 相對匯入版號更新為 `?v=20261121`。
  - **規格與測試同步**（[requirements-summary.md](requirements-summary.md)、[026 規格](../specs/026-daily-screener-website/spec.md)、[test_watchlists.py](../tests/test_watchlists.py)、[chart_model.test.mjs](../tests/chart_model.test.mjs)）。
- **Untracked `data/local/` state** 未異動任何 `data/local/` 快取、SQLite bundle、XLSX 或匯出 ZIP；零外部行情 API 請求。
- **Verification (After Last Code Edit `dbe98b4`)**
  - `sh scripts/check.sh`：**1,130 Python tests passed in 8.30s**＋Django `check`（0 issues）＋`makemigrations --check --dry-run`（`No changes detected`）＋`check_frontend.sh`（**31 Node JS tests passed**）＋`uv build`，exit 0。
  - `git diff --check`：0 錯誤。未啟動長駐伺服器或推送遠端。
- **Next / Constraints** 若需將自選清單 CSV 匯出部署至 Railway，可推送 `main` 至 `origin/main` 觸發 CI/CD。嚴守不可併發 Fugle/Massive 抓價 worker；待審重構 `chore/maintainability-refactor`（`48ac4ec`）未獲明確批准前不可動。

### Previous Snapshot (2026-11-20T23:00+08:00｜Codex)

- **Updated at** `2026-11-20T23:00+08:00`
- **Last Agent** `Codex`
- **Branch / Commit** `main` at `e31787a`（程式碼沿用 `91134e5`）。
- **Completed scope** 依使用者要求匯出原始平面族群、證券與族群多對多關聯，以及實際使用的台美原始分類來源至 `data/local/exports/outputs/raw-sectors-20261120/raw-sectors-TW-20261120-US-20261119.zip`（TW 2,723 檔/81 族群/4,560 關聯；US 12,228 檔/186 族群/12,485 關聯）。一次性資料交付，未改產品規格與程式碼。

### Previous Snapshot (2026-11-20T22:39+08:00｜Antigravity)

- **Updated at**: `2026-11-20T22:39+08:00`
- **Last Agent**: `Antigravity`（緊急排查並修復網站部署後卡住與族群未更新之雙重根因）
- **Branch / Latest Commit**: `main` at `91134e5`（`fix: bust cached ES sub-modules and auto-rebuild stale cloud bundle on startup`）＋本文件提交，待推送 `origin/main` 觸發 Railway Wait-for-CI 部署與自動離線重編。待審重構 `chore/maintainability-refactor`（`48ac4ec`）完全未動。
- **Completed Scope (`91134e5`)**:
  - **ES Sub-module 快取破裂根治**（`screener.mjs`, `chart-renderer.mjs`, `chart.mjs`, `watchlists.mjs`, `deploy/Caddyfile`, `deploy/Caddyfile.vps`, `tests/chart_model.test.mjs`, `tests/test_cloud_deployment.py`）：`7dd7e63` 上線前瀏覽器對 `/static/webapp/chart-model.mjs` 有舊 heuristic cache，導致新版 `screener.mjs?v=<hash>` 靜態 `import { ..., filterSectorOptions, formatPctChange } from './chart-model.mjs'` 命中本機舊快取而拋出連結期 `SyntaxError`（頁面上停在「載入中／讀取中…」）。已將全部 `.mjs` 同層相對 `import` 加上明確 `?v=20261120` 破除舊快取（符合 `script-src 'self'` 嚴格 CSP，不用 inline `importmap`），同步把 Caddy `/static/*` 改為 `"no-cache, must-revalidate"`，並於 Node 測試強制檢查所有相對 `.mjs` 匯入皆須帶 `?v=`。
  - **雲端版更自動離線重編族群與指標**（`web_bundle.py`, `scripts/cloud_entrypoint.py`, `tests/test_web_bundle.py`, `tests/test_cloud_scheduler.py`）：`web_bundle.py` 新增寫入 `taxonomy_version_TW`／`taxonomy_version_US` 至 SQLite `meta`；`cloud_entrypoint.py` 新增 `_published_bundle_needs_rebuild` 檢查既有 `daily-web-bundle.sqlite3` 之 `bundle_version`、`indicator_version`、`hierarchy_version`、`taxonomy_version_TW/US`，部署版更落後時於背景執行緒自動觸發 `startup_rebuild`（全程 `--no-refresh --no-send`，零外部 API 呼叫、持 `.daily.lock` 原子替換）。
- **Live Cloud & Local Data State（零外部行情抓價，實盤快取完整保留）**:
  - 本機 `data/local/outputs/daily-web-bundle.sqlite3` 仍為 `2026-11-20T10:00Z` 產出之 `daily-technical-v2`／`sector-navigation-v1`（未刪未重抓）；推送 `origin/main` 後雲端會於啟動時自動離線重編新版細分族群／`return_1`／`atr14_pct`／每日市值 bundle。
- **Verification (After Last Code Edit `91134e5`)**:
  - `sh scripts/check.sh`：**1,129 Python tests passed in 8.15s**＋Django `check`（0 issues）＋`makemigrations --check --dry-run`（`No changes detected`）＋`check_frontend.sh`（**29 JS tests passed in 184.9ms**）＋`uv build`，exit 0。
  - 雙模式真實 loopback HTTP 冒煙：`synthetic_demo`（`8767`）與 `synthetic_bundle`（`8768`）均 `"status": "passed"`，且實測 `GET /static/webapp/chart-model.mjs?v=20261120`（`17,722 bytes`）與 `/static/webapp/chart-renderer.mjs?v=20261120`（`22,076 bytes`）皆回傳 200。
  - `git diff --check`：0 錯誤。
- **Next / Constraints**:
  1. 推送 `origin/main` 並透過 `railway_mcp` 確認新部署達 `SUCCESS` 且 `deploy` log 中 `startup_rebuild` 完成 `published_local`；若本機瀏覽離線看盤亦可另行以 `--no-refresh --no-send` 重編本機 bundle。
  2. 嚴守不可併發 Fugle/Massive 抓價 worker；待審重構 `chore/maintainability-refactor`（`48ac4ec`）未獲明確批准前不可動。

### Previous Snapshot (2026-11-20T22:26+08:00｜Antigravity)
- Pushed `c1c5a9f` (fine US/TW sectors + thematic ETFs), `0f36530` (`return_1`/`atr14_pct` + rolling market cap + TW `t187ap03` refresh + Minervini preset/12 sorts), `2a4afe8` (dark screener UI/UX overhaul), and `7dd7e63` (aligned specs/docs + reloaded Mac `sync.plist`); 1,128 Python + 28 JS tests + dual HTTP smoke passed.

### Older Snapshot (2026-11-20T21:30+08:00｜Antigravity)
- Completed all P0/P1/P2 senior audit fixes (`7422fcd`, `a6d5b58`, `3d10e93`): daily-sources/runs pruning, `/screener/version/` polling & overview cache + Caddy zstd/gzip + `/static/*` no-cache, `09:30+08` winter schedule, 3 frontend bugfixes, TAIEX `retrieved_at` manifest + safe `railway_sync`, delisted `fugle_404` skipping, container `SIGTERM` + `uv.lock` Dockerfile, and 1,123 Python + 26 JS tests + dual HTTP smoke passing.

### Older Snapshot (2026-11-19T23:37+08:00｜Antigravity)
- Committed `7c36c28` on `main` (pushed to `origin/main`): full-width dark workspace (`app.css`) and sector deep-link loading hang fix (`screener.mjs`, `resolveScreenerHydrationPlan` / `hydrateInitialScreenerView`); 1,107 Python tests + 24 JS tests + HTTP demo smoke passed.
