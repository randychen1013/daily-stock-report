# 現成工具與自建必要性評估

查詢日期：2026-11-11 至 2026-11-12（Asia/Taipei）；完成日期：2026-11-12。範圍：目前已確認的第一版需求，另簡查第二版 YouTube 摘要。方法：官方產品、說明文件、價格與條款查核；沒有註冊、付費、登入試用、執行策略或驗證真實行情。這是市場替代性研究，不是新增一次 EGM Goldfish 審查。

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
