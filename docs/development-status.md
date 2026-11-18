# 開發接續索引

`2026-11-17` 最新操作規則：**正式重構前必須先說明方案並取得使用者明確同意**。既有重構分支（程式基線 `48ac4ec`）保留待審，未合主線/推送/部署；以下完成與測試紀錄不代表重構已獲批准，詳見最新交接。

**2026-11-18 16:26+08 方案 A 已上線且 T014 雲端 364 檔 TW ETF 離線恢復完成**：`main`（含程式 `9075056` 與文件至 `b3d855f`）已推送 `origin/main`、GitHub CI `44252194670` 通過、Railway `7f43d7ef` `SUCCESS`。在 Railway `.daily.lock` 下完成 `/data/local/tw-extras-20261113-v1` 的 1,479 筆 ownership 對齊並執行離線重建（`run_daily_update(..., refresh=False, send=False)`），原子發布新 bundle `daily-tw-2026-11-17-us-2026-11-16-88e0a8639ba38b2ebbc7`（`PRAGMA quick_check=ok`）：**364 檔台股 ETF 全數恢復**（`tw_stocks=2724`、`us_stocks=12201`）、`0050` 回復 **337 根**（`2025-07-01`–`2026-11-17`）、原缺 4 檔（`00625K` 68、`00707R` 125、`00870B` 305、`00986B` 222）均已補齊，`/healthz/` 200 OK，短期 SSH 金鑰已撤銷。待觀察 `17:30+08` 下輪實盤自動排程。

**2026-11-18 14:18+08 接手完成方案 A 與 TW ETF 歷史防線（T015）**：查證 Railway 網路／DNS 日誌確認早上 `08:30`（美東冬令 `19:30 EST`）因早於 Massive 免費方案日K開放時間遭拒而連帶阻斷台股。Antigravity 接手 Codex 未完成工作並於本機 `main`（程式 commit `9075056`）實作：**方案 A**（美東 `20:15` EOD 開放門檻 `latest_available_us_session`、美股被拒／不可用時保留有效舊來源與部分快取並續跑台股）、安全失敗碼（`provider_unavailable`/`provider_rejected`/`provider_invalid_payload`/`tw_history_incomplete`）與 `held_history_regression` 排程投影、`cloud_runtime` 自動修補不完整 `tw_extras_dir` 及跳過未完成 `US-*` 目錄、移除 `first_bar` 推定上市日、`_history_regressed` 發布防線。`sh scripts/check.sh`（**2,487 Python＋37 JS＋Django/migration checks＋`uv build`**）與 `sh scripts/check_web_http.sh`（**43 HTTP smoke**）皆全過。

**2026-11-18 00:20+08 資料稽核重大發現，尚未修復**：0050本機336根／Railway只2根，全部364TW ETF共107,434根既有歷史未載入（360檔剩1～2根，4檔整檔不見）。錯選較新但只有興櫃歷史的TW-EXTRAS目錄、first_bar推listed_on掩缺口；雲端舊0050歷史仍在且payload hash與本機一致。兩邊各14921標的全掃描、SQLite正常，TW其餘2360檔共同期價量相同；其餘基底缺日／身份／metadata仍有待分類項。[全市場報告](data-quality/2026-11-18-market-data-audit.md)與T013完成；T014離線恢復／T015歷史覆蓋與發布回退防線未做。沒有行情寫入／下載／建包／部署，正式aa04479不變，2471Python＋37JS基線維持。本次資料漏載表示下方ready／published_local只能證明執行與發布，**不能再當ETF歷史完整驗收**。

**2026-11-17 22:35+08 程式預防修補已上線**：main／正式程式 **aa04479**，CI success、Railway **629bdf3c SUCCESS**；cloud-only受限owner/權限修復、metadata/implicit companion檢查、readonly preflight、安全busy skip與可追蹤且單輪錯誤不中斷的scheduler完成。本機 **2471 Python＋37 JS＋Django/migration/build**與HTTP43通過，最終SHA遠端workflow同樣成功。線上startup preparation/preflight ready、repair0、waiting至11/18 08:30+08，無開機行情下載；healthz200、login GET200/build_ref吻合。未改篩選／排程時點／待審重構；下次slot完整成功仍待觀察，下方18:26是先前手動雲端資料修復基線。

