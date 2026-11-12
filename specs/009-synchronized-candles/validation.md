# 009驗證證據

2026-11-12，Python3.14.10／Node24.22.3。

## 自動驗證

521項Python測試＋9項前端狀態測試通過（共530）；Django check零問題、migration零變更、sdist／wheel通過。OHLC及API、前端純模型均觀察missing module／export red後green；Canvas／模板採整合後語法及HTTP驗證。
前端測試驗證共同日曆留null、缺日不位移、OHLC拒絕、pan／zoom／cursor界線、同日期視窗及極小正數不能顯示成假零。Node只測模型及語法，沒有把它稱為瀏覽器手勢測試。
最後的前端價格格式修正後重跑9項及build；Python未變不重跑無關測試。YAML安全解析6 steps及shell語法通過。
乾淨新虛擬環境從專案外安裝wheel，核對兩個MJS／CSS與source逐位元相同，圖表模板、登入保護JSON及CSP可用。

## 實際HTTP

重新啟動本機8765後，擴充smoke_web.py通過：登入／保存原流程、上下兩canvas頁、行情JSON、成員讀取／匿名拒絕、兩個MJS正確JavaScript MIME及登出。獨立8766的CI煙霧也通過並自動停止。
頁面選擇與圖表資料GET不新增Strategy或Preview，API測試證明唯讀。CSP允許本站模組，仍禁止inline／第三方及object；名稱轉義與CSRF回歸保持。

## 原始真實OHLC研究

重用004資料，沒有再抓行情。TW2330／TAIEX各449 candles，US AAPL／QQQ各467；截至2026-11-11。原始欄位保留，price_basis仍provider-close-unverified-v1、is_demo=false，不能稱正式調整行情。
2317有1天零值OHLC，留為缺口；不填零或前值。研究輸出僅在忽略的data/local/research-output-20261111/chart-TW.json及chart-US.json。
Demo OHLC的low與原篩選預覽逐日一致，沒有改RS或低點結果。

## 仍未驗收

Work的瀏覽器控制停用，沒有繞過，也沒有Canvas畫面／實際拖曳視覺驗收；只能據實稱程式模型、HTTP及套件通過。這不是完整TradingView、正式資料服務、手機App或公開部署。
Node官方archive及SHA來源見research.md，binary僅放.local-tools並被忽略，不修改全域。原始第一次100MiB大小界線小於官方實際122,586,000bytes，核對metadata後在128MiB界線內完成安裝，沒有跳過官方SHA。
