# 2026-11-18 本機／Railway 全市場行情資料稽核

稽核時間：2026-11-17 23:52～2026-11-18 00:20，Asia/Taipei。Agent：Codex。程式基線：`aa04479`；本機起點：`9d3e6db`。

> **結案狀態**：本檔為 `2026-11-18 00:20` 當時之唯讀稽核紀錄；364 檔台股 ETF 漏載已於同日 T014／T015 修復並於 Railway 離線重建恢復。

**當時確認雲端漏載所有 364 檔台股 ETF 的舊歷史，共 107,434 根 K 線。0050 本機有 336 根，Railway 只有 11/16、11/17 兩根。**

## 兩邊實際資料版本

| 項目 | 本機 active bundle | Railway active bundle |
|---|---|---|
| 台股日期 | 2026-11-16 | 2026-11-17 |
| 美股日期 | 2026-11-13 | 2026-11-16 |
| 台股標的，含 IX0001 | 2,724 | 2,720 |
| 美股標的 | 12,197 | 12,201 |
| 台股 K 線 | 848,924 | 744,146 |
| 美股 K 線 | 3,363,291 | 3,366,155 |
| SQLite bytes | 370,896,896 | 363,827,200 |
| TW 日曆 | 2025-07-01～2026-11-16，336日 | 2025-07-01～2026-11-17，337日 |
| US 日曆 | 2025-08-18～2026-11-13，314日 | 2025-08-19～2026-11-16，314日 |

本機 snapshot：`daily-tw-2026-11-16-us-2026-11-13-38bf39efab062e3e0c61`。
Railway snapshot：`daily-tw-2026-11-17-us-2026-11-16-74af99a982960c9f868f`。
兩個市場的正式 PR 都仍是 `blocked_incomplete`，不能把部署成功、preflight ready 或 `published_local` 當成全市場資料完整證明。

## 0050 與其他 ETF 的確定漏載

0050 的 **2025-07-01～2026-11-13 共 335 個原有市場日未載入雲端**。本機還有 11/16，雲端保留 11/16 並增加 11/17，所以是 336→2 根。原有歷史不是被日批刪除，而是建包沒有讀取到它。結果 SMA50/150/200、成交量均量、RSI、MACD、樣本 PR 等因歷史不足變成 unknown。

| 已確證影響 | 檔數 | 未載入的舊 K 線 |
|---|---:|---:|
| 雲端現有 ETF，歷史只剩 1～2 根 | 360 | 106,714 |
| 雲端整檔未載入 ETF | 4 | 720 |
| 合計 | **364** | **107,434** |

360 檔之中，355 檔剩 2 根、5 檔剩 1 根。包括 `0050`、`0051`、`0053`、`0055`、`0056`、`0057`、`0061`、`006201`、`006203`、`006205`、`006206`、`006207`、`006208`、`00632R`、`00633L`、`00634R`、`00635U`、`00636`、`00637L`、`00639` 等。全 364 檔及各自確切缺日已另存完整清單。

| 整檔未載入 | 名稱 | 本機已有 K 線 |
|---|---|---:|
| 00625K | 富邦上証+R | 68 |
| 00707R | 期元大S&P日圓反1 | 125 |
| 00870B | 元大15年EM主權債 | 305 |
| 00986B | FT金融債10+ | 222 |

精確對帳：`848,924 − 107,434 + 2,656（11/17新增）= 744,146`，與雲端全表完全吻合。這項結論直接比對已觀測的 K 線日期，沒有使用推定上市日排除缺口。

## 根因與為何先前未攔下