最新交接請先看 [development-handoff.md](development-handoff.md) 置頂。**`2026-11-17 18:26+08`：雲端匯入owner／US12 metadata依賴與指標／隱式ETF companion修復完成；完整取得新行情後離線建包，於18:23:22 `complete/finished/published_local`。已實測active bundle及overview：台股11/17、2719檔；美股11/16、12201檔；public HTTPS healthz200。** 17:30排程有觸發、因既有daily lock未開第二個下載；次日08:30完整自動成功仍待觀察。所有worker/watcher已結束、短期key已撤銷，無暫停部署需要。部署 `4debd9dd`（`c930723`）與app／安全loader均未改。

程式功能基線 commit `483c689`（接續 `2acd8a4`）已完成台美股跨市場共用篩選條件／草稿（`ScreenerPreset.market` 支援 `ALL` 與遷移 `0007_alter_screenerpreset_market`）、看盤窄版左軸與圖內量能標示，以及三段式標籤／族群藥丸密度切換（`收起`／`重點`／`全開`），既有驗證 **2,390 Python＋37 JS＋43 HTTP checks** 與 GitHub Actions／Railway 自動部署紀錄維持，本輪未重跑。新bundle已為TW11/17／US11/16。其餘 [安全稽核](security/cicd-key-audit-2026-11-17.md) 後續強化項、本人 `/password/change/` 改密刪 bootstrap 變數、下一輪完整自動完成觀察，以及正式全市場 PR（最新TW `2,719`／US `12,201`，仍 `blocked_incomplete`／樣本、非完整市場認證）列為待辦。詳細對話見 [conversation-log.md](conversation-log.md)。

以下為 2026-11-13 以前各編號基線摘要（歷史保留）：

## 已驗證基線

- 003：離線主RS、部分期間共同排名、SMA、RS線及coverage gate。
- 004：固定11份FinMind真實回應共5,029列，TW4股／US3股及基準，原始來源與指紋、匯入、研究schema2。
- 005：日Low的可配置兩低點與模糊窗口，strict-swing-v2；真正已知新股可排除低點比較，仍保留部分RS。
- 006：同快照交集預覽，保留原排名、逐條件診斷、市場未定及個股未知。
- 007：Django成員登入／修改密碼，設定預覽／單次確認保存／版本衝突，跨成員唯讀，後端owner與active檢查；預設合成資料。
- 008：固定版本／最小權限CI流程定義，獨立demo HTTP煙霧與自動清理；本機通過，遠端未配置或執行。
- 009：上下同步日K線、受保護資料API、可選基準、缺日留空與同源OHLC；瀏覽器視覺未驗收。
- 010：已確認版本的清單更新、不可覆寫的執行紀錄、同日去重、成員唯讀歷史及一次批次CLI。
- 011：三通知共用完整報表、無目的地格式與登入唯讀預覽，未實際投遞。
- 012：純投遞資料就緒與安全retry／verify政策，未接worker；獨立審查後補強報表來源／RS／日期拒絕。
- 013：六個會員唯讀v1 JSON API，HTML／JSON共用同版狀態與report服務；未交付原生App或寫入API。
- 014：Notion每日頁面／完整股票表格的目的地無關計畫與預覽，結構化Report；未連接實際母頁或投遞。
- 015：owner-only JSON預覽／確認／run，session＋CSRF、嚴格JSON與安全錯誤、共用serializer及app版本metadata。
- 016：LINE原bytes簽章／嚴格JSON／私訊與群組精確綁定事件純驗證，尚無公開webhook或connection啟用。
- 017：私有一次性LINE intent／hash／TTL／限流、owner查詢取消、待確認候選與持久receipt；group比對已驗個人actor，不啟用identity。
- 018：本人現行密碼確認／撤銷、持久五次失敗鎖定、receipt重查、私人connection、個人撤銷連帶群組；尚未HTTP流程。
- 019：LINE私人管理網頁／一次性指令／密碼確認撤銷，以及唯一CSRF豁免的rawsigned callback端點；尚未公開部署或真實LINE驗收。
- 020：7個私人LINE v1 API，session＋CSRF、一次性ticket與遮蔽DTO、JSON／分頁共用helper；非原生App。
- 021：真實file SQLite／獨立thread強制競爭15次的自動pytest gate，單一啟用／counter／receipt與清理。
- 022：unfollow(user)／leave(group) immutable純驗證，保留時序與mode，未接DB／HTTP撤銷。
- 023：mixed typed evidence一次驗簽／parse，跨binding/lifecycle同ID整批拒絕；未接持久ledger。
- 024：修復DEBUG=False LINE service error reporter敏感locals，兩個真實Reporter回歸；不代表public500已洩漏。
- Python3.14.10，uv鎖檔；1563 Python全回歸＋9前端通過；sdist／wheel通過；各版安裝／HTTP與研究驗證範圍見對應validation。提交／分支以`git log --oneline -8`及`git status --short --branch`確認。

