# 025準備單位驗證

2026-11-13：tests/test_verification.py先missingmodule RED，後60個synthetic案例通過。完整scripts/check.sh 1623 Python＋9前端通過，Django check零問題、migration無漂移、sdist／wheel成功。

涵蓋exact MA獨立窗口／tie／缺價／sub-float差異、251/252/313/314/315日期邊界、63-anchor首尾、today非高但先前高、已知positive搭未知／無positive未知、benchmark與上市／觀測起點、100+列保留／IPO／REIT與ADR／ETF index排除、PR與舊score/rank一致／ties／stock gap阻擋全池／市場獨立／舊RSonly缺價不影響PR、frozen／不修改snapshot、explicit JSON／exactweights／ISO／scope。既有協作代理只讀無高／中問題，另600組deterministic隨機案例與獨立brute-force252窗口oracle一致；600不算pytest案例。

既有FinMind研究7股另作本機整合煙霧：驗loader→新export，仍明示declared scope與unverified價格，沒有新全市場下載／寄送。真實資料來源及口徑對帳T006、真實XLSX與GmailT007未完成，不將純計算或研究列稱實際交付。

本單位無HTTP／DB／UI變更，沿用024 HTTP基線，不重跑無關HTTP。XLSX呈現若接續完成，另記錄render／XML篩選結構證據；瀏覽器控制仍停用，沒有手機或圖表視覺驗收。

附件renderer準備：先missing model.mjs Node RED，後7個JS model tests GREEN（count／typed date／unknown非false／201列保留／formula literal／NaN與日期／exact旗標／demo與幣別）。使用bundled Node24.22.1及artifact-tool建立唯一合成測試XLSX，兩工作表均render並實際view_image檢視，字形／欄名／數值／未知與TWD/USD標示可讀，無clipping。輸出ZIP XML驗兩個table各18欄、ref及autoFilter A6:R10、pane xSplit2/ySplit6/C7，兩表各4股票完整；不是native Excel點擊驗收。合成檔保存在忽略的data/local，不作使用者交付。

新增renderer／model語法與7個model tests至check_frontend.sh；最後完整檢查1623 Python＋16 JavaScript／Django／migration／build通過。bundled artifact renderer不在CI自動跑，native filter結構與渲染為本機驗證；一般CI只跑無外部依賴的model tests。T006/T007真實全量資料／附件／寄送仍未完成。

## 免費來源接通與可續傳美股取得

真實6個API讀取均200：Fugle TSE1507／OTC1406筆原始代碼、2330／6488／IX0001各2026-11-12一筆行情，Massive該日12598筆原始行情含QQQ且adjusted=true。這些含非普通股，不當成股票母體計數。另取得TIB31筆、官方上市1099／上櫃897 issuer、FinMind335個交易日，與Fugle335日TAIEX日期集合完全相同、無重複、最新2026-11-13。FinMind明示存託憑證分類與masters交集有10個代碼，初步普通股候選1986；5個master ID不在Fugle預設清單，需查停牌等原因，不能直接刪掉。

先由獨立代理完成helper missingmodule RED（143參數案例），root另完成acquire缺函式 RED（10個續傳／安全情境）；實作後153新測試GREEN。涵蓋原始bytes與指紋、跨來源分頁拒絕、每次12.5秒、有限重試、401不重試、私有檔案、key反射不落檔、損壞／不同請求cache拒絕、來源失敗後保留已完成部分並續傳。另一輪read-only review未發現HIGH／MEDIUM啟動阻礙；不代表跨頁完整母體／上市日已驗。真實12598筆grouped response另以新validator通過。

完整scripts/check.sh：1776 Python、16 JavaScript通過；Django0問題、migration無漂移、sdist／wheel成功。無新增HTTP／DB／手機UI，不宣稱這些新增驗收。美股下載已啟動，當下進度以忽略目錄manifest.json為準；其raw_acquisition_complete不等T006／T007完成，沒有發信。

