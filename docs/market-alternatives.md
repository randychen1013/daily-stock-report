# 現成工具與自建必要性評估

初次查詢：2026-11-11 至 2026-11-12（Asia/Taipei）；最新重評：2026-11-17。方法：官方功能文件查核及目前程式／本機資料包唯讀盤點；沒有登入競品試用、購買或執行策略。這是替代性評估，不是競品實測或投資績效驗證。

## 2026-11-17：目前已做成果與替代性重評

使用者要求從嚴格、客觀角度評估現有成果的優勢，以及市售看盤工具是否足以取代。**一般看盤與標準條件選股已有成熟替代品；本案尚未證明不可取代的技術、資料品質或投資績效優勢。** 合理保留價值在於本人指定規則與每日研究流程的整合，仍須以實際省時和維護成本驗證。

### 實際成果與邊界

- 已有盤後日 K、雙圖同步、台美股分開瀏覽、技術條件、族群導航與統計、XLSX 匯出及每日更新程式。這些功能存在不等於整個外部日用鏈已驗收；也不構成獨家能力。
- 唯讀查詢 `data/local/outputs/daily-web-bundle.sqlite3`：TW 日期 `2026-11-16`、可瀏覽 `2,723` 檔；US 日期 `2026-11-13`、可瀏覽 `12,197` 檔。兩市場正式 `pr` 有值筆數均為 `0`，`sample_pr` 分別為 `2,093` 與 `10,182`；兩市場 `ranking_status=blocked_incomplete`，`is_full_market_complete=0`。可瀏覽商品數不能當作已完成全市場正式 PR 的證據。
- `verification.py` 在候選來源不完整時阻擋整池正式排名，`verification_mvp.py` 只對已可計算者產生樣本排名；網站有「部分資料・樣本排名」揭露。這是刻意的完整性閘門，不能因此稱資料已齊。
- 精確的連續均線上升、RS 線／低點比對與缺值規則具有客製價值，但市售平台能寫腳本，不可宣稱它們必然做不到。同名 RS／PR／RSI 也不代表公式、排名母體及價格口徑相同。
- 產業父層含人工導航映射，並非完整官方三層產業資料庫；族群分數受樣本排名覆蓋影響。資料來源、版本和 unknown 可追溯，不代表比商用資料更準確。
- 沒有已交付的投資績效回測與樣本外證據；歷史低點條件和程式測試數不能代替績效證明。
- 最新部署交接仍為 Railway 專案／部署包已備、實際 deployment 未完成；本輪未連線檢查 Railway，不能將該狀態當作今日外部實測。完整排程、通知與雲端日用穩定性須分別驗收。

### 本次官方文件查核