1. 雲端 config/current pointer 的 `tw_extras_dir` 都指向 `/data/local/daily-sources/TW-EXTRAS-2026-11-16`。此目錄有 746 個 prices 檔、**沒有任何 `prices-0050-*`**。本機同名歷史產物的 `extras-manifest.json` 顯示 373 個興櫃 targets，缺少全部 364 ETF；它是在 `8bfca3d` ETF discovery 修補前建立的快取，即使當時 manifest 為 complete，也只證明錯誤 target 集合完成。
2. [cloud_runtime.py](../../src/daily_stock_report/cloud_runtime.py) 的 `_discover_seed_sources` 按目錄名稱挑最新 TW-EXTRAS，沒有核對當前完整 target 集合。新程式修正 ETF discovery 後，不會自動補齊已生成的舊快取。
3. [extras.py](../../src/daily_stock_report/market_data/extras.py)／[verification_runner.py](../../src/daily_stock_report/verification_runner.py) 只載入選中的 extras；[daily_sync.py](../../src/daily_stock_report/market_data/daily_sync.py) 的 fast daily 沿用 extras 指標、不重抓歷史，於是只疊上兩天價量。
4. `load_tw_extras` 把第一根可用價格 11/16 推定成 `listed_on`。0050 的 335 天舊歷史因此被一般日曆檢查當成上市前，錯誤呈現 missing=0。所有 360 檔雲端 ETF 都有同類上市日變化。首筆觀測價格不能充當官方上市日證據。
5. 先前 `daily_inputs` 的 ready 是隱私／來源檔案可讀性驗證，未驗 ETF 歷史覆蓋；發布保護也沒有逐檔歷史回退檢查。新舊 bundle 都是非完整市場認證，既有完整→不完整保護不會攔住此次退縮。

已用本機現有 loader＋錯目錄＋兩日日批唯讀重現「0050 listed_on=11/16、只有2根」，不是僅推測程式路徑。

**雲端舊歷史仍在** `/data/local/tw-extras-20261113-v1`。0050 兩個 chunk 分別 243／92 根；payload SHA256 與本機一致：

- `8fc3bea47a50f7170cc5baf3ebe72a254aa4b8f892279bf3525706d221db6dde`
- `87520078749520fca42a6d35728452e5bf21df4e96d2a278389e5104b1009a11`

外層 wrapper hash 因來源 URL／時間等 metadata 不同而不同；以上是行情 payload 的 hash。修復可先核對並重用現有歷史，不應先重新抓取行情。

## 其餘全庫結果

- 兩邊各 **14,921** 個行情標的，所有 candles／stocks／stock_details 已掃描；`PRAGMA quick_check=ok`。沒有重複或亂序日期、非宣告市場日、無效 OHLC、負數／無效成交量、孤兒 candle/detail、最新 close 與當日 K 線不一致。IX0001 沒有 detail 是既有設計。
- 在嚴格共同區間（TW 2025-07-01～2026-11-16；US 2025-08-19～2026-11-13），**台股其他 2,360 檔（1,986個股＋373興櫃＋指數）OHLCV hash 完全一致**。
- 美股 12,178 檔共同區間價量完全一致。19 檔 hash 不同，其中 EP 從沒有可信價格恢復成 313 根共同區間歷史；另18檔根數相同但價量有修訂，尚未逐筆認證為拆股／供應商修正，不能憑 hash 不同判成缺資料。美股日曆滾動移除8/18，9,499檔少1根屬正常範圍變更；未發現台股 ETF 這種整批歷史縮減。雲端另新增 BRRK、HCOP、HZN、PORT。
- 完全沒有可信 K 線：本機 TW `6898`、`6938`；US `CMS`、`EP`、`PCG`、`SVA`。雲端 TW 同兩檔，US 剩 `CMS`、`PCG`、`SVA`。台股兩檔上市日期不是交易日而被隔離；CMS／PCG 原始價格存在，但 metadata 身分衝突未採用；SVA 沒有有效原始價格。這些不能用前值或其他公司行情補造。
- 基底來源所有候選都在 bundle 中：TW 1,986個股＋指數，US 5,675候選＋QQQ；不代表每檔價量完整。TW 基底仍有 **407檔未完全解釋的缺日**，另82檔有官方停牌證據；US 本機1,009檔／雲端1,010檔有缺日候選，可能涉及停牌、無成交、代碼／身分延續或上市日期未確認，這輪未逐一完成外部官方分類。不能把這些數字全稱為下載失敗。
- 具體基底缺日筆數：TW本機7,427筆，扣657筆官方停牌後待釐清6,770筆；雲端7,431筆，扣659筆後待釐清6,772筆。US本機73,968筆／雲端74,710筆，尚未完成官方停牌分類。雲端台股最新日基底缺報價1589／1808／4174／4804；1589／4174有停牌證據，1808／4804待釐清。
- 雲端尚未下載個股metadata：`BRRK/HZN/LOVI/MDRN/OPHI/PORT/WWB/ZYN` 共8檔，另外QQQ是基準，不需個股detail。本機sector引用集合與分類表TW64／US159完全一致，ID／名稱陣列長度錯配0；本輪雲端匯出未含sector引用，未另外認證雲端這項語意關聯。
- 依各自日曆與 listed_on 排除後的缺日候選：本機 TW659／US1,944，雲端 TW617／US1,947；**此統計會被 ETF 推定上市日掩蓋，不能取代上述364檔直接日期對帳**。最後市場日無 K 線：本機TW47／US205；雲端TW64／US151，包含無成交／停牌／空歷史等待分類情形。
- 市值來源缺失：本機TW406／US6,657；雲端TW402／US6,663。所有台股 ETF 市值均缺來源；ETF純個股PR不適用。正式市場PR未認證、swing日期未設定、歷史不足造成指標 unknown，應與 K 線漏載分開。台股 `1711/2025/2063/2414/3691/8390` 另有企業事件成交量單位未驗證，量比不可用。

