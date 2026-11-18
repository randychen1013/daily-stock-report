# Latest Relay Handoff（所有 Agent 開工必讀此置頂區）

- **Updated at**: `2026-11-18T16:26+08:00`
- **Last Agent**: `Antigravity`（推送部署 `b3d855f` 至 Railway，並完成 **T014** 離線重建恢復 364 檔 TW ETF 與 `0050` 337 根）
- **Branch / Latest Commit**: `main`；程式/測試 `9075056` 已含於線上推送 SHA **`b3d855f025476f689a45c58628e4732ff67488c0`**（GitHub CI `44252194670` success、Railway **`7f43d7ef-1b97-485b-9754-74d88475c84f` `SUCCESS`**）；本輪 T014 驗收文件提交留在本機 `main`（見 `git log -1`），未推送以免 `17:30` 前重啟容器。待審重構 `027`（`48ac4ec`）未動。
- **T014 Recovery & Cloud State**:
  - 15:30 排程因 `/data/local/tw-extras-20261113-v1` 仍為 Mac `UID 501`（先前的 `sync_cloud_daily_config` 在 `--prepare-cloud-inputs` 之前執行，故被 `load_private` 拒讀）而保留 `TW-EXTRAS-2026-11-16` 並於 preflight 攔下（未誤寫、未抓行情）。
  - 在 `.daily.lock` 下備份至 `/data/local/daily-update-state/t014-backup-20261118T080521Z/` 後，將 `daily-update.json` 與 `current-sources.json` 的 `tw_extras_dir` 設為 `/data/local/tw-extras-20261113-v1`，執行 `prepare_cloud_daily_inputs(refresh=False)`（**1,479 筆 ownership 對齊**）與 `inspect_daily_inputs(refresh=False)`（`ready=true`、`tw_extras_history_complete=true`）。
  - 單一離線 worker `pid: 62`（`run_daily_update(..., refresh=False, send=False)`，零市場網路請求）於 `08:12:59Z`（`16:12:59+08`）完成：`status=complete / stage=finished / website.status=published_local`，新 snapshot **`daily-tw-2026-11-17-us-2026-11-16-88e0a8639ba38b2ebbc7`**。
  - SQLite `?mode=ro` 實測：`quick_check=ok`、`as_of_TW=2026-11-17`、`as_of_US=2026-11-16`、`tw_stocks=2724`、`us_stocks=12201`、`tw_etf_count=364`；`0050` 達 **337 根**（`2025-07-01`–`2026-11-17`，`listed_on=None`、`sample_pr=83`）；原缺 4 檔恢復（`00625K` 68、`00707R` 125、`00870B` 305、`00986B` 222）。**切勿刪除本機或雲端快取**（本機 `data/local/` 本輪未改）。
- **Security & Verification**: 兩次短暫 Railway SSH 操作公鑰皆於 `finally` 撤銷（`temporary_key_revoked=true`），`/private/tmp/daily_stock_t014_{probe,recovery}.py` 已刪除。線上 `/healthz/` 200 `{status:ok}`（部署後與 bundle 換版後皆驗）、`/login/` 200 含 `b3d855f` SHA。最後程式後 `sh scripts/check.sh` 2,487 Python＋37 JS＋Django checks＋build、43 HTTP smoke 維持通過；本輪僅改文件並跑 `git diff --check`。**尚未驗證**：`17:30+08` 實盤自動排程執行（`US-2026-11-17` 與台股最新日更新）及會員登入瀏覽器畫面。
- **Next / Constraints**:
  1. 觀察 `17:30+08`（及次日 `08:30+08`）`@schema:cloud-scheduler-v1` 日誌與 `daily-update-status.json`，確認方案 A 實盤運作。
  2. 若未來要從零匯入帶 `UID 501` 的全新磁碟且依賴 `sync_cloud_daily_config` 自動從 `TW-EXTRAS-*` 切換到 `tw-extras-*`，可在下個程式增量評估讓 `_resolve_complete_tw_extras` 具備匯入前安全檢查而不放寬 `load_private`（目前線上 `tw-extras-20261113-v1` 已屬 UID 0，可正常運作）。
  3. 維持不可併發下載 worker 與重構 `027`（`48ac4ec`）事前同意規則。

---

### 2026-11-18 14:18 方案 A 與 T015 本機完成快照

- **Updated at**: `2026-11-18T14:18+08:00`
- **Last Agent**: `Antigravity`（接手 Codex 未額度作業；完成方案 A 美股 EOD 門檻／非阻斷延後與 TW ETF 防線 T015）
- **Branch / Latest Commit**: 本機 `main`（FF 合併 `fix/market-history-and-update-failures`）；程式／規格／測試 commit **`9075056`**，本輪接力文件 commit 見 `git log -1`。**尚未 `git push` 至 `origin/main`**，Railway 線上仍為 `aa04479`／部署 `629bdf3c`。待審重構 `027`（`48ac4ec`）完全未動。
- **Root Cause (08:30 Morning US Failure)**: Railway `network-flow`/`dns` 日誌證實 `00:29–00:32Z`（台北 `08:30`＝美東冬令 `19:30 EST`）DNS 全 `NOERROR`、前 11 筆 Massive（splits＋XNAS/XNYS/XASE）正常，第 12 筆抓 `2026-11-17` grouped 日K僅回 ~6KB 且無重試即失敗。主因是 Massive 免費方案此時尚未開放當日日K，且美股失敗連帶阻斷台股。
- **Completed Scope (`9075056`)**:
  - `src/daily_stock_report/market_data/daily_sync.py`: 新增 `US_EOD_RELEASE_TIME = 20:15`、`us_eod_release_time`、`latest_available_us_session`（`08:30+08` 不提前強抓）；於 `refresh_daily_sources` 遇 `ProviderHTTPError`/`ProviderRequestError`/空回應且既有 `us_dir` 有效時保留原 `us_dir`/`us_etf_dir`、`rate.json` 與部分快取，繼續更新台股。
  - `src/daily_stock_report/cloud_runtime.py`: 新增 `_us_dir_is_usable`（跳過 `manifest.json` 為 `incomplete` 的 `US-*`）與 `_resolve_complete_tw_extras`，於 `_discover_seed_sources` 及 `sync_cloud_daily_config` 自動將不完整 `tw_extras_dir` 切回已驗證之完整歷史目錄。
  - `src/daily_stock_report/market_data/{extras,acquisition_io}.py`、`daily_inputs.py`、`daily_update.py`、`scripts/cloud_entrypoint.py`: 整合 Codex 原先的 `tw_extras_history_complete`、移除 `first_bar` 推定上市日、`_history_regressed` 發布防線（預先快取各市場日曆），補齊 `provider_unavailable`/`provider_rejected`/`provider_invalid_payload`/`tw_history_incomplete` 與 `held_history_regression` 投影。
  - Specs/Tests: `specs/026-daily-screener-website/{spec,tasks}.md`（`T015` 完成、`T014` 保留雲端執行）、`docs/{requirements-summary,integrations/cloud-deployment}.md`；新增/更新 `tests/{test_daily_sync,test_market_history_readiness,test_daily_inputs,test_cloud_scheduler}.py`。
- **Untracked `data/local/` & Cloud State**: 本機 `data/local/`（TW16/US13）及會員 DB 皆未寫入或修改；未打行情 API、未連 SSH、未觸動 Railway 磁碟（線上仍 TW17/US16、364 檔 ETF 舊歷史漏載，舊 `tw-extras-20261113-v1` 仍在）。**切勿刪除本機或雲端快取**。
- **Verification (After Last Code/Spec Edit)**:
  - `sh scripts/check.sh`（BypassSandbox 因存取 `~/.local/bin/uv`）：**2,487 Python 測試＋Django system/migration checks＋37 JS 測試＋`uv build`（sdist/wheel）全過**（42.70s，exit 0）。
  - `STOCK_REPORT_STATE_DIR=/tmp/daily-stock-http-antigravity-20261118 STOCK_REPORT_SMOKE_PORT=8774 sh scripts/check_web_http.sh`（BypassSandbox 因本機 port 綁定）：**43 項 HTTP smoke 全過**並清除暫存目錄（exit 0）。
  - **未驗證**：`git push`、GitHub CI、Railway 部署更新、`T014` 雲端離線重建 364 ETF/0050（337 根）及線上 `15:30` / 次日 `08:30` 實盤排程。
- **Next / Constraints**:
  1. 推 `main` 至 `origin` → 等待 GitHub CI 與 Railway 部署新修補版（`sync_cloud_daily_config` 將自動修復雲端 pointer/config 的 `tw_extras_dir`）。
  2. 執行 **T014**：在 Railway 持有 daily lock 下檢查 `tw-extras-20261113-v1` 並以 `--no-refresh` 離線重建／發布 bundle，實測 364 檔 ETF 恢復、0050 達 337 根、TW11/17、US11/16（或最新）完整上線。
  3. 嚴守不可併發 Fugle/Massive 下載 worker、不可未經明確同意修改/合併待審重構 `027`（`48ac4ec`）。

---

### 2026-11-18 13:32 / 00:20 稽核與早盤診斷快照

- **Latest check 2026-11-18T13:32+08 / Codex / main 3c6b690**: 08:30排程實際啟動，08:32:29 acquisition_failed/unexpected_failure，保舊bundle；active仍TW17/US16，ETF缺口未修。下輪15:30。scheduler logs與cloud_repair.py status只讀exit0、temporary_key_revoked=true，無資料改動；根因待查。最後文件diff-check後提交，未跑app測試。

- **Updated at**: `2026-11-18T00:20+08:00`
- **Last Agent**: `Codex`（完成0050與全市場本機／Railway唯讀稽核；確認重大ETF漏載，尚未修復）
- **Branch / Latest Commit**: `main`；稽核／規格commit **7877ede**，本輪補充證據與relay文件commit見git log -1；正式程式仍 **aa04479**／Railway629bdf3c。沒有push、部署或待審027變更。
- **Critical Finding**: 本機0050 **336根**（TW11/16），雲端只有 **11/16、11/17兩根**。全部364TW ETF共 **107,434根**既有歷史未載入：360檔只剩1～2根，另00625K/00707R/00870B/00986B整檔不見。**先前ready／published_local驗的是可讀與發布狀態，不能當ETF歷史完整；歷史尚未恢復。**
- **Root / Existing Recovery Evidence**: config/current錯選daily-sources/TW-EXTRAS-2026-11-16（746prices檔、無0050），是discovery舊bug只抓373興櫃的產物。cloud seed僅按名稱挑最新、fast daily沿用、single extras resolver不合併舊歷史；first_bar又被推成listed_on使缺335日錯報0。已唯讀重現。雲端舊tw-extras-20261113-v1仍在，0050兩chunk243＋92根payloadSHA與本機一致，可先驗證再復用，勿重抓。
- **Full Audit / Files**: [資料報告](data-quality/2026-11-18-market-data-audit.md)；requirements／026 spec/plan/tasks對齊，T013完成，T014修復／T015防復發未做。兩邊各14921標的、SQLite quick_check ok，無invalid OHLCV/重複日期/orphans/close錯配。TW其他2360檔共同期OHLCV相同；US12178相同、19修訂（EP恢復＋18同根數價量待認證），無同類批量退縮。TW407檔基底尚有未解釋缺日，UScloud1010待分類；CMS/PCG身分衝突、SVA無有效價、TW6898/6938上市日隔離仍未解。
- **Data / Security**: 本機與雲端data/local來源／pointer／bundle均未寫、未建包／取行情／通知，會員DB未讀。雲端現有bundle仍TW17/US16但ETF不完整，本機仍TW16/US13，勿刪。三次診斷SSH公鑰皆finally撤銷true、key目錄清除，無agent/worker；request_url在稽核副本全redacted，不輸出憑證。全量逐檔證據在/private/tmp/daily-stock-database-audit-20261117；33檔ZIP /private/tmp/daily-stock-market-data-audit-20261118.zip（9,483,388bytes），不是異機備份。
- **Verification**: `python3 /private/tmp/daily_stock_database_audit.py local`、同檔`cloud`／`cloud --sources`／`cloud --inventory`；`PYTHONPATH=src .venv/bin/python /private/tmp/daily_stock_source_quality_audit.py data/local /private/tmp/daily_stock_source_quality_audit_local.json`；`python3 /private/tmp/daily_stock_compare_digest.py`；`python3 /private/tmp/package_daily_stock_audit.py`皆exit0。額外assert364／107434／0050缺335、TW2360/US12178 strict hash，ZIP33entries CRC與manifest各SHA全過。最後文件後git diff --check與diff檢閱；無程式改動，未重跑app Python/JS/HTTP/browser，2471/37基線維持；沒有驗次輪08:30。
- **Next / Constraints**: T014先在daily lock內備份指標／bundle，驗舊extras覆蓋全targets→沿用TW17/US16離線重建，驗364ETF與0050應337根，再原子發布；不要為錯pointer重抓。T015需target/history preflight、真上市日與逐檔共同期歷史回退保護，先寫失敗fixture。未解釋停牌／身份／metadata缺口另分級，不造資料。正式重構仍須具體批准；禁止同編工作樹與競爭行情workers。精確額度未知，本輪已完成使用者要求的全庫稽核。

