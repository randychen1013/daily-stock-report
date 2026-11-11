# 現成軟體能否完整替代：第二輪評估

日期：2026-11-12。比較對象：FinLab Studio、TradingView、XQ、TrendSpider。依據：[已確認需求](requirements-summary.md)、[設定頁規格草稿](../specs/001-benchmark-low-settings/spec.md)及[第一輪研究](market-alternatives.md)。

**建議：保留客製開發，以現成資料與元件為基礎，建立專用的篩選、設定和交付服務。** 目前不建議把這四套中的任一套直接買來，就視為原需求全部完成；也沒有證據支持從行情供應到通用看盤工具都自行重造。

若保留網頁與 Android 都能改本人設定、台美股、指定歷史低點、收盤後一小時及三管道這些門檻，研究結果不足以支持「只訂閱現成產品就夠」。這是採用決策，不是聲稱世界上任何現成方案都不可能做到。若日後使用者接受平台既有操作、手機功能或通知方式，直接使用的合理性會提高；本輪沒有變更要求。

## 判斷方式與證據邊界

- **原生**：官方描述可直接使用的對應能力；未登入驗收，不等於本案端到端測試通過。
- **客製**：需自行寫腳本、服務或整合；AI 代寫同樣屬開發，不能算零開發替代。
- **部分**：只符合這一項的一部分，細節見本文。
- **限制**：已有明確限制，或指定的標準資料流程與門檻不相容。
- **未知**：尚無足夠證據；不算通過，也不當成官方明確不支援。

本輪讀取官方操作、資料流程、API／MCP 規格，以及 TrendSpider 官方連出的公開結果範例。沒有付費帳號登入、註冊、建立警示、啟用任何排程、呼叫私人資料接口或執行本案真實選股。

原本派送三個平行補查，三者皆因用量限制未完成；未把它們當成已完成審查。後續由主要代理直接完成查證。這不是 EGM Goldfish 審查，也沒有以多人同意代替產品證據。

## 按原需求逐項比對

| 原需求 | FinLab Studio | TradingView | XQ | TrendSpider |
| --- | --- | --- | --- | --- |
| 台股上市／上櫃與美股分開篩選 | 原生市場，母體仍須核對 | 原生市場，母體仍須核對 | 原生市場／相關模組 | 美股原生；台股未知 |
| 指定均線排列、市值與成交金額 | 程式客製 | Pine／篩選條件客製 | 內建條件＋XS 客製 | 視覺條件＋指標客製 |
| PR > 80 與選股母體一致 | 未定公式，不能驗收 | 未定公式，不能驗收 | 未定公式，不能驗收 | 未定公式，不能驗收 |
| 兩個本人指定的歷史 swing low、個股可偏移 | 可寫程式，需驗證 | 可寫 Pine／外部計算，需驗證 | 可寫 XS，需驗證 | 可寫指標，需驗證 |
| 本人固定沿用／修改日期／取消條件 | 策略可改；本案設定頁需客製或驗證 | 圖表與 Pine Screener 輸入限制不同 | 內建調參可用；任意 XS 手機日期未知 | 手機可執行掃描；本案日期編輯未知 |
| 網頁與 Android 都能完成上述設定 | 手機策略操作僅部分 | 原生手機 App screener 有限制 | 部分；完整自訂 XS 流程未知 | 部分；完整自訂流程未知 |
| 上個股、下自選大盤 K 線且時間同步 | 指定畫面未知 | 多圖同步原生 | 指定同步畫面未知 | 指定同步畫面未知 |
| QQQ、標普 500、台指期、加權等基準 | 部分有資料，精確序列待核 | 市場工具可用，逐一核對序列／權限 | 市場工具可用，逐一核對序列／權限 | 部分；台灣基準未證實 |
| 各市場收盤後一小時用當日資料交付 | 已查台股標準日線流程不符；美股時限未知 | 需資料、排程及完整清單整合 | 自動選股有；指定時限未知 | 排程有；台股資料路線不成立為已證實方案 |
| 每日完整清單至 Gmail／Notion／LINE | 異動 Email 原生；其餘客製 | 事件通知原生；彙總及三管道客製 | CSV 匯出原生；自動外接及三管道未知 | 排程 Email 原生；輸出有線索，其餘客製 |
| 5–10 人各自設定、互讀且不能改他人 | 完整工作流未知／客製 | 分享部分原生，完整工作流需核對／客製 | 策略匯出分享原生，完整工作流未知 | 特定人員分享原生，完整工作流需核對 |
| 自然語言能力檢查、預覽與確認 | AI 策略原生；完整受限流程需驗證 | AI Screener／Copilot 原生；本案語意需驗證 | 本案自然語言流程未知 | AI scanner 原生；本案語意需驗證 |
| 商用品質權限、機密與歷史追溯 | 本輪未做安全驗收 | 本輪未做安全驗收 | 本輪未做安全驗收 | 本輪未做安全驗收 |

