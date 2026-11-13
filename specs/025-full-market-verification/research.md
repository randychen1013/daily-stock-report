# 全市場來源可行性（2026-11-13）

當前只有data/local研究7股，不能產生全市場PR。沒有供應商環境金鑰／本機.env；Git未設email，gh未安裝。已連線Gmail存在，但本人收件地址與本次基準由私有對話確認，地址不寫此檔。

## 美國

[Massive Daily Market Summary](https://massive.com/docs/rest/stocks/aggregates/daily-market-summary)每個日期可一次取美股全市場，Basic免費有EOD及兩年歷史；[方案](https://massive.com/pricing?product=stocks)5次/分鐘。約315交易日為約315價量請求、最低約63分鐘，另母體／交易日與重試。需要免費帳號/API key，目前沒有。adjusted=true是拆股調整，不含股息，符合本案價格報酬方向；include_otc預設false，不能自行稱已含OTC。真正覆蓋／分類與QQQ可用性須實際對帳。[All Tickers](https://massive.com/docs/rest/stocks/tickers/all-tickers)有type、primary_exchange、分頁；NasdaqTrader[目錄定義](https://www.nasdaqtrader.com/Trader.aspx?id=SymbolDirDefs)可作上市證券交叉檢查，不是全OTC證明。

FinMind每股歷史查詢免費300次/小時，但USStockInfo的當期母體／類型／OTC完整性未核實。Stooq官方歷史下載頁要求瀏覽器驗證，沒有繞過。其他有批次功能的供應商需帳號／付費，未購買或註冊。

## 台灣

官方[上市公司基本資料](https://openapi.twse.com.tw/v1/opendata/t187ap03_L)實際1099 issuer、[上櫃公司基本資料](https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O)897 issuer，出表日期2026-11-12。1996不是普通股精確數，含TDR等，須類型核對。2026-11-13 13:16台北查核時尚未正常收盤，不能強填11/13行情。正式截止另核當時已完成交易日。

[FinMind](https://finmind.github.io/en/quickstart/)raw per-symbol free300/h，2330及6488各一個有界probe取得2025-07-01到2026-11-12共334日，僅證明歷史技術可取。約2000股價量需約2000請求、平滑限速約6.7小時，資本事件另需請求。[付費Backer方案](https://finmind.github.io/Pricing/)699台幣/月可date-wide批次，未購買；[TaiwanStockPriceAdj](https://finmind.github.io/tutor/TaiwanMarket/Technical/)含除權息／減資／拆股／面額變更，不能直接當本案不含現金股利再投入的價格口徑。免費資本事件表有覆蓋／重疊疑點，尚無可直接採用的完整還原模型。

官方OpenAPI current feeds沒有歷史日期參數；[TWSE網站條款](https://wwwc.twse.com.tw/zh/terms/use.html)與[TPEx網站條款](https://www.tpex.org.tw/zh-tw/gtsm_disclaimer.html?l=zh-tw)禁止非同意方式的自動下載，不把可開的網頁歷史查詢當大量爬取授權。

## 決定

先完成獨立計算／完整性狀態及可輸出欄位，不冒充全市場、不啟動多小時未驗還原價回填、不使用免費reset、不付費／註冊或繞過限制。詢問使用者現有資料帳號／預算；來源與權限齊備後重新核對當期母體、實際價格口徑與供應商額度，再執行可恢復的bulk下載及Gmail交付。個人自寄的資料使用與往後5–10人共享／商用分開，未取得再散布許可。

## 最新免費來源調查

使用者要求找其他免費來源，特別問Yahoo；不再等先前試用／付費路線選擇。已比較Fugle／FinMind／Massive／Yahoo及其他免費限制，[完整證據與來源](../../docs/integrations/free-market-data-comparison.md)。Fugle Basic免費會員歷史60/min、上市櫃2010起，是台股優先試取候選；Massive免費仍為美股優先。Fugle含現金股利的還原價與免費不含股務事件權限，表示價格口徑仍未驗證解決。Yahoo/yfinance技術可取不等於支持免費全市場批次，沒有繞過或下載。T006/T007仍未完成，接下來依免費帳號接通做小量核對，而非先購買。