## 修復與預防驗收邊界（未實作）

先在 daily lock 下核對舊 extras 覆蓋當前完整 targets，再把來源定位到已存在且完整的歷史，沿用 TW17／US16 快取離線重建。重建後應驗 364ETF 全數恢復、0050 337根、既有107,434根歷史回來、最新日與其他市場結果不倒退，再原子發布。需要保留目前 bundle 及來源指標備份。

程式預防應包含：seed／preflight 核對當前 targets 的歷史證據；不把 first_bar 當上市日；發布前在共同日期區間拒絕無證據的歷史／整檔退縮。回歸案例須重現「較新、complete但只有373興櫃的目錄」，並覆蓋真新股、合法零成交／404、企業事件改價與失敗保留舊 bundle。此輪只稽核並記錄缺陷，沒有宣稱這些防線已交付，也沒有修改待審重構。

## 證據、操作與限制

完整清單／逐檔日期／來源品質／hash 對帳另存 `/private/tmp/daily-stock-database-audit-20261117/`；完整ZIP `/private/tmp/daily-stock-market-data-audit-20261118.zip`（33檔、9,483,388bytes，SHA256 `1c74e2a4684b468fa349cb750817425eccdc609949b9c98fb9e5231e7f7807d6`）。JSONL可保留每檔每一個缺日，沒有將數千候選只截成前幾筆；這些是本機暫存證據，不是Git或異機備份，勿當成長期保存。

實際執行與結果：

```sh
python3 /private/tmp/daily_stock_database_audit.py local
python3 /private/tmp/daily_stock_database_audit.py cloud
PYTHONPATH=src .venv/bin/python /private/tmp/daily_stock_source_quality_audit.py data/local /private/tmp/daily_stock_source_quality_audit_local.json
python3 /private/tmp/daily_stock_database_audit.py cloud --sources
python3 /private/tmp/daily_stock_database_audit.py cloud --inventory
python3 /private/tmp/daily_stock_compare_digest.py
python3 /private/tmp/package_daily_stock_audit.py
```

上述均 exit0；ZIP CRC與無重複entry檢查通過。SQLite皆 `mode=ro`／`query_only=ON`，來源loader不發行情請求。三次雲端連線的短期SSH公鑰均 finally撤銷、回覆true，本機key目錄自動清除。來源品質輸出的request_url全部遮除，沒有讀會員資料庫或輸出憑證。沒有修改本機／雲端行情、指標、bundle、排程、部署或通知。這輪未重跑app測試／HTTP／登入瀏覽器；先前2471 Python＋37 JS基線維持。逐筆市場官方資料真實性、所有停牌／IPO原因與18檔US價量修訂仍未全認證。
