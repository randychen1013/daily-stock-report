# Latest Relay Handoff（所有 Agent 開工必讀此置頂區）

- **Updated at**: `2026-11-16T23:06+08:00`
- **Last Agent**: `Antigravity`（詳細對話紀錄見 [conversation-log.md](conversation-log.md) 最上方）
- **Branch / Latest Commits**: `main`（接續 `911df5c`，本輪完成網站新增 3 項 Minervini 趨勢模板篩選條件並重建實盤 Web Bundle；請以 `git log -n 5 --oneline` 查最新 commit）
- **Completed in Latest Phase（網站新增 3 項趨勢模板篩選條件 ＋ 指標升級 `daily-technical-v2`）**：
  - **規格與測試**：更新 [screener-filter-catalog.md](egm/screener-filter-catalog.md)、[spec.md](../specs/026-daily-screener-website/spec.md)、[requirements-summary.md](requirements-summary.md)；新增 [test_technical_indicators.py](../tests/test_technical_indicators.py)（2 comprehensive tests）、[chart_model.test.mjs](../tests/chart_model.test.mjs)（JS filter test）及 [test_screener_web.py](../tests/test_screener_web.py) 端到端 `/screener/data/` 檢核。
  - **精確技術指標與不造假實作（[technical_indicators.py](../src/daily_stock_report/technical_indicators.py)）**：
    - `sma200_rising_1m`／`sma200_change_1m`：檢核連續 220 個有效收盤交易日（21 期 `SMA200` 嚴格遞增、任何一日走平或下跌為 `False`、不足或有缺日維持 `None`）。
    - `above_52w_low_25pct`／`pct_above_52w_low`（`close >= 1.25 * low_52w`）與 `within_52w_high_25pct`／`pct_below_52w_high`（`close >= 0.75 * high_52w`）：於 252 個交易日內採還原盤中高低價（精確 `Fraction` 等比例隨拆股還原；缺 OHLC 維持 `None` 絕不從收盤價造假），升級版本為 `daily-technical-v2`。
  - **網站互動控制與標籤（[screener.mjs](../src/daily_stock_report/webapp/static/webapp/screener.mjs)）**：篩選抽屜納入 3 項布林下拉（「是／否／資料不足」）與 3 項對應數值範圍（可自行微調％門檻），標的上方資訊列亦同步顯示狀態與百分比讀數。
- **Untracked Local State（`data/local/`，已即時更新完畢）**：
  - 已執行 `sh scripts/run_daily_verification.sh --no-refresh` 重建 [daily-web-bundle.sqlite3](../data/local/outputs/daily-web-bundle.sqlite3)（`indicator_version: daily-technical-v2`, `status: complete`, `delivery_mode: web_only`）：
    - **台股 TW `2026-11-16`（2,723 檔）**：`sma200_rising_1m` True `713`、`above_52w_low_25pct` True `685`、`within_52w_high_25pct` True `659`、三條件同時符合 **`188`** 檔（如 `2330`：`+3.58%` / `+61.09%` / `-14.48%`）。
    - **美股 US `2026-11-13`（12,197 檔）**：`sma200_rising_1m` True `3,322`、`above_52w_low_25pct` True `3,161`、`within_52w_high_25pct` True `5,850`、三條件同時符合 **`1,467`** 檔。
- **Verified Checks（於最終程式／測試編輯後實測）**：
  - `.venv/bin/pytest -q`：**`2378 passed in 40.98s`**；`sh scripts/check_frontend.sh`：**`33 passed, 0 failed`**；`check_web_http.sh`：**41 checks passed**；Django `check`／`makemigrations --check` 零異常；實盤 `run_daily_verification.sh --no-refresh` 完成發佈並驗證 SQLite `stock_details` 統計。
- **Pending / Next Tasks**：
  - 雲端免 Mac 上線仍待使用者安裝 Railway 插件並登入（或指定其他 VPS／網域），依照 [cloud-deployment.md](integrations/cloud-deployment.md) 掛 `/data` 即可 24 小時手機存取。
  - 併發警告：不可兩代理／兩排程同時啟動 Fugle／Massive 下載或修改同一本地快取。

---

## 歷史接續紀錄（以下為前版歸檔）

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