---

### 2026-11-17 22:35 程式預防修補部署驗收快照（ETF缺口後由上方稽核更新）

- **Updated at**: `2026-11-17T22:35+08:00`
- **Last Agent**: `Codex`（使用者要求的程式預防修補已部署與線上驗收）
- **Branch / Latest Commit**: `main`；正式code **aa04479**（fix merge0146e0d＋EOF空白修正），本輪結果文件commit見git log -1，純文件保留本機避免另觸發部署。程式fix分支已FF main；待審027/48ac4ec完全未動。
- **Completed / Modules**: daily_inputs唯讀inspect與caller-locked cloud repair；明確root/layout＋來源/憑證角色白名單，全scope通過才no-follow fd修owner/600/700；檢查current/TW implicit/US全部companions與metadata同schema/date，缺證據blocked不下載。daily_update增加prepare CLI/stage、typed安全reason、busy skipped不覆status。cloud_runtime保留讀取失敗pointer與symlink可見性、marker升級。entrypoint startup/slot準備驗證、固定code/role/count JSON、bounded child輸出與單輪失敗隔離。spec/plan/tasks/requirements/guide同步，T010–T012完成。
- **CI / Production**: GitHub [44103666569](https://github.com/randychen1013/daily-stock-report/actions/runs/44103666569)同SHA success；Railway production/web **629bdf3c-b50e-4002-b2f6-dc2ede6a529a SUCCESS**、commitHash=aa04479...。22:32+08實際cloud-scheduler-v1：preparing→ready(preparation, repairs全0)→ready(preflight)→waiting，**next_run 11/18 08:30+08**；startup沒有抓行情。HTTPShealthz200/body ok，login GET200且頁面build_ref吻合。
- **Data / Security**: 雲端TW17/US16完整raw與18:23 active bundle保留，沒重抓／建包／發通知；cloud daily config僅由程式升級cloud_import_root，來源repair0無bytes變動。本機data/local只讀。無新SSH keys/agent／正式帳號／key變更；Git授權僅在記憶體做指定repo CI只讀查核，不輸出或保存token。所有合成fixture／本機HTTP隔離tmp，勿刪既有cache。
- **Verification**: 最後行為程式修改後 `sh scripts/check.sh` **2471 Python＋37 JS＋Django/migration dry-run＋uv build全過**；本機隔離HTTP43過，同最終SHA遠端workflow亦跑checks＋HTTP成功。實際cache唯讀inspector ready=true(0.818sec)；`python3 /private/tmp/daily_stock_ci_status.py`取得CI success、public healthz200與login version。`railway status --project 2eec6278-cad7-4bae-8278-70039455f96b --environment production --json`及deployment629...日誌 `--filter '@schema:cloud-scheduler-v1'`取得上述ready/waiting。最後文件修改後指定四檔git diff --check與diff檢閱。真實登入browser／下次完整自動更新未驗；不冒充CSRF或full-market PR已解。
- **Next / Constraints**: 本次程式修補/上線已完成；觀察11/18 08:30下輪完整結果，用 `@schema:cloud-scheduler-v1` 看等待/blocked/skip/finished。缺metadata需原證據，非root foreign owner需正確搬移身分，均不自動猜補／放寬權限。舊CSRF403、安全稽核、完整PR缺口維持；正式重構仍先具體方案＋本人同意。不可同編工作樹／併發資料下載，沒有本輪執行中worker或短期key需清。

---

### 2026-11-17 21:58 程式修補本機驗證與部署前快照

- **Updated at**: `2026-11-17T21:58+08:00`
- **Last Agent**: `Codex`（已獲准改程式，預防匯入/metadata/排程問題；本機檢查完成，準備CI/CD）
- **Branch / Latest Commit**: `fix/cloud-import-readiness`，已FF整合runner9b68d5d、待完成scheduler46840c2的merge；本輪完成commit見git log。線上目前仍4debd9dd/c930723，尚未換新程式；待審027不動。
- **Completed / Files**: 新daily_inputs.py：只讀inspect、明確cloud root且caller持daily lock的受限repair，先驗全scope/依賴再改owner/modes，no-follow fd、拒symlink/hardlink/特殊檔案/reserved/越界；同schema/date既有metadata才可改locator、缺來源不下載。daily_update增加prepare CLI/stage、安全reason與busy skip不覆status。cloud_runtime marker升級、保留讀取失敗的current pointer、保留symlink可見性。cloud_entrypoint增加startup/slot preparation、固定code/role/status日誌、單輪失敗隔離、bounded stdout與timeout。spec/plan/tasks/requirements/cloud guide同步。
- **Verification**: 最後程式修改後 `sh scripts/check.sh` **2471 Python＋Django/migration checks＋37 JS＋uv build全過**；43 HTTP以獨立tmp/8772通過（其後只補scheduler log投影，不改HTTP routes）；本機真cache只讀inspect ready=true、0.818sec。TDD含18初始紅燈、fd mode race/public event相容紅→綠、mock foreign UID/非root、隱式來源/metadata、busy lock不改status、失敗不抓價且保舊bundle、offline無網路、子程序secret/超量/timeout/錯誤後繼續。最後文件編輯後git diff --check與差異檢閱；正式新版本CI/deploy/startup/live尚未驗。
- **Data / Security**: 本機data/local只讀、沒有改cache/SQLite/XLSX；雲端18:23的TW17/US16 raw與bundle保留，無下載或worker。無新key/帳號/雲端設定改動。測試只用合成資料與隔離tmp。module保留一般本機public事件reader相容，沒有放寬原private loader。
- **Next / Constraints**: 提交已驗證合併→FF main→push既有origin→核對CI、Railway新revision與cloud-scheduler-v1 startup ready/waiting，確認無開機下載且health200；將T012與本置頂/會話/status更新後commit。不要部署或合併待審重構027；不可同編工作樹／併發取行情。新程式不補造缺metadata、不會在startup重抓已收盤行情；下個slot實際完成仍需獨立觀察。

---

### 2026-11-17 18:26 手動資料修復與補跑驗收快照

- **Updated at**: `2026-11-17T18:26+08:00`
- **Last Agent**: `Codex`（owner／metadata／隱式ETF companion修復與新行情發布完成）
- **Branch / Latest Commit**: `main`；階段起點 `990e37c`，本輪文件提交見 `git log -1`。應用程式與線上部署未改（功能483c689，部署4debd9dd/c930723），待審重構未動。
- **Completed**: 前輪11,013 entries owner修復與US12 metadata補齊已記錄。首個worker取得 **US16全部314日還原價＋ETF metadata15檔＋TW17**；18:12:48在build讀隱式 `/data/local/us-etf-metadata` 時仍遇UID501。第一輪漏了resolver會返回全部companions，已補修：config+current sources+所有US companion共檢查 **11,395 entries**、新增 **15 ownership修正**、**22 ticker JSON嚴格載入**全過，維持600/700，不改raw bytes。第二份備份 `import-ownership-before-20261117T101637.json` 在private state。
- **Published / No running worker**: PID1151離線重建已於 **18:23:22+08 complete／finished／published_local**，沿用新快取、無重複下載。新snapshot `daily-tw-2026-11-17-us-2026-11-16-74af99a982960c9f868f`；TW **11/17、2719檔**，US **11/16、12201檔**；bundle **363,827,200bytes**、XLSX **2,155,008bytes**。web-only各通知disabled。完整PR仍blocked_incomplete／樣本，未宣稱全市場認證。worker/log/job pointer保留private state供稽核；PID94/1151與watcher35801/12914均已結束。
- **Scheduler evidence**: 17:30:03+08 自動排程有觸發，既有PID94持daily lock，另一runner輸出 `daily_configuration_or_lock_unavailable` 並未開第二個下載／覆蓋原status；不能把此lock拒絕當新owner失敗或宣稱已自動成功發布。
- **Artifacts / Security**: 雲端US16完整raw／ETF16／TW17／current-sources與新SQLite/XLSX已保存，勿刪／重抓；舊raw證據仍在，active bundle已原子換新。只由既有prune政策保留最新run bundle。本機data/local未寫。**所有短期key（含兩個watcher與最後驗證）均撤銷true、本機key自動刪除，無SSH agent／新存取能力**。不動會員DB／密碼／Django secret／app程式。
- **Verification**: 安全腳本正常樹/bounds/symlink/hardlink/證據不變/archive/worker syntax測試重跑通過；`python3 /private/tmp/daily_stock_cloud_repair.py repair` exit0、11395/15/22 checks；`... start --offline` exit0；最終 `... status` exit0，取得complete/published_local、active bundle meta與`load_screener_overview`兩市場日期/數量/同snapshot皆吻合，public HTTPS `/healthz/` **200、body={status:ok}**，temporary_key_revoked=true。最後文件編輯後執行 `git diff --check -- docs/requirements-summary.md specs/026-daily-screener-website/spec.md docs/integrations/cloud-deployment.md docs/conversation-log.md docs/development-handoff.md docs/development-status.md`及diff檢閱。全套Python/JS/localhost/build未重跑（app未改）；真實登入瀏覽器／下一輪完整自動執行未驗。
- **Next / Constraints**: 本次修復與補跑已驗收；原排程08:30/15:30/17:30未改，下一時點11/18 08:30+08可觀察正式自動完成，不能把本次17:30 lock拒絕當完整自動成功。既有CSRF403根因、安全稽核與完整PR缺口沿歷史交接。無執行中worker、暫時不部署限制已解除，但一般檢查與重構事前同意維持；待審分支不改碼／整合／部署。不要為了診斷重抓這輪新cache，不可併發下載。

---

### 2026-11-17 17:08 第一輪修復與行情取得階段快照

- **Updated at**: `2026-11-17T17:08+08:00`
- **Last Agent**: `Codex`（使用者已授權修復；雲端 owner／缺失 metadata／來源指標已修，實際更新仍進行中）
- **Branch / Latest Commit**: `main`；本輪起點 `61d0c3b`，本輪文件提交見 `git log -1`。應用程式／線上部署未變（`c930723`／`4debd9dd`，功能基線483c689），待審重構不動。
- **Completed / Key Files**: 修復雲端 11,013 entries、5,326 ownership 變更，僅匯入 key/來源樹對齊 runtime UID/GID0/0、維持700/600。新發現原 US-12 metadata 目錄未上傳、US-13 pointer 指向Mac：從既有證據補5,686檔／16,005,714bytes，排除535MB歷史day檔；指標重定位雲端、日期/hash不變。備份 `/data/local/daily-update-state/import-ownership-before-20261117T085612.json`。private loader／key格式／identity/TW plan／TW base completeness 全過。同步requirements／026 spec／cloud deployment操作驗收；沒改app／安全loader／排程。
- **Running / Must resume**: **17:00:53+08 單一 detached updater PID94仍 running/acquisition**，US-16 split檢查10筆（最新2026-11-16）觸發314日還原價校對，免費12.5秒節流，約一小時以上。log/worker/job pointer 在 `/data/local/daily-update-state/ownership-repair-{update-20261117T090053.log,worker-20261117T090053.py,job.json}`。本機 status watcher exec **session35801**每45秒讀進度，結束自動撤銷短期key；先poll這個session，勿另開下載。舊bundle仍TW11/16、US11/13，**尚未成功發布**。
- **Local/cloud artifacts & security**: 本機data/local未寫，現有metadata只讀；雲端US-16 acquisition cache增加中，舊raw/bundle保留，勿刪/重抓。已完成單次連線key皆撤銷；watcher短期key僅在本次監看有效、finally清理，無SSH agent。未改帳號DB／Django secret／雲端設定／部署，沒輸出秘密。
- **Verification**: `.venv/bin/python /private/tmp/daily_stock_repair_safety_check.py` 正常樹/界限/symlink/hardlink/未變證據/archive/worker syntax通過；`python3 /private/tmp/daily_stock_cloud_repair.py repair` exit0，`... start` exit0，`... status` running+cache增加。最後文件編輯後：`git diff --check -- docs/requirements-summary.md specs/026-daily-screener-website/spec.md docs/integrations/cloud-deployment.md docs/conversation-log.md docs/development-handoff.md docs/development-status.md` 與diff檢閱。未重跑全套Python/JS/HTTP/build；live發布／市場日期與17:30排程仍待驗。
- **Next / Constraints**: 持續監看同一worker至complete/failed，成功必須核對published_local與新bundle日期／健康狀態；失敗安全log有stage/class/frames可定位，保留部分cache。**校對完成前勿push觸發部署、重啟或更換容器，否則PID94會中斷**；保留目前已驗服務。原17:30排程與手動worker共享daily lock，不能併發抓價。每次結束監看必須確認短期key撤銷；暫存orchestrator在/private/tmp、不進Git。重構事前同意與禁止待審分支整合／部署維持；不可同編工作樹或併發下載。

---

### 2026-11-17 16:35 owner 根因診斷快照

- **Updated at**: `2026-11-17T16:35+08:00`
- **Last Agent**: `Codex`（完成 Railway acquisition_failed 根因診斷，尚未修復雲端資料）
- **Branch / Latest Commit**: `main`；本輪起點 `71d7e5a`，本輪文件提交見 `git log -1`。線上仍 `c930723`／部署 `4debd9dd`，功能基線 `483c689`，待審重構未動。
- **Completed / Evidence**: runtime UID 0；雲端匯入的 `keys.json` owner UID 501/GID 50、mode 0600、regular/no symlink，現有 `load_private` 當場重現 **`ValueError: Acquisition file is not private`**，是 `refresh_daily_sources` 首次讀取、在 API 請求之前的阻擋，吻合今日 15:30 約 19ms 即 acquisition_failed。US identity/rate/ticker-types/metadata-source 與 TW plan 也同樣 UID 501/600 被拒；來源樹目錄 UID 501/700，config/state/sync/output 根目錄則 UID 0 且權限正常。只改 keys owner 不足，需一併處理匯入來源樹。未驗 API key 有效性／provider 連線。
- **Why missed**: preflight 只驗存在，未驗 private loader 的 owner/JSON/欄位條件；runner 泛化捕捉為 acquisition_failed，故日誌缺根因。未改其程式行為，本輪屬診斷。
- **Untracked data/local state**: 本機行情資料未寫入；雲端來源／key／SQLite/XLSX 未修改／重建，未抓行情／重試。舊網站結果保留，cache 勿刪／重抓。診斷短暫註冊的 SSH 公鑰已在 finally 撤銷（API true），本機公私鑰／variables／目錄已刪、精確關閉診斷 agent，無殘留新 key；未改帳密／部署設定。
- **Verification**: `.venv/bin/python` AST/compile 檢查暫存診斷腳本通過；`python3 /private/tmp/daily_stock_cloud_diagnosis.py` exit 0，唯讀 metadata／安全 loader probe 得到上述證據，`probe_finished=true`／`market_requests_made=false`／`cloud_files_modified=false`／`temporary_key_revoked=true`。本機 key 以 stat 核對 UID 501/600。診斷腳本未進 Git，暫時 key 已刪不可原樣重跑。最後文件編輯後執行 `git diff --check -- docs/conversation-log.md docs/development-handoff.md docs/development-status.md` 與 diff 檢閱；未重跑應用 Python/JS/HTTP/build／瀏覽器／實際更新。
- **Next / Constraints**: 在使用者授權修復後，僅對本專案匯入的憑證／來源樹對齊實際 runtime UID/GID、維持 600/700／拒絕 symlink，別直接放寬安全 loader 或改整個 /data/local/web。先嚴格載入驗證，再以單一 worker 更新及驗收新 bundle。原下次 17:30+08，未發生／未驗收；owner 未修正前預期仍失敗。正式重構仍須具體方案與明確同意，待審分支不改碼／整合／合併／部署。不可同編工作樹或併發 Fugle/Massive worker。

---

### 2026-11-17 16:22 排程首跑失敗查核快照

- **Updated at**: `2026-11-17T16:22+08:00`
- **Last Agent**: `Codex`（Railway 更新／排程操作問答與唯讀線上查核）
- **Branch / Latest Commit**: `main`；本輪起點 `64871ed`，本輪文件提交見 `git log -1`。線上仍 `c930723`／部署 `4debd9dd-62b7-4653-b582-03145df10359`，程式功能基線 `483c689`；待審重構分支未動。
- **Completed / Evidence**: 雲端 web instance `RUNNING`、deployment `SUCCESS`；**今日 15:30:01+08 排程已觸發但失敗**：`status=failed`、`stage=acquisition`、`error_code=acquisition_failed`、`website.status=previous_result_retained`，本次未發布新行情。不能再寫「等待首跑」或把部署成功當更新成功。詳細根因未出現在日誌，尚未定位。更新 conversation 與 development-status；無產品／程式更動。
- **How to inspect**: Railway → web → Deployments → 目前部署 → Deploy Logs，或 Observability，篩選 `@schema:daily-update-status-v1`（純文字本輪空結果）。完成須見 `status=complete`／`stage=finished`／`website.status=published_local`。網站快速看盤的「行情日期」可看各市場資料日；「更新狀態」只是覆蓋完整度。排程為 web 容器內每日台北 `08:30/15:30/17:30`，不是 Railway Cron，`cronSchedule=null` 預期正常。
- **Untracked data/local state**: 本輪未主動抓行情／重試／本機 cache 讀寫或 SQLite/XLSX 重建；雲端自動工作已失敗並保留舊網站結果，不能保證來源 cache 完全無部分變更（未進容器）。既有快取保留，勿刪／重抓；未建立／註冊 key、未改帳號／雲端設定。
- **Verification**: `railway status --project 2eec6278-cad7-4bae-8278-70039455f96b --environment production --json`；`railway logs --project 2eec6278-cad7-4bae-8278-70039455f96b --service web --environment production --since 8h --lines 240 --json`；同服務 `--since 2h --lines 10 --filter '@schema:daily-update-status-v1' --json`。SSH 唯讀嘗試因沒有本機 SSH key 未連線，遠端狀態檔 `/data/local/outputs/daily-update-status.json` 未讀。最後文件編輯後執行 `git diff --check -- docs/conversation-log.md docs/development-handoff.md docs/development-status.md` 與內容檢閱；未重跑 Python/JS/HTTP/build／瀏覽器，未重新驗證市場日期。
- **Next / Constraints**: 先定位 acquisition_failed，並驗收成功發布；下次預定今日 17:30+08，尚未發生／未驗收。現有 preflight 失敗不印、無 heartbeat／開機補抓等限制維持。重構須先列具體範圍並取得本人明確同意，待審分支不改碼／整合／合併／部署。登入 403 根因、安全稽核與全市場 PR 缺口沿歷史交接；不可同編工作樹或併發 Fugle/Massive 下載。

---

### 2026-11-17 13:52 維護性判斷快照

- **Updated at**: `2026-11-17T13:52+08:00`
- **Last Agent**: `Codex`（回答是否需重構；純評估/接力文件，未改程式）
- **Branch / Latest Commit**: `main`，本輪起點`ee549c0`；功能基線仍`483c689`，本輪文件提交見`git log -1`。重構分支仍`9a0bdf7`（程式基線`48ac4ec`），保留待審。
- **Completed / Key Files**: 於`docs/conversation-log.md`記錄明確判斷：需要局部整理，可以繼續獨立開發；沒有全面停工/重寫依據。screener.mjs目前1853行、混合多功能共享狀態是優先維護熱點；純核心/後端service分工保留。先解登入403與更新/排程驗收，再於新增大型看盤互動前提出經同意的局部方案。先前資料層拆分可延後，不是繼續開發的必需條件。
- **Untracked data/local state**: 本輪無行情cache讀寫、下載、SQLite/XLSX重建/刪除；未改key、正式帳號或雲端。既有快取與分支產物保留，勿刪/重抓。
- **Verification after final edit**: `git diff --check -- docs/conversation-log.md docs/development-handoff.md`與內容/diff檢閱；唯讀代理核對前端/後端分層。純文件未重跑Python/JS/HTTP/build/瀏覽器/雲端；先前測試紀錄不能當本輪實測或線上穩定保證。
- **Next / Constraints**: **正式重構先列範圍/差異/風險/驗收並取得使用者明確同意**；本輪提問不是批准，待審分支不得繼續改碼、整合main、合併或部署。現有登入403根因、排程首跑、正式PR與安全待辦沿歷史交接；本輪未指示修復或新功能。不可同編工作樹或併發行情下載。

---

### 2026-11-17 13:42 多人使用與網站分享問答快照

- **Updated at**: `2026-11-17T13:42+08:00`
- **Last Agent**: `Codex`（多人同時使用問答與既有 Railway 分享網址澄清；僅核對與文件）
- **Branch / Latest Commit**: `main`｜多人驗證紀錄 `0834571`，本次補充提交見 `git log -1`。功能基線仍 `483c689`，未改碼／push／部署。
- **Completed / Key Files**：於 `docs/conversation-log.md` 記錄多人 session 與資料邊界。技術支援多人各自帳號／獨立裝置，同帳號另一裝置登入不踢掉舊 session，舊 CSRF token 在原裝置仍可寫入。自選清單／雲端篩選組合按 owner 分開，共用帳號則共用資料；舊 Strategy 仍會員可讀、本人可改；同瀏覽器 localStorage 草稿未按帳號分開。
- **13:41 分享入口澄清**：使用者已給朋友正式 Railway 根網址。程式核對匿名入口會導向 `/login/?next=/`，無公開註冊功能；朋友仍需預先建立的成員帳號，給網址不會自動建帳。本輪未獲得各朋友帳號資訊／建帳要求。`web.open` 工具未能讀取該站，不視為網站故障或新線上驗證；前輪 403 已知發生於 POST 登入。
- **Untracked data/local state**：無行情讀寫、下載、SQLite/XLSX 重建或正式帳號／key／雲端設定變更。測試只用記憶體 SQLite 與合成帳號；保留既有快取，勿刪或重抓。
- **Verification**：`.venv/bin/python /private/tmp/daily_stock_multiuser_check.py` 三組 assert 通過：兩帳號三獨立 client 持續登入、第二 client 同帳號登入後第一 client 原 CSRF token 可建清單、不同帳號清單按 owner 區分。為循序隔離功能測試，不能冒充同時負載測試或線上實機驗收。最後文件編輯後執行 `git diff --check -- docs/conversation-log.md docs/development-handoff.md` 及差異檢閱；未重跑全套／localhost／正式雲端負載測試。
- **Next / Constraints**：
  - 多人技術能力與行情使用授權分開；原需求 5–10 人是目標、非實測容量，對多人提供私人研究行情的授權仍未核實。本輪未授權建帳／開放分享。前輪手機登入 CSRF 403 原因尚未精確定位，不能歸因於多人使用；若新開登入頁仍失敗，後續補安全原因分類日誌。
  - **正式重構必須先取得本人明確同意**，範圍／前後差別／風險／驗收需先提出。既有 `7f4763d`／`48ac4ec` 保留獨立分支待審，未批准前不得繼續改碼、整合 main、合併或部署。
  - 前輪 `15:30 Asia/Taipei` 雲端排程首跑、正式全市場 PR 缺口、安全稽核補強仍待辦；不可同編工作樹或併發行情下載。

---

### 2026-11-17 13:35 重構事前同意規則快照

- **Updated at**: `2026-11-17T13:35+08:00`
- **Last Agent**: `Codex`（記錄使用者要求「正式重構前要問我」；只有文件更新，停止進一步重構）
- **Branch / Latest Commit**: `main`，本輪起始`c930723`；文件提交見`git log -1`。重構成果仍在獨立工作樹`/private/tmp/daily-stock-refactor-20261117`（程式基線`48ac4ec`）。
- **Completed / Key Files**: `AGENTS.md`與`docs/requirements-summary.md`加入明確重構事前同意規則，優先於持續開發與例行Git自主。分支027 spec/plan/tasks及評估同步標註既有成果保留待審；不追認為已獲批准。兩邊conversation/handoff/status記錄本輪澄清。
- **Untracked data/local state**: 本輪無行情讀寫/下載/重建/刪除，無key/帳號/雲端變動。既有cache與分支產物保留，不刪除、不重抓。
- **Verification after final document edit**: `git diff --check`與文件diff/連結檢閱；本輪純文件，未重跑應用Python/JS/HTTP/build，無新瀏覽器/localhost/雲端驗證。先前測試只屬先前程式版本。
- **Next / Constraints**: 重構前先提交具體範圍、前後差別、風險與驗證，等使用者明確同意。既有7f4763d/48ac4ec未合main、未推送/部署；未批准前不再改碼、整合主線、合併或部署，保留待審。無需自行revert或刪分支。其他已授權工作沿歷史交接，不能藉此繞過重構同意。不可同編工作樹或併發行情下載。

---

### 本輪重構事前同意澄清前的交接快照

- **Updated at**: `2026-11-17T13:33+08:00`
- **Last Agent**: `Codex`（手機登入 CSRF 403 診斷；僅查核與文件，未改碼／部署）
- **Branch / Latest Commit**: `main`｜本輪起點 `c930723`；本輪文件提交編號見 Git log。Railway 目前部署 `4debd9dd-62b7-4653-b582-03145df10359`；功能基線仍 `483c689`。
- **Completed / Evidence**：
  - 使用者截圖為一般 HTML CSRF 403。Railway HTTP logs 確認 `2026-11-17 13:27:43+08` 與 `13:30:34+08` 的 `POST /login/` 回 `403`，屬登入表單安全驗證拒絕，不能解讀為密碼錯誤。
  - 登入模板已有 `{% csrf_token %}`；cloud runtime 有 HTTPS trusted origin 與 TLS proxy 設定。正式環境詳細 CSRF warning 未出現在本輪所讀部署日誌中，不能斷定缺 cookie、舊 token 或 Origin／Referer 哪一項是這次根因，也不能將無痕模式／部署重啟直接定罪。
  - 線上以空白帳密（不進行帳號認證）實測：新開 `/login/` `200`，安全 CSRF Cookie、`private, no-store` 與 `same-origin` Referrer-Policy 正常；帶新 cookie/token 及合法 Origin 或僅 Referer 的 POST 均 `200`（表單必填欄位錯誤）；兩種來源資訊都不帶時 `403`，符合安全預期。
  - 暫時恢復：直接重新開啟 `/login/` 取得新表單再登入，不從上一頁重送；若仍重現，需補安全的 CSRF 原因分類日誌來精確診斷，保留驗證與 `DEBUG=False`。
- **Local Data / Concurrency**：本輪沒有改動 `data/local/`、行情下載、SQLite/XLSX 重建或雲端設定；保留既有完整快取，勿刪／重抓。僅委派唯讀程式檢視，不可多代理同編工作樹或併發 Fugle／Massive 下載。
- **Verification**：
  - `railway logs --project 2eec6278-cad7-4bae-8278-70039455f96b --service web --environment production --http --status 403 --since 3h --lines 15 --json`：取得上述兩筆登入 403（其餘私人 request 欄位不抄入文件）。
  - `railway logs 4debd9dd-62b7-4653-b582-03145df10359 --project 2eec6278-cad7-4bae-8278-70039455f96b --service web --environment production --lines 80 --json`：有啟動紀錄，無本次 CSRF 原因。
  - `python3 /private/tmp/daily_stock_csrf_probe.py`：以上 4 種線上 HTTP 情境符合預期；腳本只存在暫存目錄、不輸出 cookie/token、不進 Git。
  - 最後文件編輯後執行 `git diff --check -- docs/development-handoff.md docs/conversation-log.md` 並檢閱差異。本輪純文件，未重跑應用程式／Node／localhost 全檢，未進行真實 iPhone 瀏覽器驗收，不能聲稱已根治這次錯誤。
- **Next / Constraints**：
  - 若使用者重新開啟登入頁仍失敗，優先補安全原因分類及重開登入入口（先同步規格與相應成功／拒絕回歸測試）；不得停用 CSRF 或開 production DEBUG。
  - 前輪 `15:30 Asia/Taipei` 雲端排程首跑、正式全市場 PR 缺口、安全稽核補強待辦維持，詳見下方前輪快照。

---

### 2026-11-17 12:58 前輪已部署功能與資料／排程查核快照（Antigravity）

- **Updated at**: `2026-11-17T12:58+08:00`
- **Last Agent**: `Antigravity`（完成 TW／US 跨市場共用篩選條件、窄版左軸＋圖內量能標示、三段式標籤／族群資訊切換實作並自動上線 `483c689` / `e91255ff`，並針對使用者詢問完成美股資料時效與雲端 CI/CD 自動部署實測查核）
- **Branch / Latest Commit**: `main`｜程式與遷移基線 `483c689`（已自動通過 GitHub Actions + Railway Wait-for-CI 部署 `e91255ff-ba28-4689-ba1f-2772aacd0aae` `[SUCCESS]`；本輪補齊交接與查核紀錄後推送同步）
- **Completed in Latest Phase（`483c689` 上線 ＋ 資料／排程／CD 查核）**：
  - **台美股共用篩選條件與草稿**：[models.py](../src/daily_stock_report/webapp/models.py) 擴充 `ScreenerPreset.market` 支援 `ALL`（「台美共用」，遷移 [0007_alter_screenerpreset_market.py](../src/daily_stock_report/webapp/migrations/0007_alter_screenerpreset_market.py)）、[screener_presets.py](../src/daily_stock_report/webapp/screener_presets.py) 與 [api_screener_views.py](../src/daily_stock_report/webapp/api_screener_views.py) 支援 `?include_shared=1`；[chart-model.mjs](../src/daily_stock_report/webapp/static/webapp/chart-model.mjs) 新增 `adaptConfigForMarket()`，共用條件與 RS 雙日／指標於 TW↔US 無痛續用並自動清理或換算不兼容基準／產業／市場過濾，[screener.mjs](../src/daily_stock_report/webapp/static/webapp/screener.mjs) 整合 `SHARED_DRAFT_KEY`。
  - **窄版左軸 ＋ 三段式標籤與族群密度切換**：[chart-renderer.mjs](../src/daily_stock_report/webapp/static/webapp/chart-renderer.mjs) 改採響應式 `chartMargins(width)`（手機左軸縮至 `48px`、桌機 `58px`）、精簡 `formatAxisTick` 並將 `drawVolumeZone` 峰值量標籤移入圖框內左上角；[screener.html](../src/daily_stock_report/webapp/templates/webapp/screener.html)、[app.css](../src/daily_stock_report/webapp/static/webapp/app.css) 與 `screener.mjs` 新增 `#detail-density-group`（`收起`／預設 `重點`／`全開`）搭配去重小族群藥丸（`+N 族群（展開）`）。
  - **美股更新與自動部署實測查核**：確認目前線上與本機 `daily-web-bundle.sqlite3` 均仍為昨晚 `2026-11-16 22:50+08` 建置版本（`as_of_TW = 2026-11-16`、`as_of_US = 2026-11-13`）；美股尚未追上 `2026-11-16` 收盤（`2026-11-17 05:00+08`）主因為 Railway 今日 `10:03+08` 才首度開機、`/data` 於 `10:10–10:20+08` 上傳完成（已錯過 `08:30` 時段），且 [cloud_entrypoint.py](../scripts/cloud_entrypoint.py) 開機無缺漏補抓機制，排程（`CLOUD_DISABLE_SCHEDULER` 未設）正等待今日 `15:30+08` 首跑（期間每次部署重啟會重設計時）。同時核對 `b4ff49a` 修通後每次推 `main` 均已自動通過 `checks.yml` 並部署至 Railway。
- **Verified Checks & Live Cloud**：
  - `sh scripts/check.sh && git diff --check`（於 `483c689` 最終程式修改後實測）：**`2,390` Python tests＋Django checks＋`makemigrations --check --dry-run`＋`37` Node JS tests＋`uv build`** 全過；`check_web_http.sh`：**43 HTTP checks** 通過（含 `market="ALL"`／`?include_shared=1`）。
  - **Railway Live**：`https://web-production-19dd57b3.up.railway.app`｜Deployment **`e91255ff-ba28-4689-ba1f-2772aacd0aae`** `[SUCCESS]`（`2026-11-17T04:54:28Z`）；`get-logs` 見 `Applying stock_web.0007_alter_screenerpreset_market... OK`；實測 `/healthz/` `200`、頁尾版本 `483c689a5a7c8c7eb9fcecef316306cdc11372fd`、新版靜態 JS／CSS 均生效（Mac 本機無常駐 launchd/cron；臨時 SSH key 已於前輪移除，未新增 key 登入遠端容器）。
- **Next / Constraints**：
  - 觀察今日 `15:30（Asia/Taipei）` 雲端自動排程首跑結果；若使用者希望開機自動補抓錯過的已收盤交易日（含早盤後自動補捉美股、不因日間部署錯過 `08:30`），或立即執行一次美股補抓／改用更清晰排程紀錄，可依確認執行。安全稽核補強項與全市場 PR 缺口（`blocked_incomplete`）待辦不變；不可多代理同編或併發資料下載。

---

### 2026-11-17 11:52 手機滿版＋緊貼＋自選清單上線（`Antigravity`，`2acd8a4` / `94238380`）

- **Updated at**: `2026-11-17T11:52+08:00`
- **Last Agent**: `Antigravity`（依手機截圖修正滿版深色無白邊、上方常駐股票資訊條、下方控制單排收齊與上下圖表緊貼對齊，並實作完整「個人自選清單收藏與維護」系統且自動部署上線 Railway）
- **Branch / Latest Commit**: `main`｜程式與遷移基線 `2acd8a4`（含前版視覺修正 `75fc7e0`；已通過 GitHub Actions + Railway Wait-for-CI 部署 `94238380-9e61-45f7-843d-11383f9c244d` `[SUCCESS]`；本輪補齊交接文件後推送同步）
- **Completed in Latest Phase（`75fc7e0` → `2acd8a4` 上線）**：
  - **手機全滿版無白邊 ＋ 常駐資訊 ＋ 上下圖表緊貼**：[app.css](../src/daily_stock_report/webapp/static/webapp/app.css) 於 `@media(max-width:800px)` 消除 `main.wide-main` 側距與白邊（`html/body:has(.market-workspace)` 滿版 `#0b141e` 底、`overflow: clip` 啟用 sticky）、加入頂部常駐 `#mobile-sticky-stock`（股號／收盤／PR／ΔRS／`☆` 收藏按鈕）、整理 `.chart-workspace-toolbar` 三排對齊；[screener.html](../src/daily_stock_report/webapp/templates/webapp/screener.html) 與 CSS `#lower-pane` 將 `.chart-pane`（`order:1`）緊貼置於上方 K 線圖下緣（僅留單行簡潔 `#screener-sub-quote`），並將 `#lower-pane .instrument-header`（`下方標的`／輸入／`鎖定基準`／`#subpane-mode` `.lower-mode-controls`）置於副圖下方成單排收齊。
  - **個人自選清單收藏與維護（Watchlists）**：新增 `Watchlist` 與 `WatchlistItem`（遷移 [0006_watchlist_watchlistitem_and_more.py](../src/daily_stock_report/webapp/migrations/0006_watchlist_watchlistitem_and_more.py)）、服務層 [watchlists.py](../src/daily_stock_report/webapp/watchlists.py) 與私有 CSRF/嚴格 JSON API `/api/v1/watchlists/`（[api_watchlist_views.py](../src/daily_stock_report/webapp/api_watchlist_views.py)）；看盤頁補齊一鍵 `☆/★`（自動建置預設「我的自選」）、側欄「★ 自選 (n)」篩選及內嵌維護面板 `#watchlist-manager-panel`，並新增 `/watchlists/` 獨立維護頁（[watchlists.html](../src/daily_stock_report/webapp/templates/webapp/watchlists.html)、[watchlists.mjs](../src/daily_stock_report/webapp/static/webapp/watchlists.mjs)）與 [base.html](../src/daily_stock_report/webapp/templates/webapp/base.html) 導覽連結。
  - **規格同步**：更新 [spec.md](../specs/026-daily-screener-website/spec.md) 與 [requirements-summary.md](requirements-summary.md)。
- **Verified Checks & Live Cloud（於最終程式修改後實測）**：
  - `sh scripts/check.sh`：**`2,389` Python tests＋Django checks＋`makemigrations --check --dry-run`＋`35` Node frontend tests＋`uv build`** 全過；`check_web_http.sh`（port `62918`）：**43 HTTP checks** 通過（含 presets + `/screener/rs-compare/` + `/watchlists/` 與 `/api/v1/watchlists/` CRUD／點號股票／隔離／CSRF）；`git diff --check` 通過。
  - **Railway Live**：`https://web-production-19dd57b3.up.railway.app`｜Deployment **`94238380-9e61-45f7-843d-11383f9c244d`** `[SUCCESS]`（`2acd8a4`）；`get-logs` 確認 `Applying stock_web.0006_watchlist_watchlistitem_and_more... OK`；實測 `/healthz/` `200`、匿名 `/watchlists/` `302`、`/api/v1/watchlists/` `401`、新版 `app.css`/`screener.mjs`/`watchlists.mjs` `200`。
  - 未自動化項目：未於真實 iPhone Safari 實機觸控驗收，建議請使用者重新整理網頁實測最新排版與自選功能。
- **Next / Constraints**：
  - 安全稽核補強項（本人 `/password/change/` 改密＋刪 Railway bootstrap 變數）、台北排程首跑與正式全市場 PR（TW `2,723`／US `12,197` 仍為 `blocked_incomplete` 樣本排名）列為待辦；不可多代理同編或併發資料下載。

---

### 2026-11-17 11:25 手機 UX ＋ 預設條件 ＋ 兩日 RS 比較初版上線（`Antigravity`，`301fd82` / `f90aba9c`）

- **Updated at**: `2026-11-17T11:25+08:00`
- **Last Agent**: `Antigravity`（依使用者「照你的建議改 開始」完成手機看盤 UX 優化、雙層篩選條件保存，與兩日大盤相對 RS 比較專業版，並已全檢後推送上線 Railway）
- **Branch / Latest Commit**: `main`｜程式與遷移基線 `301fd82`（已自動通過 GitHub Actions + Railway Wait-for-CI 部署 `f90aba9c-ed02-4a93-b51c-71745eb1d568` `[SUCCESS]`；本輪補齊交接文件後推送同步）
- **Completed in Latest Phase（`301fd82` 上線）**：
  - **手機 UX 與流暢度**：移除兩張 Canvas `pointerdown => activate` 誤觸；新增 `#lock-lower-pane`（預設勾選鎖定下方基準，清單／`↑↓`／`J K` 僅切換上方標的）；新增底部拇指浮動快捷列 `#mobile-quick-nav`（`← 上一檔`／目前索引進度／`下一檔 →`／`清單`／`篩選`）、`prefetchAdjacent()` 背景預抓上下檔；[chart-renderer.mjs](../src/daily_stock_report/webapp/static/webapp/chart-renderer.mjs) 與 [app.css](../src/daily_stock_report/webapp/static/webapp/app.css) 加入 `touch-action: pan-y`、觸控垂直滑頁優先過濾（水平 `dx > 10 && > 1.4*|dy|` 才平移）與 `#toggle-touch-pan` 鎖；`syncActiveListItem()` 原地更新 active 樣式免重繪 150 列。
  - **雙層篩選條件保存**：`localStorage` 依 `TW`/`US` 自動暫存草稿；新增資料庫模型 `ScreenerPreset`（遷移 `0005_screenerpreset`）、[screener_presets.py](../src/daily_stock_report/webapp/screener_presets.py) 與私有 CSRF/嚴格 JSON REST `/api/v1/screener/presets/`（跨裝置同步＋每市場單一預設），[screener.html](../src/daily_stock_report/webapp/templates/webapp/screener.html) 與 [screener.mjs](../src/daily_stock_report/webapp/static/webapp/screener.mjs) 補齊草稿恢復／預設載入／另存／更新／設為預設／刪除控制列。
  - **兩日大盤相對 RS 比較（選項 1 專業版）**：[rs.py](../src/daily_stock_report/rs.py) `compare_two_date_rs`、[web_bundle.py](../src/daily_stock_report/web_bundle.py) `load_bundle_rs_comparison` 與 `/screener/rs-compare/`（[screener_views.py](../src/daily_stock_report/webapp/screener_views.py)）於篩選區為主表單，顯示 `ΔRS %`、支持選填最低 RS 增幅 `%` 與「標的 T2 ≥ T1 未跌」，缺值保留 `None`；原 `/screener/lows/` 摺疊保留於次級 `<details class="swing-filters">`。
  - **規格同步**：更新 [spec.md](../specs/026-daily-screener-website/spec.md)、[screener-filter-catalog.md](egm/screener-filter-catalog.md)、[requirements-summary.md](requirements-summary.md)。
- **Verified Checks & Live Cloud（於最終程式修改後實測）**：
  - `sh scripts/check.sh`：**`2,387` Python tests＋Django checks＋`makemigrations --check --dry-run`＋`35` Node frontend tests＋`uv build`** 全過；`check_web_http.sh`（port `8768`）：**42 HTTP checks** 通過（含 `/screener/rs-compare/` 與 `/api/v1/screener/presets/` CRUD／隔離／CSRF）；`git diff --check` 通過。
  - **Railway Live**：`https://web-production-19dd57b3.up.railway.app`｜Deployment **`f90aba9c-ed02-4a93-b51c-71745eb1d568`** `[SUCCESS]`（`301fd82`）；`get-logs` 確認 `Applying stock_web.0005_screenerpreset... OK`；實測 `/healthz/` `200`、匿名 `/api/v1/screener/presets/` `401`、`/screener/rs-compare/` `302`、靜態 `screener.mjs`/`chart-model.mjs`/`chart-renderer.mjs`/`app.css` `200`。
  - 未自動化項目：未於真實 iPhone Safari 實機觸控驗收，建議請使用者實測回報手感。
- **Next / Constraints**：
  - 安全稽核補強項（本人 `/password/change/` 改密＋刪 Railway bootstrap 變數）、台北排程首跑與正式全市場 PR（TW `2,723`／US `12,197` 仍為 `blocked_incomplete` 樣本排名）列為待辦；不可多代理同編或併發資料下載。

---

### 2026-11-17 11:02 UX 定案與兩日 RS 評估（`Antigravity`，未改碼快照）

- **Updated at**: `2026-11-17T11:02+08:00`
- **Last Agent**: `Antigravity`（先提交平行 `Codex` 稽核收尾 `ea55a30` ＋ 完成「兩日期大盤相對 RS 提高」專業評估與手機 UX／雲端預設方案整理；尚未動手改碼，待使用者確認選項）
- **Branch / Latest Commit**: `main`（本機領先 `origin/main`，含 `ea55a30`＋本輪評估提交；線上維持 `b4ff49a` / `92788872` `SUCCESS`）
- **Completed in Latest Phase（UX 定案方向 ＋ 兩日 RS 評估，未改程式）**：
  - 整理「手機底部浮動換股＋鎖定下方基準＋`touch-action: pan-y`＋`localStorage`＋帳號私有 `ScreenerPreset`」完整實作方向。
  - 深度對比 [swings.py](../src/daily_stock_report/swings.py) `strict-swing-v2` 與使用者提議之「選兩日看相對大盤 RS（`Close_stock/Close_bench`）有無提高」：分析免等確認日與圖表 RS 線一致之優勢，以及「空頭少跌誤入選／單日突波／不等於價格不破前底」三大盲點，提出選項 1（區間 RS 為主＋跑贏 `%`＋可選門檻與不破前價）、選項 2（極簡純 RS 比較）、選項 3（維持低點墊高）供使用者拍板。
- **Verified / Untracked Local State**：
  - 本輪僅唯讀檢視 [screener_views.py](../src/daily_stock_report/webapp/screener_views.py)、[web_bundle.py](../src/daily_stock_report/web_bundle.py)、[swings.py](../src/daily_stock_report/swings.py) 與 [rs.py](../src/daily_stock_report/rs.py)；未更動 `data/local/` 或雲端設定。編輯後執行 `git diff --check`。
- **Next / Constraints**：
  - 待使用者確認：(1) 按提出的最專業方案動工手機 UX＋雲端 `ScreenerPreset`；(2) 兩日期比較選擇選項 1／2／3。確認後先寫 spec 與 TDD 測試再改碼。
  - 安全稽核補強項（本人 `/password/change/` 改密＋刪 bootstrap 變數等）、台北排程首跑與全市場 PR 缺口待辦不變；不可多代理同編或併發資料下載。

---

### 2026-11-17 10:58 CI/CD／key 安全稽核收尾（`Codex`，已於 `ea55a30` 提交）

- **Updated at**: `2026-11-17T10:58+08:00`
- **Last Agent**: `Codex`
- **Completed**: 獨立驗證 GitHub API `44004950480` completed/success 與 Railway `92788872` SUCCESS／RUNNING（`b4ff49a`），確認全自動 CI/CD 跑通並更新 [稽核報告](security/cicd-key-audit-2026-11-17.md)。

---

### 2026-11-17 10:52 CI/CD與手機UX評估（前版快照）

- **Updated at**: `2026-11-17T10:52+08:00`
- **Last Agent**: `Antigravity`（確認 `b4ff49a` CI/CD 綠燈自動部署 `92788872` `SUCCESS` ＋ 手機看盤 UX 卡頓誤觸與篩選儲存方案評估，未改程式）
- **Branch / Latest Commit**: `main`（領先 `origin/main` 含 `0fcf982`＋本輪紀錄；未推送以免純文件重啟線上容器）
- **Completed in Latest Phase（CI/CD 實機全通驗收 ＋ 手機 UI/儲存條件評估）**：
  - **CI/CD 全自動打通實證**：Railway `list-deployments` 確認 commit `b4ff49a` 已自行通過 GitHub Actions `Checks` 並經 Wait for CI 自動完成部署 **`92788872-eb16-47ba-9d02-762f8c081395`** `[SUCCESS]`。
  - **手機 UX 三大痛點根因定位與方案提出（待使用者確認方案後動手）**：
    1. [screener.mjs](../src/daily_stock_report/webapp/static/webapp/screener.mjs#L133) 對兩張 Canvas 綁 `pointerdown => activate(p)`，手機捲頁碰到底下 K 線即誤切去編輯 `lower`。
    2. [chart-renderer.mjs](../src/daily_stock_report/webapp/static/webapp/chart-renderer.mjs#L374-L391) 缺 `touch-action: pan-y` 且觸控搶 capture 重繪 2x Canvas、`renderList()` 重建 DOM、上下檔按鈕置於頁底導致很卡。
    3. `/screener/` 篩選只在 JS 記憶體未持久；提出「移除碰圖切換＋預設鎖定下方基準＋就近上下檔快速列＋`touch-action: pan-y`」與「瀏覽器即時記憶 ＋ 後端帳號私有篩選組合（可設預設、手機電腦同步）」雙層方案待拍板。
- **Verified Checks / Live Cloud**：
  - Railway `list-deployments`：`92788872` `[SUCCESS]`（`b4ff49a`）；本輪純評估文件未重跑全套測試（程式基準仍 `b4ff49a` 之 **2,383 Python＋33 JS＋41 HTTP checks**）；編輯後執行 `git diff --check`。
- **Next / Constraints**：
  - 待使用者回覆確認手機看盤 UX＋儲存篩選組合改版方向後，先補規格與 TDD 測試再實作。其餘 [安全稽核](security/cicd-key-audit-2026-11-17.md) 補強項、本人改密刪 bootstrap 變數、台北排程首跑與正式全市場 PR 缺口待辦維持不變。
  - 工作樹另有未納入本次提交之 `docs/security/cicd-key-audit-2026-11-17.md` 修改，務必保留；不可多代理同編或併發資料下載。

---

### 2026-11-17 10:43 兩低點參數放寬問答（`Codex`，`0fcf982`）

- **Updated at**: `2026-11-17T10:43+08:00`
- **Last Agent**: `Codex`
- **Completed**: 實測 `compare_swing_lows` 反例證明放寬左右根數或配對窗口並不保證符合檔數只增不減（兩組反例 assert 通過，詳細見 [conversation-log.md](conversation-log.md)）。

---

### 2026-11-17 10:43 CI零秒失敗修復（Antigravity 前版快照）

- **Updated at**: `2026-11-17T10:43+08:00`
- **Last Agent**: `Antigravity`（先提交平行 `Codex` 安全稽核 `3af304c`，再完成 `checks.yml` 0 秒 `startup_failure` 修復、回歸測試與推送驗證；詳細見 [conversation-log.md](conversation-log.md)）
- **Branch / Latest Commit**: `main`（本輪修復與紀錄提交後推送 `origin/main` 實測遠端 CI/CD）
- **Completed in Latest Phase（`.github/workflows/checks.yml` 0 秒失敗修復）**：
  - [checks.yml](../.github/workflows/checks.yml)：依使用者手機截圖（`Duration: 0s`／無 Job）與平行 `Codex` 稽核，將不合法寫在 `jobs.quality.env` 的 `${{ runner.temp }}` 三個變數移入第一個 step `Configure isolated runner paths`（寫入 `"$GITHUB_ENV"`）。
  - [test_ci_smoke_setup.py](../tests/test_ci_smoke_setup.py)：補上 `test_checks_workflow_avoids_invalid_job_level_runner_context()` 防止日後在 `steps:` 前誤用 `runner.` context（先紅後綠）。
- **Live Cloud & Local State**：
  - Railway Live 維持 `https://web-production-19dd57b3.up.railway.app`｜Deployment `6601c783` `[SUCCESS]`（`7622c14`）；本輪修復推送後持續觀察新版 CI 與 Wait-for-CI 自動部署結果。TW `2,723`／US `12,197` 檔仍為 `blocked_incomplete` 樣本排名口徑。
- **Verified Checks（於最終程式／workflow 修改後實測）**：
  - `sh scripts/check.sh`：**`2,383` Python＋`33` JS＋Django checks＋`uv build`** 全過；`check_web_http.sh`：**41 checks** 通過；`git diff --check` 通過。
- **Next / Constraints**：
  - 確認本次推上 `origin/main` 後 GitHub Actions `Checks` 轉綠與 Railway Wait-for-CI 自動部署；其餘 [安全稽核](security/cicd-key-audit-2026-11-17.md) 後續補強項（本人 `/password/change/` 改密＋刪 Railway bootstrap 變數、Docker `--locked`/安全測試/代理 IP 隔離、台北排程首跑與全市場 PR 缺口）持續列為待辦。
  - 不可多代理同編同一工作樹或併發 Fugle／Massive 下載／快取寫入。

---

### 2026-11-17 10:40–10:42 CI/CD 與 key 安全稽核（`Codex`，已於 `3af304c` 提交）

- **Updated at**: `2026-11-17T10:40+08:00`
- **Last Agent**: `Codex`
- **Completed**: 產出 [安全稽核報告](security/cicd-key-audit-2026-11-17.md)：確認 `checks.yml:21–23` job env 不允許 `runner.temp`、Railway HTTPS/登入端點保護正常、現用兩把行情 key 於掃描 Git 歷史零命中、本機權限 `0700`/`0600` 正常，並列出 bootstrap 變數殘留、Docker 鎖檔、代理 IP 等後續強化項目；131 項相關測試通過。

---

### 2026-11-17 10:35 兩低點參數放寬問答（前版快照）

- **Updated at**: `2026-11-17T10:35+08:00`
- **Last Agent**: `Codex`
- **Branch / Latest Commit**: `main`／`befdecb`（本輪問答文件提交見最新 Git log；最新程式仍 `7622c14`）
- **Completed（兩低點如何放寬之問答）**：
  - 說明可先試左1／右1／±3，放寬單一低點判定、完整窗口等待由5降為4交易日；若±5／右1則等6交易日。最低優先重新選點使最終檔數不保證增加；嚴格破低／墊高仍固定，持平不算。未套用設定或改算法，詳見 [conversation-log.md](conversation-log.md) 最新 entry。
  - 僅修改本輪兩份接力文件；Antigravity 原有 CI 問答已先提交 `befdecb`，未混入或覆寫其未提交工作。沒有新需求或應用程式變更。
- **Untracked `data/local/`**：沒有讀寫快取、API下載、SQLite／XLSX重建或刪除；保留全部既有資料，不重抓。前輪TW `2,723`／US `12,197` 檔與 `blocked_incomplete` 樣本排名口徑未重新實測。
- **Verified Checks（最終文件編輯後）**：
  - `git diff --check -- docs/conversation-log.md docs/development-handoff.md` 通過；`git diff -- docs/conversation-log.md docs/development-handoff.md` 已檢閱。
  - 純問答文件，未執行Python／JS／HTTP／build／瀏覽器或雲端驗證；上一輪程式基準仍為 `7622c14` 的 `2,382` Python＋`33` JS＋`41` HTTP checks。
- **Next / Constraints**：
  - CI `checks.yml` 連續失敗：Antigravity 已請使用者提供最新 `quality` job 紅色錯誤段落，待依實際錯誤修復再推送，避免重複失敗通知；本輪不推送或部署。
  - Railway 每日排程首跑／正式全市場PR資料缺口與安全收尾沿用前輪待辦；本輪未改雲端環境。
  - 不可多代理同編同一工作樹，或併發Fugle／Massive下載及修改同一快取；子代理僅唯讀。

---

### 2026-11-17 10:34 GitHub checks 失敗通知確認（Antigravity 前版快照）

- **Updated at**: `2026-11-17T10:34+08:00`
- **Last Agent**: `Antigravity`（確認使用者 GitHub Inbox 截圖之 `checks.yml` 連續失敗通知；詳細問答見 [conversation-log.md](conversation-log.md)）
- **Branch / Latest Commit**: `main`（本機領先 `origin/main`，含 `152183e` `Codex` 兩低點參數解釋＋本輪交接紀錄；為免在修通前重複寄失敗信，本輪暫不推送，待確認 CI 錯誤後一併修復推送）
- **Completed in Latest Phase（GitHub Actions `checks.yml` 失敗通知確認，未改程式）**：
  - 檢視使用者上傳之 GitHub Mobile Inbox 兩張截圖：確認從 `13h` 前到 `9m` 前（對應 `1a5131b`／`7622c14`／`c300012`／更早推送）每次 `push main` 後 `.github/workflows/checks.yml` 皆失敗，這正是 Railway `Wait for CI` 跳過自動佈署的原因（約 `100s` 失敗推估已在 Runner 啟動後才報錯）。已請使用者點開最新一筆失敗通知內的 `quality` job 截圖紅色錯誤段落以精準對症修復。
- **Live Cloud & Unchanged State**：
  - Railway Live 維持 `https://web-production-19dd57b3.up.railway.app`｜Deployment **`6601c783`** `[SUCCESS]`（`7622c14`）；本地快取與資料庫口徑不變（TW `2,723`／US `12,197` 檔，正式全市場 `pr` 仍為 `blocked_incomplete` 樣本排名）。
- **Verified Checks**：
  - 本輪純截圖回覆與接力紀錄，未重跑程式測試；前版程式基準為 `7622c14`（`2,382` Python＋`33` JS＋`41` HTTP checks）；本輪編輯後檢查 `git diff --check`。
- **Pending / Next Tasks**：
  - 取得使用者點開 `checks.yml` 失敗 job 截圖／錯誤訊息後，修復 `.github/workflows/checks.yml`（或跨 OS 測試差異）使 `Wait for CI` 全自動 CD 跑通；其餘安全改密與台北每日排程首跑驗收待辦不變。
  - **Concurrency constraints**：不可多代理同編工作樹，或併發執行 Fugle／Massive 下載與修改同一行情快取。

---

### 2026-11-17 10:29 「自選兩個低點比較」參數與算法解釋（`Codex`）

- **Updated at**: `2026-11-17T10:29+08:00`
- **Last Agent**: `Codex`
- **Branch / Latest Commit**: `main`／`152183e`（接續 `1a5131b`；詳細問答置頂於 [conversation-log.md](conversation-log.md)）
- **Completed**: 核對網站欄位、API、`web_bundle.py` 與 `strict-swing-v2` 核心，說明基準指定日低點、個股 ±交易日配對、嚴格 Low、固定選點排序、後低點比較與完整窗口等待（網頁預填左2／右2／±3；未改程式與雲端）。

---

### 2026-11-17 10:21 Railway 上線與實盤快取移植（前版快照）

- **Updated at**: `2026-11-17T10:21+08:00`
- **Last Agent**: `Antigravity`（詳細對話與實機驗證見 [conversation-log.md](conversation-log.md) 最上方）
- **Branch / Latest Commits**: `main`（最新程式 `7622c14`，本輪交接紀錄隨後提交並推送 `origin/main`）
- **Completed in Latest Phase（Railway 實機上線 ＋ 1.0 GB 實盤快取移植 ＋ `private_cloud` 讀包 Bug 修復）**：
  - **關鍵修復（`7622c14`）**：[chart_source.py](../src/daily_stock_report/webapp/chart_source.py) `bundle_mode_enabled()` 原強制 `settings.DEBUG` 才讀 SQLite bundle，已更新為 `(bool(settings.DEBUG) or bool(getattr(settings, "PRIVATE_OWNER_USE", False)))`，使正式防錯模式（`DEBUG=False`）的 `settings.private_cloud` 可安全讀取 `daily-web-bundle.sqlite3`（`settings.production` 仍強制 `demo` 封鎖），補齊 [spec.md](../specs/026-daily-screener-website/spec.md) 與 [test_cloud_deployment.py](../tests/test_cloud_deployment.py) 回歸測試。
  - **雲端 `/data` 搬移與實測**：透過本機剛裝好授權的 `~/.railway/bin/railway`（`5.74.1`）以加密 SSH 傳入精簡後 `250 MB` 壓縮種包至 `/data/local/`（占 `1.1G / 4.4G`，含 `TW-2026-11-16-fast`、`TW-EXTRAS-2026-11-16`、`US-2026-11-13`、`US-ETF-2026-11-13`、台股基底、`keys.json` 及 `daily-web-bundle.sqlite3`），隨即清除暫用 SSH key 與本地壓縮檔。
  - **區域說明**：已依要求保留新加坡（`asia-southeast1-eqsg3a`）未更動，並確認容器內直連 TWSE／TPEx 三張表皆 `HTTP 200`。
- **Live Cloud & Local State**：
  - **Railway Live**: `https://web-production-19dd57b3.up.railway.app`｜Deployment **`6601c783-85be-41c7-9538-894d9dff1584`** `[SUCCESS]`（`7622c14`）；`/healthz/` `200 {"status": "ok"}`、`/static/webapp/screener.mjs` `200`、`/screener/` 匿名 `302`；容器內 `load_screener_overview_for_web` 實測 TW `2,723` 檔（`2026-11-16`）／US `12,197` 檔（`2026-11-13`），`daily_update --preflight` 回傳 `{"status": "ready", "delivery_mode": "web_only"}`。
  - **資料完整性口徑未變**：`daily-web-bundle.sqlite3` 兩市場 `pr` 全為 `0`、`sample_pr` 分別為 `2,093`／`10,182`，維持 `blocked_incomplete`／`is_full_market_complete=0` 與網站「部分資料・樣本排名」揭露。
- **Verified Checks（於 `7622c14` 編輯後實測）**：
  - `sh scripts/check.sh`：**`2,382` Python＋`33` JS＋Django checks＋`uv build`** 全過；`check_web_http.sh`：**41 checks** 通過；`git diff --check` 通過。
- **Pending / Next Tasks**：
  - **GitHub Actions `Wait for CI`**：commit `7622c14` 之自動部署 `98c88804` 在等候 GitHub `Checks` 約 100 秒後被 Railway 跳為 `SKIPPED`（現線上 `6601c783` 為手動觸發），需向使用者確認 GitHub Actions 頁面實際錯誤並修通，才能達成免手動全自動 CD。
  - **安全與日用收尾**：提醒使用者登入後於 `/password/change/` 改密並從 Railway Variables 刪除 `CLOUD_BOOTSTRAP_USERNAME`／`CLOUD_BOOTSTRAP_PASSWORD`；待驗收台北 `15:30`／`17:30` 自動增量抓價首次跑完。
  - **Concurrency constraints**：不可多代理同時編輯同一工作樹，或併發執行 Fugle／Massive 下載與修改同一資料快取。

---

### 2026-11-17 09:59 密碼變數資安釐清 ＋ `Codex` 評估提交（前版快照）

- **Updated at**: `2026-11-17T09:59+08:00`
- **Last Agent**: `Antigravity`；已先將前輪 `Codex` 四份評估文件乾淨提交為 `6eeed4f`，再補記 [cloud-deployment.md](integrations/cloud-deployment.md) 建帳號改密警語（`c300012`）。

---

### 2026-11-17 00:34 競品重評與個人價值建議（`Codex`，已於 `6eeed4f` 提交）

- **Updated at**: `2026-11-17T00:34+08:00`
- **Last Agent**: `Codex`；最新實質對話見 [conversation-log.md](conversation-log.md)。
- **Branch / Latest Commits**: `main`／`53f2561` → 由 `Antigravity` 依指示核對無誤後於 `6eeed4f` 提交四份檔案。
- **Completed in Latest Phase（競品／長期個人價值建議，未改程式）**：
  - [market-alternatives.md](market-alternatives.md) 新增 2026-11-17 重評：一般看盤／技術選股已有成熟替代，XQ／TradingView 可客製，Finviz Elite 有通知／匯出，不能主張獨家能力。
  - 保留價值是本人精確規則與日常流程整合；尚無同規則競品實測、省時量測、資料更準或投資績效優勢證據。建議先補資料完整性／每日穩定運行；使用者尚未決定停做、縮減或改用競品，既有規格未變。
  - 最新追問如何更不可取代：提出每日變化與原因／歷史快照 → 個人觀察與略過理由＋全部候選後續追蹤 → 以新資料驗證規則。個人當時的研究紀錄可累積價值，但 AI 日誌／自然語言選股市面已有，不能稱獨家。候選尚未選定，未改 spec／tasks；詳見評估文件最新段落。
  - 補記使用者的沙箱風險提問：`.git` 為預設唯讀保護，不是有害內容判定；本次指定四份文件的 `git add` 是可取消的本機暫存。未自行解除限制、未將提問當作提高權限的授權。
  - **重要現況揭露**：本機 bundle 可瀏覽 TW `2,723`、US `12,197` 檔，但正式 `pr` 有值均 `0`；樣本 `sample_pr` 分別 `2,093`／`10,182`。兩市場 `blocked_incomplete`、`is_full_market_complete=0`，不能稱完整全市場正式排名已完成。網站已有樣本標示。
- **Untracked Local State（`data/local/`）**：
  - 本輪只有 SQLite 唯讀查詢，沒有寫入、重建、下載或刪除；保留全部既有基底快取與輸出。bundle 日期 TW `2026-11-16`／US `2026-11-13`，技術 schema 沿用 `daily-technical-v2`。
  - 前輪交接記載 `outputs/runs/` 約 `2.5G`、雲端搬移約 `1.0 GB` 必要快取＋SQLite＋私有憑證；本輪未重新量測，勿當成今日磁碟／外部驗收。不得提交或輸出憑證。
- **Verified Checks（本輪純文件，於最終編輯後核對）**：
  - `git diff --check -- docs/market-alternatives.md docs/conversation-log.md docs/development-handoff.md docs/development-status.md`：通過；已檢閱差異及置頂內容。
  - `sqlite3 -readonly data/local/outputs/daily-web-bundle.sqlite3 "SELECT market,COUNT(*),COUNT(pr),COUNT(sample_pr) FROM stocks WHERE is_benchmark=0 GROUP BY market;"`：`TW|2723|0|2093`、`US|12197|0|10182`。metadata 另以 Python `sqlite3` URI `mode=ro` 核對上述日期／完整性狀態。
  - 未重跑應用程式測試、localhost HTTP、瀏覽器、node、每日更新或實際雲端部署；前輪程式基準為 `2381` Python／`33` JS／`41` HTTP checks 通過，本輪未將其當作重新驗證或投資績效證據。
- **Pending / Next Tasks**：
  - 文件尚需 Git 提交；須有 `.git` 寫入的執行授權。已完成內容檢查，保留工作樹修改，不反覆申請同一核准、不繞過限制。續作先核對狀態與 diff，再暫存上述四個明示路徑及提交；不可聲稱本輪已提交。
  - 評估建議尚未轉為新實作任務；若後續對照競品，使用相同日期／商品母體／公式／價格口徑，記錄結果差異與操作時間，不混用 RS／PR／RSI。
  - 既有 Railway 待辦仍是 GitHub 私有倉庫授權與綁定／Wait for CI、足夠 Volume／RAM 的方案、快取搬移及首次登入／日用驗收。最新已知狀態為專案／網域建妥而尚無實際 deployment；本輪未連線確認，不宣稱已上線。
  - **Concurrency constraints**：不可多代理同時編輯同一工作樹，也不可啟動競爭 Fugle／Massive 下載或修改同一資料快取；本輪兩個子代理只做產品建議／官方文件查核，均未寫檔，沒有下載 worker。

---

### 2026-11-16 23:48 遠端部署準備交接（前版完整快照）

- **Updated at**: `2026-11-16T23:48+08:00`
- **Last Agent**: `Antigravity`（詳細對話紀錄見 [conversation-log.md](conversation-log.md) 最上方）
- **Branch / Latest Commits**: `main`（程式調校 `9e1c7e7` 已推上 `origin/main`；最新狀態與對話紀錄於本次提交）
- **Completed in Latest Phase（遠端推播 GitHub ＋ CI/CD 調校 ＋ Railway 專案佈建）**：
  - **規格與文件**：更新 [spec.md](../specs/026-daily-screener-website/spec.md)、[requirements-summary.md](requirements-summary.md) 與 [cloud-deployment.md](integrations/cloud-deployment.md)。
  - **雲端／CI/CD 關鍵調校**：
    1. [cloud_runtime.py](../src/daily_stock_report/cloud_runtime.py)＋[cloud_entrypoint.py](../scripts/cloud_entrypoint.py)：新增 `resolve_cloud_runtime_env()`（自動對應 `RAILWAY_GIT_COMMIT_SHA` → `APP_BUILD_REF`、`RAILWAY_PUBLIC_DOMAIN`＋`healthcheck.railway.app`＋`127.0.0.1` → `ALLOWED_HOSTS`／`CSRF_TRUSTED_ORIGINS`）與 `sync_cloud_daily_config()`（支援偵測 `TW-*-fast/daily`、`US-ETF-*`、`TW-EXTRAS-*`，並自動清理來自本機 Mac 的跨機失效路徑）；啟動先等 `gunicorn` 就緒再開 Caddy。
    2. [deploy/Caddyfile](../deploy/Caddyfile)：加上 `{ auto_https off }`，避免邊緣 TLS 代理內部重複試簽憑證。
    3. [daily_update.py](../src/daily_stock_report/daily_update.py)：新增 `prune_old_run_bundles`（清理舊版 `runs/*/daily-web-bundle.sqlite3` 約 354 MB/次，僅保留最新 1 份＋歷次 `.xlsx`／JSON）。
  - **GitHub 與 Railway 現況**：
    - 已推送 `origin/main` 至 `9e1c7e7`，觸發 GitHub Actions [checks.yml](../.github/workflows/checks.yml) CI。
    - 已於 Railway 建立專案 `daily-stock-report`（`2eec6278-cad7-4bae-8278-70039455f96b`）、服務 `web`（`5ba938b9-5960-4749-bf4a-e2a7bdd483ec`，`asia-southeast1-eqsg3a` 新加坡）、網域 **`https://web-production-19dd57b3.up.railway.app`**、環境變數與 `/data` Volume `stock-data`（`a6bd1855-bf27-4ef3-86c7-535bd539aae7`）。
- **Untracked Local State（`data/local/`）**：
  - [daily-web-bundle.sqlite3](../data/local/outputs/daily-web-bundle.sqlite3) 維持最新完整 `daily-technical-v2`（TW `2,723` 檔 / US `12,197` 檔）；本機 `outputs/runs/` 現占 `2.5G`（含歷史未剪枝 SQLite 複本，雲端移植只需傳 ~1.0 GB 必要基底快取＋最新 SQLite＋`keys.json`）。
- **Verified Checks（於最終程式／測試編輯後實測）**：
  - `.venv/bin/pytest -q`：**`2381 passed in 40.80s`**；`sh scripts/check_frontend.sh`：**`33 passed, 0 failed`**；`uv build` 通過；`check_web_http.sh`：**41 checks passed**；`py_compile`／`git diff --check` 通過；Railway `/data` 實際建置受限目前帳號方案上限 `500 MB`，`connect-service-source` 因私有 GitHub Repo 尚未於 Railway 授權 OAuth 而回 `User does not have access to the repo`（尚無實機 deployment）。
- **Pending / Next Tasks**：
  - 使用者尚須於 Railway 完成：(1) 綁定 GitHub `randychen1013/daily-stock-report`（`main`＋勾選 **Wait for CI**）觸發首版 Build；(2) 升級 **Hobby（\$5/月起）** 將 `stock-data` 擴充至 `5 GB`（5120 MB）及提升 RAM 至 2 GB；(3) 透過 `railway` CLI SSH／Volume 上傳本機 `data/local/` ~1.0 GB 基底＋`keys.json`＋建立首個登入帳號。
  - 併發警告：不可兩代理／兩排程同時啟動 Fugle／Massive 下載或修改同一本地快取。


## 歷史接續紀錄（以下為前版歸檔）

### 2026-11-16 23:25 網站篩選靜態資源 `?v=` 自動防快取 ＋ 新條件置頂

- **Updated at**: `2026-11-16T23:25+08:00`（`Antigravity`）
- **Completed**：[context.py](../src/daily_stock_report/webapp/context.py) 新增 `_asset_version()` SHA-256 防快取與模板 `?v={{ asset_version }}`，[screener.mjs](../src/daily_stock_report/webapp/static/webapp/screener.mjs) 置頂 3 項趨勢模板篩選；`.venv/bin/pytest -q` `2378 passed`，`33` JS＋`41` HTTP checks passed。

### 2026-11-16 23:06 網站新增 3 項趨勢模板篩選條件（`daily-technical-v2`）

- **Updated at**: `2026-11-16T23:06+08:00`（`Antigravity`）
- **Completed**：[technical_indicators.py](../src/daily_stock_report/technical_indicators.py)＋[screener.mjs](../src/daily_stock_report/webapp/static/webapp/screener.mjs) 完成 `sma200_rising_1m`、`above_52w_low_25pct`、`within_52w_high_25pct`；重建 `daily-web-bundle.sqlite3`（TW 過三條件 188 檔、US 過三條件 1,467 檔）。

### 2026-11-16 22:55 免通知 `web_only` ＋ 私人雲端無 Mac 部署準備 ＋ 實盤 364 ETF 修復

- **Updated at**: `2026-11-16T22:55+08:00`（`Antigravity`）
- **Completed**：修復 `extras.py` `_latest_stock_info_by_symbol` 字串 `"None"` ASCII Bug 恢復全部 364 檔台股 ETF、新增 `delivery_mode: "web_only"` 與 `daily_schedule.py --web-only`、建置 `settings.private_cloud` + `/healthz/` + `cloud_runtime.py` + `Dockerfile` + `deploy/Caddyfile*` 與指南；`.venv/bin/pytest -q` `2376 passed`。

### 2026-11-16 22:15 台股官方三表極速日批疊加 ＋ 同日 `us_etf_dir` 重用

- **Updated at**: `2026-11-16T22:15+08:00`（`Antigravity`）
- **Completed**：`tw_daily_batch.py` + `base-plan.json` + `tw_daily_dir` + `extract_tw_raw_ohlcv` / `run_daily_verification` 整合＋`is_us_etf_dir_complete_for_date`；官網三表實測 `0.38s` 覆蓋 `2,720 / 2,723` 檔；`.venv/bin/pytest -q` `2368 passed`。

### 2026-11-16 21:20 最小可用每日閉環初版 ＋ 新需求規範 snapshot

- **Updated at**: `2026-11-16T21:20+08:00`（`Antigravity`）
- **Completed**：新增 `New requirements triage (Specs & Tests)` 於 `AGENTS.md`、新增 Telegram Bot 交付（`notifications/telegram_delivery.py`）、`daily_update.py` 單一／多通道彈性閉環、`daily_sync.py` 複製 `tib-list.json`、`daily_schedule.py --kind web`。`.venv/bin/pytest -q` `2360 passed`、`check_frontend.sh` `32 passed`、41 項 `check_web_http.sh` passed。

### 目前優先恢復點：025全市場Gmail驗證（2026-11-13）

2026-11-14最新：本人要求立即最小可用成果，已安全交付並寄Gmail，readback核對真實XLSX附件822759 bytes及SENT／INBOX；沒有把此部分交付當完整T007。新verification_mvp離線builder與renderer --mvp保留US5672／TW1986列，美股4573樣本PR在獨立S欄（非全市場，K全PR仍未就緒）；台股僅1961筆當日收盤價，技術欄全停用。私有輸入／附件／summary／artifact-manifest／delivery-receipt在data/local/verification-mvp-20261114。最新tests2193 Python＋23 JS、Django／migration／build與實際nativeTable XML／兩sheet視覺均通過；ExcelApp點擊未驗。使用者先看最小版，原全市場來源與台股調整仍是後續未完成事項。勿把早期「尚未寄任何信」當最新狀態，也勿重複寄相同MVP。

最新整合已驗2190 Python＋18 JS／check／migration／build。schema4支援未知／空歷史但阻擋不可信partial PR，JSON只對4加品質欄；US materializer已真實生成全5672列（當時35metadata），1130 source_incomplete使PR整池blocked/ranked0，MA2004642、RS線True719。私有us-verification-export.json／us-verification-quality.json／us-workbook-metadata.json是來源未齊試算，不寄送／不給使用者當完成附件。讀USsnapshot入口見025quickstart，下載更多metadata後再生成。新增附件品質文字尚未實際XLSX視覺驗，不宣稱T007完成。

本輪最後資源primary87%used／weekly14%used，free reset2次，本輪未呼叫consume。收尾後只能依實際餘裕開有界單位，勿啟動大型事件引擎。下一必要工作：繼續原有三個資料worker＋補史queue，先查manifest／private session／lock，確認活性再resume；US原raw已完成，不需重開。TW split/par第一手研究在025/par-value-evidence.md，尚有現金減資／現增口徑、配股歷史面額、轉板／停牌與缺價待核，不能用roundedreference猜factor或把完整性閘門關掉。尚未寄Gmail。

最新US：314日raw已完整取得，Overview worker51新tests／相關326回歸及獨立review通過；兩筆真實checkpoint後已續傳所有候選priority queue，理論全數約19.7h另加重試。工具us_metadata_fetch --wait-for-raw持原lock由cache重建plan；同root/rate，metadata-manifest.json與metadata-identity.json獨立，不覆蓋rawmanifest。最新session看privatehandoff，勿再啟動原USraw下載與metadata搶鎖；不要因314日完成就說已可寄。US歷史身分研究見025/us-history-metadata.md。

轉板補史工具已完成：tw_history_supplement.build_supplement_plan／collect_after_primary、collector v2 price-only，42新cases／完整2066 Python＋16 JS／check／migration／build通過，獨立review無High／Medium。私有history-supplement-plan.json保留106候選／212請求，query2025-07-01起但不改掛牌日。CLI見025quickstart，持原price lock等待完整後自動續抓；重啟前先確認queue session與鎖。原price未完成時不要直接呼叫child collect造成同來源併發。實際補史與合併／IPO核對仍未完成；下一步不用重做這個工具。

最新覆蓋：來源離線audit、schema3與精確factor已完成154新測試；完整2024 Python＋16 JS／check／migration／build通過。實際股本事件尚未完整核對，Gmail仍未寄。共用read_cached_response免key離線驗原始bytes；US adapter與TW audit可在worker跑時安全讀cache。輸出在ignored verification-request-20261113/us-plan.json、tw-audit.json。API見025contracts；schema3不啟用舊notifications。

本輪額度已恢復為primary2%used／weekly0%used、free reset2次；本輪未呼叫consume，沒有再消耗。後續查當時真實usage，不能沿用下方舊週99%／待同意紀錄。三個上一輪exec session已消失，已按相同CLI續傳；當前IDs只記ignored credential-handoff-status。原始cache保留且resume先驗SHA／URL，未重抓。manifest是進度權威，不能假定本機背景程序跨平台回合／休眠／重啟仍活著。

下個必要單位：TW轉板補史。1986候選中106筆掛牌日在335日窗口內，master可能是venue admission而非真正IPO。原v1計畫從max(calendar0,listed_on)取價，不能據此把轉板老股票當新股計部分PR。保留v1／runningjob identity不變；設計版本化補史plan，對這106筆從calendar0查，完成primary Fugle後再同帳號限速續抓，不併發繞限。仍需原始IPO／轉板證據決定短史，不能把query_from假裝listed_on。US缺價metadata／改名／停牌同樣待核。已知原始價格缺漏會阻擋整池PR，不可為了寄信縮池。

優先接續實際下載與資料核對，不再等待key、帳號或Mac解鎖。Fugle／Massive免費連線已驗；keys已私存data/local/market-data-credentials/keys.json（0600），不得輸出、提交或回讀聊天。本人收件與TAIEX／QQQ已確認，寄信授權有效，尚未寄送。成本原則免費優先，付費須先明示缺口、費用並取得同意。

共用IO已抽離至market_data/acquisition_io.py，明確RawClient／cache_response等publicAPI；來源限定Massive／Fugle／匿名FinMind，防跨來源送key，保留cache續傳相容。最新整體1860 Python＋16 JS／check／migration／build通過（新增84個IO測試），來源worker的caller另負責job lock。助理已推薦維持原價格口徑，未改成含息。

最新台股worker：market_data/tw_verification_fetch.py，10新測試、完整1870 Python＋16 JS全檢通過，已完成真實3段prices／1次dividends有界驗證。台股prices共3914請求、dividends共1986請求已續傳啟動；目錄分別data/local/tw-prices-20261113-v1與tw-dividends-20261113-v1。source plan在tw-verification-source-20261113-v1/plan.json。匿名FinMind12.5秒以上，不讀任何key、完整record-date歷史無end_date；估約6.9小時另需重試。各manifest是唯一當下進度；命令見025quickstart，先確認程序與鎖。缺漏404保留未知、不要排除股票或稱新股。調整引擎／排名／真實附件未完成，仍不能寄出。

美股reference10頁8783列已核對無重複／venue錯配，CS5293＋ADRC379=5672候選（含common型REIT但未分標）；不是12598單日全部金融商品。下一步在完整歷史取得後核對IPO／改名／停牌／缺日，不能偷偷縮池。台股完整ledger完成後先區分cash／stock股利、par／reduction／split，保留原cash-price convention。已查到6949 2026-09-07 par事件，早期缺該筆的觀察不要延用。

最近共享週額度99%used（primary67%used），普通使用仍可用但不足以安全啟動調整引擎完整單位。有3次免費reset；mcp__codex_app__consume_usage_reset規定每次明確確認，已透過私有提問詢問是否用1次，尚未收到答覆／未執行。若本人同意，先用UUID idempotencyKey兌換一次再查額度；不確定結果只重用同一key，不另扣一次。保留三個worker，勿為等額度殺掉或重抓。沒有付款、寄信或假稱完成。

- 已驗美股工具：market_data/us_verification_fetch.py，153新測試；完整1776 Python＋16 JS、Django／migration／build通過，獨立review無HIGH／MEDIUM。按XNAS／XNYS／XASE完整分頁＋314日，2025-08-15至2026-11-12；cache保留原始bytes/base64、SHA256、請求URL與取得時間，0600。原始下載完成仍full_market_verified=false，不能冒稱清單已可寄。
- 當前美股目錄data/local/us-verification-20261112-v1，讀manifest.json看實際進度；執行session／私有狀態看data/local/verification-request-20261113/credential-handoff-status.json。先核對現有程序／鎖，再依025quickstart相同CLI續傳，不啟動重複下載、不重跑或刪除已驗cache。這是本機程序，不保證Mac睡眠／重啟自動繼續。
- 真實有界取樣data/local/free-provider-probe-20261113-v1：6個200，包括美股12598筆／QQQ與Fugle上市櫃原始清單。台股另data/local/tw-verification-source-20261113-v1：TIB31、官方masters1099+897、335交易日與335日TAIEX完全吻合，最新2026-11-13；剔除FinMind明示TDR分類交集10後普通股候選1986，5個masters ID不在Fugle預設清單，需核對停牌等原因，保留不刪。
- 下一步需分類／全母體對帳、上市日／改名映射／缺日處理及正確價格口徑。Fugle還原價含現金股利，原spec則只調整股本事件；不能悄換benchmark或把還原價說成split-only。免費FinMind股利／減資可逐股查，無data_id批次需付費；par/split全表仍有覆蓋疑點。一般還原價先驗證與保留原口徑繼續查事件的選擇正在私有對話詢問，沒有答覆就維持原規格；不影響US原始下載。
- 既有verification.py／Excel renderer已驗，見025contracts／quickstart。模板與合成XLSX不是交付。最終仍需真實全股票輸出、原生filter／視覺／完整性驗收，再由已連線Gmail寄本人；不要寄樣本或狀態信充數。T006b／c、T007尚未完成。
- 上次資源primary35%used／weekly93%used、ordinary allowed true，未動reset／購買；每階段重查共享額度。新的意味明確進度要先Git提交，主分支／commit用git log核對，不將階段提交當作停止理由。

以下是025早期準備時的歷史狀態；以本節最新接續點為準。

## 025早期準備紀錄

最新使用者目標是完整台美股可篩選清單，先查額度，再寄本人Gmail；不要接續舊LINE ledger工作。025 spec／純欄位計算／Excel renderer準備已完成，T006/T007真實來源與寄送仍未完成。主分支與最後commit用git log確認，勿把階段準備當任務交付。

最新成本決定：免費優先，免費無法滿足完整性、正確性與使用授權才評估付費；先指出具體缺口、費用與訂閱條件，購買前取得本人同意。不是付費概括授權，不再重問免費／付費偏好。帳號接通與價格口徑仍需驗證，尚未寄送。

- 收件人已由本人確認、基準確定TAIEX／QQQ；private input在忽略的data/local/verification-request-20261113/delivery.json（0600），勿輸出或提交。使用者目前無行情帳號，最新回覆要求其他免費來源、詢問Yahoo；不再等待原本試用／付費路線問題。沒有授權購買或建立外部帳號，不需要再問本人信箱／基準。
- 最新推薦台股Fugle Basic免費會員＋美股Massive Basic免費會員，FinMind免費作台股備援；證據、限制及操作見docs/integrations/free-market-data-comparison.md與verification-data-setup.md。兩者需key但無需先付費；Fugle歷史60/min、區間小於一年，約2000股兩段理論67分鐘以上；Massive約314價量請求+metadata，預估1h以上。完整母體與調整口徑尚未實取驗證，不承諾註冊即正確。Yahoo官方CSV需Gold、yfinance非官方且自動存取條款有限制，未安裝／繞過或全量下載。FinLab7天試用與FinMindBacker699只保留比較，不再當預設。
- 核對價格口徑很重要：002工程定義不含現金股利再投入；Fugle／FinLab／FinMind還原價包含除息，不能未驗就與已選TAIEX價格指數混用。Fugle免費不含股務事件API，不能直接拿原價忽略股本事件；Yahoo auto_adjust=False的Close本身已拆股調整，與AdjClose不同。付款不保證口徑正確。若改總報酬benchmark，需明示並由使用者選，不能偷偷換指數。
- source完整性仍未驗：官方TW masters probe1099+897是issuer含TDR，不等普通股精確數；US不可拿SP500/NDX當全部。現有真實cache仍7股至2026-11-11，research-column-smoke.json只是本機驗算法，不可寄成fullmarket。
- verification.py四個public APIs見025contracts／quickstart，strict獨立MA、existingPR、63-anchor/252含當日窗口（最少314dates）、positivewitness+unknown／False須全63valid；pure output永遠declared_snapshot_universe且保留is_demo。60新Python tests、600獨立random oracle、完整1623 Python＋16 JavaScript通過。
- scripts/verification-workbook/render.mjs＋model.mjs用bundled @oai/artifact-tool；node_modules symlink本機已建立並被忽略，不能提交。loader可取Node24.22.1/lib路徑，projectCI純JS用固定24.22.3。合成測試XLSX在data/local/verification-workbook-test/outputs/025/verification-test.xlsx，兩表18欄、autoFilter、freeze2cols/6rows、typed dates，已實際render＋view_image＋XML驗證。不是使用者成果，不寄送或在final當真實清單提供。原生Excel點擊未驗；renderer不在CI需artifactbundle，7個puremodeltests已自動納入check.sh。
- Gmail已連線、get_profile已核對本人email；實際寄送已授權，完整來源／附件核對後可直接send，不需再例行核准。沒有寄送／草稿，沒有資料帳號／付費／reset。免費來源研究前resource顯示primary剩39%／weekly剩15%、ordinary allowed true（帳號共享）；下階段用mcp__codex_app__get_usage_limits讀當時真實值，不沿用舊『quota不可讀』說法。
- 目前唯一外部前置是資料帳號與來源口徑／全市場對帳；等待這項具體輸入，不是等例行『繼續』。沒有可假稱已寄出的真實全量附件。

以下保留歷史LINE恢復記錄供之後使用（目前非優先）。

# 開發恢復點（2026-11-13）

本輪最後完整單位024已驗證，先讀本文件與development-status，勿重做環境／下載／帳號。main最新提交用git log確認；檢查git status後建立短期feat分支。使用者已授權持續開發與Git，沒有例行確認待問；下一單位需完整資源預估。當前長上下文餘裕不足以安全完成整個ledger migration／backfill／競態與時序整合，已保留完整驗證及恢復資料，不能把該未做工作標完成。

已可用：LINE私人管理網頁／7個v1 API、一次性碼hash／TTL／限流、signed binding callback、本人密碼再次確認／durable失敗限制、DM與group actor證據、手動撤銷。callback仍只呼叫receive_line_binding_webhook；未配置真實channel、HTTPS／遠端Git、沒有發送。帳號指南docs/integrations/line-setup.md已依使用者『尚未建立』準備。

純API：integrations.line的verify_line_events會一次驗簽／strict parse整個mixed typed tuple，跨binding/lifecycle同ID拒絕；兩個舊subset API相容。LineLifecycleEvent支援user unfollow與group leave，保留active/standby／發生timestamp，無actor、room忽略、無clock／DB副作用。尚未接失效撤銷。

下一工作建議先完整設計與審查（以下為工程接續方向，未實作）：

1. 統一持久(bot,event_id) namespace／canonical fingerprint，讓binding與lifecycle無法各自接受同ID；規劃舊LineLinkReceipt遷移／backfill及corrupt資料處置。不要兩個獨立交易依次parse／寫入；typed tuple先完整驗完再同一atomic batch。
2. 以LINE發生時間處理延遲／亂序，研究binding receipt的event_timestamp_ms作activation證據。不能直接用arrival或server verified_at猜provider先後，也不解析opaque ID推順序。同ms歧義、重綁前後與已見失效再confirm均須明示fail-closed規則與tests。
3. leave無移除者actor，要依同bot/group target處理全部相關連結；unfollow依已驗身份與既有撤銷生命週期設計。follow/join不自動恢復會員收件授權。尚無真實LINE lifecycle或reachability驗收。
4. 決定owner鎖→intent／identity／connection／event鎖序，測跨owner共群、同event競爭、全批rollback／cancel／revoke／confirm、升級前receipt及inactive會員；SQLite已用真競爭gate，不稱PG／多process通過。
5. 只有上述準備完成才將mixed receiver接現有callback，維持唯一CSRF豁免與raw bounded read，固定JSON／status、沒有投遞。仍需商用行情／日曆／owner／provider就緒政策後才能發送。

目前5個LINE ORM models位於line_models.py：Identity／Intent／Receipt／Connection／ReauthGuard；0003與0004已套用本機DB。024只加Django sensitive_variables()於create／receive，確保DEBUG=False unexpected DB error report不含raw nonce／body／signature／secret。pure module仍標準庫。

已驗：1563 Python＋9前端、check／migration drift／sdist／wheel、8765真實HTTP；021單一pytest自動跑15次file SQLite forced races。最新scope證據見024validation。研究真實資料仍固定2026-11-11、11回應5029列，沒有新增下載／正式全市場或授權。Work瀏覽器控制停用，未視覺／手機驗收。

本機http://127.0.0.1:8765/，LINE頁/connections/line/；工具session53156，停止前核對自己的程序，若已消失先查lsof，不殺陌生PID。重啟用.venv/bin/python -m daily_stock_report.webapp.manage runserver 127.0.0.1:8765 --noreload。帳密只在忽略的data/local/web-development/local-test-accounts.json，勿輸出或提交。

完整檢查：UV_CACHE_DIR=/private/tmp/daily-stock-report-uv-cache UV_PYTHON_INSTALL_DIR=/Users/randychen/randy_project/daily_stock_report/.local-python sh scripts/check.sh。獨立HTTP需新空STOCK_REPORT_STATE_DIR與8766，sh scripts/check_web_http.sh，會unset真實LINE env並自動清理自身程序。Git staging用明確paths，務必檢查cached diff結果成功才commit／merge。