## 不必重做的操作

```sh
uv run --locked stock-report demo
uv run --locked stock-report market-import data/local/finmind-pilot-20261111
uv run --locked stock-report screen data/local/research-output-20261111/snapshot.json
sh scripts/check.sh
```

006組合API範例見[quickstart](../specs/006-combined-screening-preview/quickstart.md)；005研究命令見[quickstart](../specs/005-swing-low-core/quickstart.md)。
真實原始資料及各版結果均在忽略的`data/local/`，不進Git。研究資料截止2026-11-11，不能當成當日已更新；來源調整及授權未正式核實。

## 下一個工作單位

設定保存／預覽確認與後端權限已在007交付：已登入者可讀其他人的設定／清單，只有本人可修改，不加管理員例外或公開匿名存取。憑證與共享設定分離。網頁已有可操作入口，自動檢查流程已定義並本機驗證；圖表程式與資料介面已實作，清單更新／執行紀錄已可操作，三通知共用報表預覽已交付，投遞檢查與重試純政策已交付，會員唯讀API已交付，Notion每日頁面／完整表格預覽已交付，JSON設定寫入API已交付；真實LINE雙目的地驗收、外部投遞與Android仍待做；正式部署需指定遠端與hosting，不自行發佈。
正式母體、企業事件與授權、圖表視覺驗收、Gmail／Notion／LINE、測試／正式環境CI/CD及手機試用仍待完成。不得把本機研究或套件測試當成這些成果。
低點數值仍需由使用者在預覽中明示／確認，沒有自動保存成正式策略；取最低／最近／較早是明示研究選點設計。
無遠端Git，local commits不是異地備份；不自行發佈或猜測遠端目的地。

本機網頁http://127.0.0.1:8765/運行中；操作、測試帳號位置及重啟命令見[007quickstart](../specs/007-member-settings-web/quickstart.md)。Work瀏覽器控制停用，只宣稱HTTP與模板／資安測試，不宣稱視覺驗證。

CI本機復現及遠端邊界見[008quickstart](../specs/008-continuous-checks/quickstart.md)。遠端網址非阻塞詢問中，未自行建立／發布；不等待例行繼續指令。

009操作見[quickstart](../specs/009-synchronized-candles/quickstart.md)，Node只作開發驗證，runtime在.local-tools被忽略。當前8765工具session53156；停止／重啟前核對本次程序，避免影響其他工作。

010操作與版本／日期邊界見[quickstart](../specs/010-saved-screening-runs/quickstart.md)。資料仍固定到2026-11-11，手動／批次更新不會自動下載新行情。

011預覽見[quickstart](../specs/011-notification-report-previews/quickstart.md)。Notion已確認每日新頁面內含完整股票表格，LINE第一版私訊與群組都要；尚未提供實際收件目的地，純預覽不會投遞。

012純政策見[quickstart](../specs/012-delivery-readiness-policy/quickstart.md)。不能將data_ready或provider accepted當已收到通知。外部目的地／日曆／連結與worker仍待接。

013會員API見[quickstart](../specs/013-member-read-api/quickstart.md)。操作與結果共用服務，仍只提供同源session讀取。Notion與LINE形式已記錄於[決策](decisions/2026-11-12-notification-destinations.md)。

014每日Notion頁面見[quickstart](../specs/014-notion-daily-page-plan/quickstart.md)。只準備內容／完整表格與分批計畫，不假造遠端id、不實際寫入。

015寫入API見[quickstart](../specs/015-member-write-api/quickstart.md)，所有寫入走現有owner／active／CAS服務；私人preview僅owner。讀取／寫入皆本機可驗，沒有因此完成手機App／正式行情／外部通知。