| 工具 | 已可確認的替代能力 | 本案判斷 |
| --- | --- | --- |
| [TradingView Stock Screener](https://www.tradingview.com/support/solutions/43000718866-tradingview-stock-screener-trade-smarter-not-harder/) | 多市場、技術與財務條件、保存篩選、CSV、圖表瀏覽 | 一般選股及看圖難以構成差異化 |
| [TradingView Pine Screener](https://www.tradingview.com/support/solutions/43000742436-tradingview-pine-screener-key-features-and-requirements/) | 自訂指標掃 watchlist／index；每個 screen 一個指標，最近 500 bars 等限制 | 客製不是獨家；精確母體／整池 PR／完整輸出不能由「支援 Pine」直接推定已滿足 |
| [XQ 功能](https://www.xq.com.tw/feature/)、[美股模組](https://www.xq.com.tw/xqappus/)、[盤後量化選股](https://www.xq.com.tw/module/stockintro/) | 台美股選股、自訂 XScript、回測、每日自動選股；模組與權限有別 | 台美股、可改規則、每日清單已有商用替代路線 |
| [Finviz Elite](https://finviz.com/elite) | 美股條件選股、即時資料、通知、Excel／CSV 匯出及自動化輸出 | 匯出和通知也不是獨家；此處引用付費版能力，不當作免費功能 |

以上為文件所載功能，未以同一批資料和規則登入測試，**不給任意替代百分比，也不斷言某個單一產品已完整滿足所有細節。**

### 對後續投入的建議（尚非使用者新決策）

1. 一般看盤、標準指標與一般選股優先使用成熟工具；自建部分集中在精確規則、特定母體、資料狀態和日常操作整合。
2. 優先補資料完整性及穩定每日運行，再增加標準指標。以相同日期、母體、公式及價格口徑對照候選清單，記錄差異與耗時，先區分資料／算法／口徑原因。
3. 個人使用以每日省時是否大於資料、主機和維護成本判斷；商業產品另需驗證付費需求與優勢。已投入的開發成本不是繼續擴建的理由。

本次是評估問答，未取消既有需求、改動產品規格或選定／購買替代品；建議未擅自轉成新增實作任務。

## 2026-11-17：如何增加長期個人價值（候選方向，尚未選定）

使用者追問目前有何不可取代之處，以及可以開發什麼來增加不可替代性。判斷仍是：目前沒有證據支持某個功能市面完全做不到；既有差異是本人指定的台美股範圍、RS／PR 與低點語意、缺值規則及瀏覽流程的整合。這是個人流程適配，不能宣稱形成技術獨占或全市場資料優勢。

**優先提案是累積「當時看到什麼 → 如何判斷 → 後來如何」的可重現研究紀錄。** 功能可以被複製，但其他軟體不會憑空擁有本人事前留下的判斷與理由；這是逐步形成個人使用價值的推論，不是競品無法透過匯入／客製接近的證明。紀錄應可匯出，價值不依賴資料封鎖。

| 次序 | 候選增量 | 具體行為與價值驗證 |
| --- | --- | --- |
| 1 | 每日重要變化與原因，保存當時證據 | 保存當日母體、資料／規則版本和逐條件結果，呈現新增、退出、接近門檻、待確認及缺資料。例：今天首次入選是因為 SMA200 連續上升滿一個月；若原因其實是資料補齊，必須明說。以日期重現和實際每日檢視時間驗證價值。 |
| 2 | 個人觀察／略過理由與全部候選追蹤 | 一鍵標記繼續觀察／略過，可選原因；不需先串券商。追蹤所有已定義訊號（含未買入者）的後續 5／20／60 交易日價格表現和相對基準表現，記錄樣本數與未成熟窗口。未買入者的價格表現不是交易損益；紀錄缺失也不能當成主動略過。 |
| 3 | 用自己的研究歷史檢查規則是否有用 | 比較少量事先定義的規則與本人判斷，例如加入低點墊高或量比條件後，未來新樣本的結果如何。呈現分布、風險、樣本量與證據不足；若未保存被過濾候選，不能聲稱知道被排除機會的表現。先累積可靠資料，再評估個人排序或 AI。 |

三項是同一個研究流程的循序增量。若只選一個起點，建議先做「每日候選／原因快照＋觀察或略過標記」，使未來有當時就保存的證據；尚未授權開工或指定第一版範圍。

### 競品已有的能力與不應誤稱獨家之處

- [TraderSync Cypher](https://tradersync.com/support/how-can-i-access-my-insights/) 已用個人交易資料協助解讀績效與錯誤；因此交易日誌／AI 復盤本身不是獨家。
- [TrendSpider Sidekick](https://trendspider.com/product/sidekick-ai-trading-assistant) 已支援自然語言建立掃描、自訂指標、策略測試及警示；自動找形態或用語句寫條件本身不足以構成差異。
- [TradingView AI Screener](https://www.tradingview.com/support/solutions/43000785770-how-to-use-the-ai-screener/) 已將描述映射為現有條件／欄位／排序；聊天框並不保證理解本案全部低點、母體與 PR 語意。
- 上述是官方文件查核，未登入做本案同規則競品試驗；不能推論這些競品都缺少未買入標的研究，也不能因此承諾本案績效較佳。

### 先決條件與驗收邊界草案

- 先處理既有正式 PR 完整性與每日穩定運行問題；明示樣本追蹤可分開研究，不能冒充正式全母體。
- 每個訊號須記錄實際可取得時間；等待低點確認的訊號不能回填成當時已知，收盤後取得資訊也不能假定以同一收盤價成交。
- 保存當時商品範圍與分類，保留後來停牌／下市及缺資料者；後續報酬使用一致且可核對的價格／基準口徑。真實交易回測另需進出場、費用與可成交假設。
- 比較規則在觀察未來結果前固定，使用之後的新資料驗證，不以挑過去最高報酬參數當成投資效果證明。樣本不足允許沒有結論。
- 若選定實作，需先對齊 spec／plan／tasks，補正常新增與退出、資料補齊／同日修正、窗口未成熟／缺值、跨使用者讀寫邊界，以及追蹤失敗不影響網站發布等驗收和對應測試；本次沒有新增可執行行為，不建立模擬實作的測試。
- 既有第二版 YouTube／KOL 方向可延伸保存原話來源、發言時間、本人投資假設與事後核對；單純摘要不足以主張差異。這是建議延伸，不代表已交付逐字稿取得或可驗證的預測模型。
- 個人自用價值與對外商業優勢分開：前者檢查使用時間與流程適配，後者仍須驗證目標使用者、付費意願、資料權利及長期維護成本。

以上均為候選建議，未新增已確認需求、改寫既有 026 驗收或自動啟動開發。

## 2026-11-11 至 2026-11-12：歷史研究

**第一輪初篩：相似產品很多，不宜直接投入完整自建平台。** 後續已完成[逐項深入評估](alternatives-fit-assessment.md)：建議現成資料／元件加專用應用，不把任一訂閱當作全部完成。使用者現已將收盤後一小時改為完整優先、盡量快，因此 FinLab 不再因台股 18:00 標準日線更新而被時限排除，應重新比較資料完整性與實際就緒速度；尚未選定供應商。Android、台美股、三通知及其餘要求持續保留。

沒有找到官方文件能證明某個單一產品開箱即滿足全部要求，尤其是指定兩個歷史基準 swing low、個股可偏移日期的配對語意，以及本人可改的設定頁與三管道日報。這不證明市面上沒有產品，也不證明這些平台寫腳本後做不到。

## 最接近的四個候選

| 候選 | 已有、值得重用的能力 | 對本專案的重要缺口或限制 | 建議用途 |
| --- | --- | --- | --- |
| FinLab Studio | 台美股研究、中文建立可查看及修改的策略、回測、雲端更新、異動 Email | 母體仍須核對；指定低點、手機設定及三管道需客製或驗證；台股標準日線列 18:00 更新，現無一小時硬性限制，完整性與實際就緒速度仍待驗 | 策略／資料候選，完整日用前先證明完整性與就緒速度 |
| TradingView | 台美股看盤與篩選、自訂 Pine、同步多圖、警示；已有 AI Screener／Copilot | Pine Screener 有歷史及輸入限制，原生手機 App 的 screener 目前不支援；三管道完整日報與群組權限仍有缺口 | 優先重用看盤；驗證有限母體的客製 Pine 是否足夠 |
| XQ 全球贏家／XS | 台美股選股、手機內建條件調參、每日自動選股；有轉折低點與跨商品函式 | 完整桌機路線使用 Windows，Mac 需 VM；自訂 XS 的日期能否從網頁／Android 調整、能否獲准匯出三管道，尚未證實 | 台灣現成選股候選；先驗證平台與輸出介面 |
| TrendSpider | 視覺／自然語言 scanner、自訂指標、排程 Email、分享、手機執行掃描；公開範例有結果 API 路徑 | 台股母體未證實，匯入自訂標的不能進 scanner；完整手機日期編輯、特殊配對與三管道仍待驗證 | 美股候選，不直接作完整台美股替代 |

「已有能力」只表示官方描述存在，不代表已依本案條件實測；「未證實」與「官方明列限制」分開判斷。以下保留主要證據與邊界。

### FinLab Studio

- 官方已提供網頁及 macOS／Windows／Linux 桌面產品，可讓 AI 協助寫策略、回測與每日執行；不能再只把它當 Python 套件。這也是本輪建議先試它的理由。[官方 Studio](https://studio.finlab.finance/)
- 市場文件有台股、美股個股與 ETF 等市場；商品母體與對照資料仍要核對，不能把 S&P 500／NASDAQ 100 等成分股直接當成全美股。[市場文件](https://studio.finlab.finance/docs/reference/market)
- 支援價格與還原 OHLC、日期及股票篩選等程式介面，足以作為特殊條件的候選基礎；沒有找到本案完整 swing-low 配對的原生操作證據。需先寫出並核對公式，不能把「AI 能寫程式」當成正確性驗證。[資料介面](https://studio.finlab.finance/en/docs/reference/data)
- FAQ 說手機可看績效及資訊，撰寫／執行策略建議用電腦；自動更新後的訊號異動 Email 在工作日 06:00–07:00 寄送。這仍未證明每天都交付完整清單、資料到齊即盡快寄送。沒有找到原生 Notion＋LINE 交付證據。[官方 FAQ](https://studio.finlab.finance/docs/faq)
- 沒有證實其帳號分享、圖表或策略頁完整符合封閉成員唯讀模型、上下同步 K 線，以及 Android 自訂日期設定。需要實測；不能僅因有網頁或分享功能就標為全部滿足。

### TradingView

- 官方台灣市場公告確認 TPEx 股票可進入 screener；整體市場與實際股票母體仍須逐項核對。[TPEx 公告](https://www.tradingview.com/blog/tw/tradingview-17-27388/)
- Pine Screener 可使用自己的指標掃 watchlists 或 indices。當次官方文件限制最近 500 根 bar，且 `input.symbol()`、`input.time()`、`input.timeframe()` 的使用者值會被忽略，改用腳本預設；自選基準／歷史日期需驗證其他受支援輸入方式。這是 Pine Screener 限制，不能外推成一般圖表 Pine 完全不能輸入日期。[Pine Screener 規格](https://www.tradingview.com/support/solutions/43000742436-tradingview-pine-screener-key-features-and-requirements/)
- 多圖可同步時間與日期範圍，符合上下兩圖比較的方向；實際版面、方案及手機操作須確認。[圖表同步](https://www.tradingview.com/support/solutions/43000629992-how-to-sync-the-charts-of-my-layout/)
- 已有將語句轉成既有 filters 的 AI Screener，及協助產生／檢查 Pine 的 AI Copilot。自然語言選股本身已存在，不能作為本專案獨有賣點；這些功能也不保證理解本案全部語意。[AI Screener](https://www.tradingview.com/support/solutions/43000785770-how-to-use-the-ai-screener/)、[AI Copilot](https://www.tradingview.com/support/solutions/43000795131-getting-started-with-ai-copilot/)
- 官方說原生 iOS／Android App 目前不支援 screener；AI Screener 文件另稱支援 mobile devices，須分清手機瀏覽器與原生 App，不能把「手機可用」概括為完全滿足。[手機 screener 限制](https://www.tradingview.com/support/solutions/43000675385-how-do-i-find-a-mobile-screener/)
- 警示可用 Email、App 推播及 webhook；webhook 是事件通知，不代表已有每天整份名單的 Notion／LINE 報表。警示中的腳本參數也不會隨原指標設定修改自動更新。[警示說明](https://www.tradingview.com/support/solutions/43000520149-introduction-to-tradingview-alerts/)
- 可以分享 screener 設定及另存副本；是否等同本案成員與歷史結果管理仍需測試。第二輪校正：已有官方 MCP 可取行情、篩選及操作部分帳號功能，不能再把一般 API FAQ 外推為完全沒有官方程式介面。這仍未證明可供本案多人後端、任意規則、排程及再分發使用。[分享篩選器](https://www.tradingview.com/support/solutions/43000766328-how-to-share-your-screen/)、[官方 MCP](https://www.tradingview.com/mcp/docs)

### XQ 全球贏家／XScript

- 美股分析模組明列手機與桌機、組合條件、調參、回測及回溯；桌機額外提供 XS 美股欄位與 XS 選股中心。手機內建選股確有參數修改與保存流程。[美股模組](https://www.xq.com.tw/xqappus/)、[手機選股教學](https://www.xq.com.tw/learning/xq-app%EF%BC%9A%E8%B4%8F%E5%AE%B6%E9%81%B8%E8%82%A1%E6%95%99%E5%AD%B8/)
- `SwingLowBar` 能指定左右根數尋找轉折低點，`GetSymbolField` 可讀其他商品資料。這顯示客製配對有可重用的基礎；完整指定日期、個股日期偏移、資料確認與市場對齊仍待撰寫驗證，不能視為一個現成勾選項。[SwingLowBar](https://xshelp.xq.com.tw/XSHelp/?HelpName=SwingLowBar&group=TRENDFUNC)、[GetSymbolField](https://xshelp.xq.com.tw/XSHelp/?HelpName=GetSymbolField&group=FIELDFUNC)
- 官方 FAQ 說桌機程式目前使用 Windows，Mac 需 VM；企業版另有網頁入口，故也不能斷言 XQ 完全沒有 web。尚未確認 web／Android 能否完整編輯此自訂 XS 的日期參數。[Mac 支援](https://xq.com.tw/faq/b6e7ca38/)、[企業版](https://www.xq.com.tw/business/)
- 每日自動選股的官方客服於 2024-11-28 說明由伺服器運算，不需開桌機；此歷史說明限該功能，沒有證實本案資料完整後盡快交付及外接程式都能同樣執行。[官方客服答覆](https://forum.xq.com.tw/thread/%E9%81%B8%E8%82%A1%E4%B8%AD%E5%BF%83%E6%AF%8F%E6%97%A5%E8%87%AA%E5%8B%95%E5%9F%B7%E8%A1%8C%E9%9B%BB%E8%85%A6%E8%A6%81%E6%89%93%E9%96%8B%E5%97%8E/)
- 尚未找到當前原生 Notion＋Gmail＋LINE 每日全清單的證據，也未確認可用且獲准的結果輸出介面。2022 年官方論壇的「未提供外部 API」答覆較舊，不能拿來斷言 2026 年仍絕無 API。[歷史通知 API 討論](https://forum.xq.com.tw/thread/%E8%AD%A6%E7%A4%BA%E9%80%9A%E7%9F%A5%E6%98%AF%E5%90%A6%E6%9C%89%E6%8F%90%E4%BE%9B%E5%A4%96%E9%83%A8api%E4%B8%B2%E6%8E%A5/)

### TrendSpider

- Market Scanner 支援視覺條件與 AI 建立 scanner，亦可引用符合平台要求的自訂指標。Sidekick 能將自然語言轉為可檢查的 scanner 或協助寫指標，但沒有證實本案指定日期配對已是原生條件。[Scanner](https://help.trendspider.com/kb/scanner/market-scanner)、[自訂指標](https://help.trendspider.com/kb/charting/indicators)、[Sidekick](https://trendspider.com/product/sidekick-ai-trading-assistant)
- 官方市場資料主要描述美國股票與 ETF，未確認台股上市／上櫃資料。Scanner FAQ 亦說不能一次掃所有股票、合併清單上限 3,000；有圖表資料不代表全部商品都能進入 scanner。[資料來源](https://help.trendspider.com/kb/data-feeds/market-data-sources)、[Scanner FAQ](https://help.trendspider.com/kb/scanner/market-scanner-faq-markdown-html)
- 有排程掃描 Email，無符合標的時也寄送；同頁有分享及更新 scanner 的流程。這已接近部分日報／分享需求，但未證實 Notion／LINE 與本案完整權限模型。[排程與分享](https://help.trendspider.com/kb/scanner/market-scanner)
- Android／iPhone 是 companion app，可查看圖表、清單及警示等；不能因為有 App 就認定手機可完整建立和改動本案策略。[手機版說明](https://help.trendspider.com/kb/workspaces/trendspider-mobile-companion-app-introduction)

## 費用與整合判斷

| 候選 | 當次可查證的計費／權利條件 | 對選擇的影響 |
| --- | --- | --- |
| FinLab | VIP 標價 NT$888／月，最低 12 個月、按月扣款；試用期優惠另計，不能當成自由月租。首次 7 天 VIP 試用免綁卡；永久免費台股資料截至 2023 年底 | 可先試驗，免費版本身不足以驗證 2026 台股案例；AI 與排程額度依方案 |
| XQ 美股模組 | 頁面列 NT$500／月、自動續訂，該模組不提供試用 | 這只是模組費，不能直接當成全部資料、XS 與多人需求的總價 |
| TradingView | 主方案、可能額外行情與 AI Copilot 訂閱分開；最低適用方案及個人使用資格仍待核對 | 不把年付月均價當成永久月付價，也不把訂閱當資料 API 授權 |
| TrendSpider | 掃描數量、排程及 AI 用量受方案限制，額外服務可能另外計費 | 沒有以最低廣告價計算完整需求總成本；台股覆蓋未確認前不優先購買 |

價格來源：[FinLab 方案](https://finlab.finance/pricing)、[XQ 模組與續訂規則](https://www.xq.com.tw/xqappus/)、[TradingView 方案](https://www.tradingview.com/pricing/)、[TrendSpider 方案](https://trendspider.com/pricing/)。此表是查詢快照，不是購買或自動續約指示。

FinLab 當次條款第 5 節明示其財經資料可用於自己的商業產品／服務，對外使用標示 FinLab 資料來源；不能誤稱一般財經資料一律不得商用。帳號及網站軟體權利另計，同帳號最多三台裝置／瀏覽器，且不能提供帳密讓朋友共用。多人各自操作平台，與自己的服務使用資料，是不同的整合路線；實際欄位與使用範圍仍應在採用前核對。[FinLab 條款](https://finlab.finance/terms)

目前沒有個人可接受支出、維護工時或完整部署估算，因此不報自建／購買可節省多少百分比。自建成本還包含資料、通知、雲端、帳號與安全維護，不能只和單一訂閱費比較。現成平台的安全也未在本輪接受獨立稽核。

## 是否值得繼續做

| 路線 | 何時合理 | 本輪建議 |
| --- | --- | --- |
| 直接使用現成軟體 | 現成計算及操作已夠用，或使用者願意調整部分手機／通知門檻 | 值得先驗證；不能擅自視為原需求已全部滿足 |
| 現成資料／平台加必要客製 | 特殊規則可放在既有平台，且有適用輸出及資料權利，缺口主要是設定、成員權限和報表 | 目前優先評估，能否省工仍取決於實際介面與測試 |
| 完整自建 | 重要規則、母體、資料歷史、操作或權限需求經驗證仍無法滿足，且長期價值足以負擔維護 | 目前證據不足以支持直接全面投入；保留為驗證後選項 |

對本人與朋友 5–10 人自用，主要價值是能否穩定省下每日操作；不必以市場上完全沒有同類產品為前提。若未來要販售，競品差異、目標客群、付費意願及取得成本仍未驗證；「自然語言＋選股＋通知」本身不足以證明商業機會。

第二版的影片摘要也有現成能力：Google 的 NotebookLM／Gemini Notebook 可匯入符合條件的公開 YouTube 字幕並摘要。這不等同自動追蹤 KOL 全頻道、股票映射與每日通知都已完成，仍須另查及驗證整合價值。[Google 官方來源與摘要說明](https://support.google.com/gemininotebook/answer/16215270)

## 建議先做的替代驗證

這是第一輪提出、尚未執行的驗證方案，不是已完成試用。第二輪已改以[資料時效與同規則核對](alternatives-fit-assessment.md)為先決證據，不再把優先試用 FinLab 當成完整日用的推薦；不必同時付費訂閱所有平台。

1. 將本案 swing-low 規則寫成可核對範例，再使用同一組已收盤資料比較平台結果；PR 公式尚未定義，不把任何現成 RS／RSI 欄位當成已滿足 PR > 80。
2. 以有限的台股上市／上櫃、美股及 QQQ 代表樣本，核對指定歷史日期、個股日期偏移、平手／缺資料／確認延遲與禁止未來資料。樣本通過不代表全市場與所有基準通過。
3. 本人修改兩個低點、重開仍沿用、可取消；另驗證網頁及 Android 的實際入口。內建策略調參與任意自訂腳本調參分開測。
4. 查清可用且獲准的結果輸出介面，再測每天三管道同一份清單、零檔、休市、部分失敗與補送。不能用爬取畫面或共用帳密取代必要介面。
5. 驗證 5–10 人各自設定、他人唯讀與私人帳號邊界，並列出真正欠缺且使用者仍認為必要的功能。
6. 以實測缺口和訂閱／資料／維護成本，選直接使用、局部客製或完整自建。若現成已足夠，就保留規格作驗收紀錄，不因已有文件與原型便繼續擴建。

既有[需求摘要](requirements-summary.md)、[設定頁規格](../specs/001-benchmark-low-settings/spec.md)與原型保留；本研究沒有取消需求、替使用者改預設、選定供應商或購買服務。
