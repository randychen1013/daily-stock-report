# 行情來源研究與實取證據

查核日期2026-11-12。只做本機個人非商業開發研究。

## 採用 FinMind 公開試取

[Quickstart](https://finmind.github.io/en/quickstart/)文件列出`/api/v4/data`及未登入300次／小時。
[台股技術資料](https://finmind.github.io/tutor/TaiwanMarket/Technical/)有TaiwanStockPrice及TaiwanStockTradingDate；未成交可能以零表示，不可補值。
[美股技術資料](https://finmind.github.io/en/tutor/UnitedStatesMarket/Technical/)列USStockPrice含Close、Adj_Close。
[授權條款](https://finmind.github.io/en/Disclaimer/)與[方案](https://finmind.github.io/en/Pricing/)將非商業試用、商用服務及原始資料再散布分開規範。尚未確認本產品正式授權，未購買或分發。

2025-01-01至2026-11-11實際取得：TW2330、2317、2454、6488、TAIEX各449列；US AAPL、MSFT、NVDA、QQQ、^GSPC各467列；台股交易日曆449列。均第一日2025-01-02、最後2026-11-11。來源實際回應status200，原始資料及取得時間／SHA256保留本機。
TaiwanStockInfo探測並未採作上市日：其date是資料更新日，不能據此判定IPO。下載起點也不是上市日。

## 價格及日曆決策

台股使用來源close，美股使用Close，**不聲稱拆股調整已核實**。Adj_Close可能含股利，不直接替換既定純價格報酬。以獨立`provider-close-unverified-v1`口徑進行研究；正式使用前需查核企業事件及調整因子。
台股採來源交易日曆；美股採固定五份美股回應日期的聯集；個別QQQ漏日仍保留為缺值，由市場完整性gate阻擋美股，台股可獨立完成。兩者都不是獨立官方日曆完整性證明，供應商共同缺日可能漏檢。
收盤時刻使用TW13:30、US紐約16:00含DST；美股提早收盤日採一般收盤是保守的可用性下限。本批歷史資料取得時間均晚於相關收盤，不影響此次截止驗證。
可用時間一律寫實際retrieved_at，不捏造歷史公布時間；不能以本批修訂後歷史宣稱無前視偏誤回測。

## 拒絕冒充新股

未知IPO／上市早於所附日曆時，以第一個有效觀測日建立歷史下限；至少253個市場交易日才准四窗口，之後必要日期缺漏仍由gate阻擋。少於253日拒絕猜測；未改變已確認上市日新股的部分窗口規則。

## 未採用的探測

Yahoo一次探索回應留本機，未導入。[台灣服務條款](https://legal.yahoo.com/tw/zh-hant/yahoo/terms/otos/index.html)對未經允許的自動取得有限制，停止此路徑，不繞過。未以「網址能開」當作正式資料授權。