016純LINE驗證見[quickstart](../specs/016-line-webhook-verification/quickstart.md)。私有intent與持久去重已在017交付，不將驗簽當member授權；仍無外部通知或公開部署。

LINE帳號狀態已確認尚未建立；[設定指南](integrations/line-setup.md)可先準備測試帳號／頻道，真正callback URL待部署與私有綁定確認流程完成。

017操作見[quickstart](../specs/017-private-line-link-intents/quickstart.md)。candidate本人確認服務已在018交付；LINE callback尚未公開部署或真實驗收。0003已套用本機DB，HTTP基線再驗通過。

018服務見[quickstart](../specs/018-line-confirmation-core/quickstart.md)。0004已套用，錯誤計數durable，不能放在caller atomic裡。HTTP／UI已在019接入。

019操作見[quickstart](../specs/019-line-management-web/quickstart.md)，本機可登入開啟/connections/line/，目前依尚無帳號顯示未配置，不能當真實LINE已接通。callback path已有，外部HTTPS仍待部署。私人v1 API已於020接入。

020 API與helper見[quickstart](../specs/020-private-line-api/quickstart.md)，1404 Python＋9前端與兩套HTTP通過。下一單位LINE unfollow／leave lifecycle，避免未來發送忽略失效狀態；實際channel／HTTPS仍未配置。

021操作見[quickstart](../specs/021-line-sqlite-concurrency/quickstart.md)，check.sh會自動執行，不需外部服務／真實帳號。下一單位仍為LINE lifecycle，先核官方unfollow／leave與時序規則。

022純API與後續邊界見[quickstart](../specs/022-line-lifecycle-verification/quickstart.md)。下一步mixed signed batch／統一持久event ledger與舊binding receipt遷移，再定義亂序與重新綁定規則後接atomic撤銷。現有callback仍正常binding-only，未稱失效自動處理完成。

023整批API見[quickstart](../specs/023-line-mixed-evidence/quickstart.md)。service錯誤診斷敏感locals已於024修正；公共HTTP500洩漏未被證實。

024證據見[validation](../specs/024-line-diagnostic-redaction/validation.md)。下一單位ledger／遷移／亂序接收恢復步驟與資源邊界見[恢復點](development-handoff.md)，沒有例行使用者確認待問。

目前使用者優先工作已改為[025全市場Gmail驗證](../specs/025-full-market-verification/spec.md)，先於LINE ledger。純計算已60新測試、附件工具已合成驗證；本人收件與TAIEX／QQQ已確認（地址只在忽略私有檔）。Fugle／Massive免費API已由本人提供的key接通，沒有付款，不再等待帳號。

025另完成有界314日曆／固定origin／私有指紋cache／限速與續傳取得，153新測試、完整1776 Python＋16 JavaScript／check／migration／build通過，獨立review無HIGH／MEDIUM。美股實際下載中，台股已有335日TAIEX與日曆對帳及完整公司母體候選，但股票分類、停牌與價格口徑仍待驗；T006/T007仍未完成，尚未寄送。不將內部測試XLSX或raw_acquisition_complete當成使用者完整清單。
# 最新025進度（2026-11-13）

最新覆蓋：2190 Python＋18 JS完整檢查通過；美股314日原始取得完成，metadata限速續傳。schema4與US materializer已在5672全候選上實際試算，1130筆來源／上市歷史待核使PR整池暫停，均線與RS線獨立保留已知結果。台股原價／股利及106檔轉板補史尚未完成，未寄Gmail；私有試算JSON不是全市場驗證附件。最新恢復入口以development-handoff頂端為準。

全市場驗證仍在進行，尚未寄Gmail。新增離線US／TW來源稽核、schema3觀測窗口、精確股本調整calculator；154新測試，完整2024 Python＋16 JS／Django／migration／build通過。每檔候選保留缺漏原因，不把首次報價／轉板日當新IPO、不用roundedreference猜拆股比例。現金減資／現增等政策與真實事件對帳尚未完成，calculator存在不代表實際調整價已可用。三個免費下載已由原cache續傳，最新進度看manifest；下一步TW106筆近期掛牌候選需轉板補史。接續細節見development-handoff與025contracts。