沒有一欄可依目前證據列為全數通過。未知數量不是缺功能數量；有客製欄位也不表示必須全面自建。安全未驗收不能作為自建一定更安全的理由，自己的服務同樣需要驗證及持續維護。

## 會改變決策的新發現

### 1. FinLab：台股日線時效與原需求有具體衝突

官方資料流程列出台股股價每日 18:00 更新；美股股票及 ETF 資料則寫每日美股收盤後更新，沒有一小時內完成的承諾。同頁表明資料來源包含美國主要交易所，故先前不能只因首頁舉 S&P 500／NASDAQ 100，就把所有美股資料限制成該成分股。[資料流程](https://studio.finlab.finance/docs/architecture/data_flow)

證交所與櫃買一般股票交易時間至 13:30；本案以此收盤時間計，交付目標為 14:30。**依上述 18:00 標準日線流程，不能滿足 14:30 使用當日資料的交付要求。** 這是兩份時間資訊的推導，不是當日供應速度量測，也不外推成 FinLab 所有資料／特殊方案都絕不可能提前。[TWSE 交易時間](https://www.twse.com.tw/en/products/system/trading.html)、[TPEx 交易時間](https://www.tpex.org.tw/en-us/mainboard/trading/rules/system.html)

因此將上一輪「優先驗證 FinLab」限縮為策略研究、資料與 SDK 候選；完整日用前要另證明實際欄位在截止前可用，或另選資料來源。即使自己開發程式，也無法把尚未發布的資料提早取得。

官方市場介面分開台股、美股個股及 QQQ 等 ETF，支援程式計算；這讓它適合作為客製基礎，卻不等於已有本人可改日期的 Android 設定頁。[市場介面](https://studio.finlab.finance/docs/reference/market)

官方 FAQ 說手機可看資訊，策略撰寫與執行建議用電腦；異動 Email 的描述也不是三管道每日完整清單。資料條款允許其財經資料用在自己的產品／服務並標示來源，但平台軟體與帳號權利另計；不得把個人帳密交給朋友共用。未在本輪選方案或核准特定資料用途。[FAQ](https://studio.finlab.finance/docs/faq)、[財經資料及帳號條款](https://finlab.finance/terms)

### 2. TradingView：官方 MCP 擴大整合可能，但不是現成本案應用

**校正先前可能過度概括的 API 說法：現在有官方 MCP。** 文件提供歷史 OHLCV、篩選、清單及部分警示工具，Essential 以上可用，試用方案不含。不能再說一般使用者完全沒有官方程式介面。該工具集仍未證明可直接執行本案任意 Pine／完整低點配對，且 MCP 的警示建立不支援指標複合條件及 webhook；不要把它當成完整三管道排程。[官方 MCP 規格](https://www.tradingview.com/mcp/docs)

Pine Screener 仍有最近 500 根與特殊輸入值限制；MCP 歷史資料介面是另一條路，不能把 500 根限制套用到整個 TradingView。若外部取得資料再算低點、管理使用者與寄日報，這條路本身就是客製開發，還須核對資料用途與多人服務的使用權。[Pine Screener 規格](https://www.tradingview.com/support/solutions/43000742436-tradingview-pine-screener-key-features-and-requirements/)

官方手機 App screener 說明仍列為不支援；AI Screener 的說明另提 mobile devices，應區分原生 App 與手機網頁，不能宣稱手機完全沒有能力，或反過來當作已滿足完整 Android 設定流程。[手機 App 限制](https://www.tradingview.com/support/solutions/43000675385-how-do-i-find-a-mobile-screener/)、[AI Screener](https://www.tradingview.com/support/solutions/43000785770-how-to-use-the-ai-screener/)

圖表、多圖同步及既有警示值得重用；自訂指標警示與完整每日彙總是不同功能，不將一般 watchlist alerts 描述為一律不支援 Pine。完整閉合成員權限、歷史批次及 Notion／LINE 交付仍需整合驗收。[圖表同步](https://www.tradingview.com/support/solutions/43000629992-how-to-sync-the-charts-of-my-layout/)、[警示](https://www.tradingview.com/support/solutions/43000520149-introduction-to-tradingview-alerts/)

### 3. XQ：可以匯出和分享，但不等於已能自動外接

新查到官方選股教學明列 CSV 結果匯出；另可把含 XS 的策略打包分享、保護原始碼。不能說它沒有輸出或分享途徑；但**手動 CSV／策略匯出，不等於已具備無人值守的三管道資料接口**。[建立策略與 CSV](https://www.xq.com.tw/learning/%E9%81%B8%E8%82%A1%E4%B8%AD%E5%BF%83%EF%BC%9A%E5%A6%82%E4%BD%95%E6%96%B0%E5%A2%9E%E4%B8%80%E5%80%8B%E9%81%B8%E8%82%A1%E7%AD%96%E7%95%A5/)、[策略與自訂腳本分享](https://www.xq.com.tw/learning/%E5%8A%9F%E8%83%BD%E4%BB%8B%E7%B4%B9%EF%BC%9Axq-%E9%81%B8%E8%82%A1%E4%B8%AD%E5%BF%83%E4%BB%8B%E9%9D%A2%E8%AA%AA%E6%98%8E/)

手機內建條件可調參、保存；XS 編輯器則可用 Input 宣告參數。兩份說明都沒有證明任意 XS 的兩個歷史日期可以從 Android 或瀏覽器調整。這項記為未知，不能因沒找到就宣稱官方明確禁止。[手機教學](https://www.xq.com.tw/learning/xq-app%EF%BC%9A%E8%B4%8F%E5%AE%B6%E9%81%B8%E8%82%A1%E6%95%99%E5%AD%B8/)、[XS 自訂參數](https://www.xq.com.tw/learning/xs-%E7%B7%A8%E8%BC%AF%E5%99%A8%EF%BC%9A%E9%81%B8%E8%82%A1%E8%85%B3%E6%9C%AC%E6%92%B0%E5%AF%AB%E6%95%99%E5%AD%B8/)

XQ 的低點與跨商品函式讓它仍是可行的客製候選，不能等同已寫好本案算法。桌機版的 Windows／Mac VM 限制是真實操作成本；自動選股同步手機也不能推論手機能編輯所有腳本。[SwingLowBar](https://xshelp.xq.com.tw/XSHelp/?HelpName=SwingLowBar&group=TRENDFUNC)、[GetSymbolField](https://xshelp.xq.com.tw/XSHelp/?HelpName=GetSymbolField&group=FIELDFUNC)、[Mac 說明](https://xq.com.tw/faq/b6e7ca38/)

### 4. TrendSpider：美股整合比初看完整，但台股仍是關卡

本輪從官方文章開啟公開掃描結果，看到清單、執行日期、embed 及 JSON 輸出入口；亦核對手機能執行及刷新 scanner。這些是實際公開頁／文件證據，尚未測本人的策略或帳號，不把它描述為純看圖工具。[公開結果範例](https://charts.trendspider.com/scheduled_scans/view/sub-fdfc24c43d4975b86c0c4d210f57a8)、[手機掃描](https://trendspider.com/blog/software-update-scanning-automated-t-a-more-on-mobile-app/)

但官方明列不能掃描 Custom Symbols；因此「自己匯入台股，就可直接交給平台掃描」不成立為已支持的路線。台股原生母體未證實，不能因它支援美國 OTC 就當成台灣上櫃。完整證據見[TrendSpider 補查](research/alternatives-deep-trendspider.md)。[Custom Symbols 限制](https://help.trendspider.com/kb/data-feeds/uploading-custom-data-to-trendspider)

## 買或做的具體決策

| 選項 | 本輪結論 | 原因 |
| --- | --- | --- |
| 買其中一套，保留全部原要求，完全不開發 | 不建議以此承諾交付 | 有明確時效／平台限制，也有尚未證實的必要流程；沒有一套達到全數通過 |
| 現成平台＋少量通知腳本 | 只在相應平台已滿足規則、母體與手機設定時成立 | 不保證只是「小串接」；若還要補使用者、設定與 Android，工作量已超過寄信腳本 |
| 現成資料／圖表元件＋專用應用 | **保留全部原要求時的推薦路線** | 把自建集中在自訂規則、設定、權限、歷史結果及交付；行情與通用圖表重用 |
| 從行情、通用看盤、指標平台到 Android 全部自行重造 | 不建議 | 沒有必要性證據，增加資料與長期維護責任 |
| 使用者接受調整部分門檻，直接用現成平台 | 可行的節省開發路線，尚未獲使用者選定 | 可以考慮平台既有手機功能、通知時間／管道與既定篩選方式，但要清楚知道放寬了哪些需求 |

完整專用應用仍是實質開發，包含伺服器端權限、網頁及 Android 設定入口、結果保存、三管道憑證與失敗重試；不能包裝為幾行腳本。5–10 人不代表可以省略這些已要求的品質。另一方面，現成平台已替使用者承擔許多維運，若其實際操作足夠，直接用有明確價值。

FinLab 是可編程資料與研究候選，TradingView 是看盤／互動研究及有限整合候選，XQ 是台美股選股候選，TrendSpider 是美股掃描與分享候選；本輪沒有選定它們任何一個作正式後端。

## 開發前最後要取得的證據

不再擴大競品清單。下一個小範圍成果應驗證兩件會改變架構的事：

1. **資料就緒**：所需台股／美股／基準、價格與排名欄位，在各自截止前確實可取得且可用於此服務；以實際資料就緒時間為準，不能以 API 回傳成功代替。尚未確認來源前，整套介面開發無法解決日報時效。
2. **同規則核對**：先確定 PR 母體／公式與 swing-low 的可重現定義，再以相同資料比較候選平台或自訂核心。既有左右 2 根／±3 交易日仍只是提案；不拿未定義規則宣稱某平台百分之百正確。

兩件成立後，才選擇適合的資料／計算依賴及實作第一個可用增量。這不要求重做全部需求探索，也不表示本輪已執行付費試用。

三管道中的 LINE 不採已停用的舊 LINE Notify 作依據；官方已於 2025-03-31 終止服務並提供 Messaging API 替代方向。原生或第三方串接都須按現行能力驗證，舊教學不能算本案交付證據。[LINE 官方公告](https://developers.line.biz/en/news/2025/04/01/line-notify/)

第二版 KOL／YouTube 分析不是本輪第一版替代性判斷的理由；第一輪已記錄現成摘要工具，完整頻道追蹤與股票映射仍未驗證。市場存在相似工具，既不證明本案沒有自用價值，也不證明值得販售；本輪不以競品缺口推導付費需求。
