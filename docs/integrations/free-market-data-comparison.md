# 免費行情來源比較

查核日期：2026-11-13。使用者要求優先找其他免費來源，特別詢問 Yahoo Finance；不以限時試用或購買方案作為預設。目標仍為本人台股上市／上櫃及美股完整股票清單，TAIEX／QQQ 基準，不縮成大型指數成分股。

後續已以本人提供的臨時key實測Fugle／Massive免費API成功，原始行情與母體已開始取得；不再等帳號。完整歷史、股票分類與價格口徑仍需驗收，下列方案比較不代表已完成清單。

## 適合本案的候選

| 來源 | 免費程度／帳號 | 涵蓋與歷史 | 本案判斷 |
| --- | --- | --- | --- |
| 富果 Fugle Basic | 免費會員及 API key；文件流程不要求證券戶 | 上市櫃股票日資料自 2010 年，指數自 2015 年；歷史 API 60 次／分鐘 | 台股優先試取候選；每次區間須小於一年，至少兩段才能取得本案完整窗口 |
| FinMind Free | 免帳號 300 次／小時；免費會員 600 次／小時 | 台股逐股原始日行情免費，上市／上櫃涵蓋仍須母體對帳 | 台股備援與原始價格交叉檢查；還原價資料集需 Backer 以上，免費原始價格不能冒充已正確還原 |
| Massive Stocks Basic | 免費帳號及 API key；非限時試用 | 美股全市場逐日批次，兩年歷史，5 次／分鐘 | 美股首選；可望以約 314 個按日請求取價格，再取分類母體並核對 QQQ |
| Yahoo Finance／yfinance | 網頁歷史可查；官方 CSV 下載需 Gold，yfinance 是第三方工具 | Yahoo 列有美股、台股 `.TW`／`.TWO`，不等於逐股完整性證明 | 技術上可做研究工具，不能承諾有獲准且穩定的免費全市場批次權限；不選為目前主來源 |

依據：[Fugle 方案](https://developer.fugle.tw/docs/pricing/)、[Fugle 歷史 K 線](https://developer.fugle.tw/docs/data/http-api/historical/candles/)、[Fugle 常見問題](https://developer.fugle.tw/docs/faq/intro/)、[FinMind 方案](https://finmind.github.io/Pricing/)、[FinMind 技術資料](https://finmind.github.io/tutor/TaiwanMarket/Technical/)、[Massive 日全市場資料與免費權限](https://massive.com/docs/rest/stocks/aggregates/daily-market-summary)、[Massive 請求上限](https://massive.com/knowledge-base/article/what-is-the-request-limit-for-massives-restful-apis)。

Fugle 約 2,000 股、每股兩段約 4,000 次價格請求，60/min 下約 67 分鐘以上；Massive 約 314 日、5/min 下約 63 分鐘以上。以上僅估價格請求的理論限速時間，不含母體、重試、事件核對或兩種價格序列；不保證固定交付時間。每日增量不必重新下載整段歷史，還原價則可能因新事件重算而需要更新舊資料。

## Yahoo：有資料，不代表免費批次服務

[Yahoo 官方交換所／資料來源表](https://help.yahoo.com/kb/account/SLN2310.html)列有台股上市及上櫃；[官方歷史下載說明](https://help.yahoo.com/kb/finance-app-for-ios/download-historical-data-yahoo-finance-sln2311.html)目前說明 CSV 下載需 Gold，部分標的另受資料授權限制。這與 yfinance 使用 chart JSON 路徑是不同功能，不能推論 Gold 是每一種歷史存取方式的必要條件，也不能從路徑公開就推論有批次使用權。

[yfinance 專案聲明](https://github.com/ranaroussi/yfinance)明示並非 Yahoo 認可或審核的工具，程式碼的 Apache 授權不包含 Yahoo 資料授權。[Yahoo 台灣條款](https://legal.yahoo.com/tw/zh-hant/yahoo/terms/otos/index.html)第 2(d)(9) 限制未經明示事先許可的自動化存取／蒐集；因此目前不把它當已有授權的全市場下載來源。查核過程部分 Yahoo 頁面回應 429，沒有完成直接 chart 請求驗證，更沒有全量吞吐或完整性證據。未安裝 yfinance、繞過限制或啟動批次下載。

[yfinance 價格說明](https://ranaroussi.github.io/yfinance/advanced/price_adjustment.html)指出：`auto_adjust=True` 預設將股息與拆股調整到 OHLC；`auto_adjust=False` 的 `Close` 是 Yahoo 已拆股調整價格，另有含股息的 `Adj Close`。不能把 `auto_adjust=False` 說成完全未調整原價，或直接使用預設值卻聲稱不含現金股利調整。

## 免費方案尚未解決的正確性問題

富果日 K 的 `adjusted=true` 包含現金股利、股票股利、減資、面額變更及 ETF 分割等，但不調整現金增資；沒有另外提供還原係數，價格僅到小數後兩位，基本用戶不含股務事件 API。`adjusted=false` 則不能直接忽略拆股／減資。這表示富果是更快的免費歷史候選，尚非已驗證符合本案「股本事件調整、現金股利不再投入」口徑的完整答案。FinMind 免費原價也有相同事件處理依賴。不能因價格連續就假定已處理所有事件。

Massive `adjusted=true` 文件定義為拆股調整。實際試取須分市場確認事件、最新已完成交易日、母體分類與缺值；不把資料商的市場涵蓋敘述當成每檔股票已成功取得。用戶已選加權價格指數，不能悄悄改含息報酬指數。Fugle 日行情文件說明 16:30 前更新，鉅額成交量約 18:00 後補入，不宣稱 16:30 即所有欄位最終定稿。

## 其他免費來源的排除理由

- [Alpha Vantage 官方限制](https://www.alphavantage.co/support/#api-key)一般免費額度 25 次／日；[日線文件](https://www.alphavantage.co/documentation/#daily)免費 compact 只有最近 100 根，完整日線為付費權限，不能滿足本案 314 日窗口與全市場。
- [Twelve Data 免費額度](https://twelvedata.com/pricing)為每分鐘 8 credits、每天 800；逐股 time_series 每個代碼分別計費。[官方美股歷史說明](https://support.twelvedata.com/en/articles/9935903-us-equities-market-data)列 Basic 可用完整市場 EOD，因此可作美股備援，但每天完整逐股更新超過免費日額度，首次數千股取得亦需分日。盤中預設約 5% 成交量的 feed 與整合 EOD 是不同範圍，不應混稱。
- [Stooq 歷史下載](https://stooq.com/db/h/)查核遇到瀏覽器驗證；未繞過，也未證實本案上市櫃母體及批次方式。不把其他程式套件包裝它的功能當來源完整性或授權保證。

## 下一步

富果與Massive免費會員已由本人完成，臨時key已私存並經有界行情實測；FinMind免費作台股備援。接下來進行可恢復的歷史回填及分類／口徑核對，不再重問帳號。若要求完全不註冊，仍未驗證到符合本案口徑的台美全市場免費組合，不能保證Yahoo可取代。

先做完整性與調整口徑驗證，再啟動可恢復的全量取得、計算及寄送；未通過時清楚記錄原因，不以部分股票或錯誤調整價交付。此次本人報表與未來多人／商用授權分別核對；[Fugle 使用規範](https://developer.fugle.tw/docs/data/intro/#statement)與 [FinMind 授權](https://finmind.github.io/Disclaimer/)對轉傳／第三方使用有限制，不聲稱免費帳號已含商用再散布權。