共用IO抽離：新module先RED，84新案例GREEN，舊153個美股案例仍全通過；三來源origin／auth／匿名隔離、provider rate狀態、未授權轉址、safe status_code及cache相容均驗。獨立review無HIGH／MEDIUM。另實測免費ParValueChange目前23筆，已含6949 2026-09-07事件，修正早期樣本「缺該筆」觀察；這仍不是整體完整性證明。2540 2025-09-30的Result前價79.5、參考56.07，Dividend另有cash1、stock4元，證明必須分開讀cash與stock資訊，不能把完整還原因子當作純股本因子。

抽離後完整scripts/check.sh再次通過：1860 Python、16 JavaScript，Django0問題、migration無漂移、sdist／wheel成功。美股已啟動的程序載入舊版本仍繼續執行；新版續傳保留原cache及legacy Massive rate相容，沒有因此重啟重抓。

台股收集module先missingmodule RED，10新案例GREEN，涵蓋300日段／原價明示、股利完整record-date無end_date、plan指紋／重複代碼拒絕、回應日期／代碼／NaN、empty dividends、checkpoint續傳、匿名不帶key及404保留並重用未知證據。獨立review無HIGH／MEDIUM。真實plan的3個價格段與1個股利回應有界驗證成功，再以同目錄啟動全量，未重抓已存部分。完整scripts/check.sh：1870 Python＋16 JS、Django／migration／build全通過。

美股10個reference pages共8783列、無重複ticker、無交易所錯配；官方type分類CS5293＋ADRC379=5672普通股／普通ADR候選（CS可含REIT，不另捏造type）。分布XASE237／XNAS3527／XNYS1908；不含ETF／preferred／warrant／unit／fund等。這是母體候選核對，仍需上市日、改名與完整price coverage。背景三項下載的當下進度讀各manifest，未發送Gmail。
# 來源稽核／觀測窗口／精確因子驗證

最新整合：2190 Python＋18 JS全部通過、Django check0、migration drift0、sdist／wheel成功。schema4＋US materializer先RED後GREEN，root與獨立review無High／Medium；empty-row identity conflict摘要已依reason保留。實際5672列生成成功，MA200可算4642、RS線創高719，但1130個source_incomplete使整池PR blocked_incomplete／ranked0；沒有冒稱全量PR或寄送。JSON試算／來源metadata／quality存私有忽略目錄。此次未生成新XLSX，renderer新增品質文字只有model／安全測試；正式兩市場附件視覺與nativefilter檢查仍待T007，未宣稱手機或Excel操作已驗。

US Overview collector另驗51新cases＋相關326回歸，獨立review無High／Medium。先兩筆實際checkpoint、再相同cache／metadataidentity續傳；原rawmanifest仍314日完整、未被metadata覆蓋，404／類型衝突不刪候選。此collector獨立單位沒有將此前2066全檢冒稱為新的全程app檢查，後續schema4／snapshot整合另驗。

後續轉板補史：42新cases先RED後GREEN，完整2066 Python＋16 JS／Django／migration／build通過；獨立review無High／Medium。原plan immutable、106候選全數保留、212有界請求、v1續傳相容、v2不重抓股利、原job未完成／身分不符不發請求、child期間持有原lock、缺key與錯誤不反映敏感內容均已驗。跨process真正blocking喚醒未另實測，不以unit tests宣稱下載已成功或程序跨回合常駐。

154新增測試先RED再GREEN：13離線cache reader、30schema3與report serializer、38US來源adapter、15TW raw audit、58精確capital adjustment。完整check.sh：2024 Python＋16 JavaScript passed，Django check0、migration drift0、sdist／wheel成功。reader／TW audit／factor獨立review無High／Medium；root核對US分類與schema相容差異。沒有新HTTP／DB／UI變更，不宣稱手機或正式資料驗收。

實際離線audit（部分下載）保留US5672／TW1986候選，正確區分未下載／缺價／零價，沒有從首次報價推IPO、未套未驗factor。TW股利使用ex-date而非record-date截止；同日重疊不合併猜值。full_market_verified仍false，真實清單、完整事件調整與Gmailreceipt尚未交付。
