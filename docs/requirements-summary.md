# 現行產品需求摘要

> 僅保留現行有效需求；開發進度、測試基線與部署狀態請見 [development-handoff.md](development-handoff.md)，細部驗收規格見 [025 規格](../specs/025-full-market-verification/spec.md) 與 [026 規格](../specs/026-daily-screener-website/spec.md)。

## 1. 帳號與資安邊界

- 第一版供本人與少數授權成員使用；所有看盤、圖表、族群與 API 皆強制登入驗證、嚴格 CSRF、登入失敗鎖定與 `private, no-store` 回應頭，無 Django Admin 例外。
- `ScreenerPreset`（篩選組合）與 `Watchlist`（個人自選清單）嚴格隔離至 `owner` 本人讀寫。
- 免費行情（Fugle／Massive／FinMind）僅供個人研究自用：`settings.production` 預設維持 `demo`；雲端私人自用須顯式使用 `settings.private_cloud` 並啟用 `STOCK_REPORT_PRIVATE_OWNER_USE=1`。憑證、私鑰與 `data/local/` 永不進 Git。

## 2. 市場母體與計算口徑

- **台股（TW）**：納入全部現役上市、上櫃、創新板、興櫃與上市／上櫃 ETF（加權指數 `IX0001` 僅作基準不入排）。
- **美股（US）**：依元大投資先生複委託範圍納入 `XNAS`、`XNYS`、`XASE`、`ARCX`、`BATS` 之 `CS`、`ADRC`、`OS`、`ETF`、`ETV`、`ETS`、`ETN`、`FUND`、`SP`、`PFD`；排除 `WARRANT`、`UNIT`、`RIGHT`、美國 OTC 及 `> 2x` 正向／`> 1x` 反向槓桿 ETP（保留 `≤ 2x` 正向、`≤ 1x` 反向與超短債固定收益）。
- **主 PR 混排＋純個股對照**：台美分開計算，各市場**主 PR（1–99）**以全體納排商品為共同分母（以 63/126/189/252 交易日累積報酬按 `40/20/20/20` 加權，驗證短歷史採 `partial-rs-v1` 歸一化，精確 `Fraction` 計分與 `ROUND_HALF_UP`），並於網站、`.xlsx` 與摘要並排顯示**純個股 PR（對照）**（僅計普通股／ADR／REIT）。
- **RS 線與均線**：RS 線為個股純資本事件還原價 ÷ 同市場基準（`IX0001`／`QQQ` 或自選基準），檢查 252 交易日新高與近 63 日創高紀錄；`close > SMA50/150/200` 與 `SMA50/150/200` 兩兩比較各自獨立、嚴格大於，並含趨勢模板條件（`SMA200` 連續 21 日嚴格遞增、距 52 週低點 ≥ +25%、距 52 週高點 25% 以內）。
- **缺漏不造假**：零成交、缺日、停牌、未釐清上市日一律維持未知（`None`），絕不前值填補、絕不以 `first_bar` 推定上市日。

## 3. 族群分類與強勢統計

- 採「大類／中類／小類」三層結構（含生技細分、銀行／券商／FinTech、SaaS／AI／雲端、金屬、醫材、台股電腦週邊／光電／保健食品子鏈與美台主題式 ETF 分類），允許單股多標籤歸屬並保留分類來源／版本，上層統計依代碼去重。
- 族群強勢綜合分數為 `0.5 × (強勢股比例 × 100) + 0.5 × 平均 PR`（強勢股：`PR > 80` 且 `close > SMA50 > SMA150 > SMA200`），僅納入有效成分 `>= 5` 檔的族群並揭露覆蓋率。

## 4. 響應式看盤網站

- 支援電腦與手機響應式瀏覽：統一深色終端介面與精簡單列資訊頭、單視窗／上下雙視窗獨立選股與同步時間軸、成交量＋20MA、線性／對數刻度、預設鎖定下方基準與手機單手操作列、三段式標籤密度切換。
- 支援全套分組折疊篩選條件與億／百萬快捷單位按鈕（[screener-filter-catalog.md](egm/screener-filter-catalog.md)，含當日漲跌幅 `return_1`、`ATR%`、12 種排序、`Minervini` 快速預設與族群關鍵字快搜）、兩日期相對強弱比較（`/screener/rs-compare/`，保留 `/screener/lows/`）、跨台美共用草稿與帳號私有 `ScreenerPreset`、以及個人自選觀察清單（`/watchlists/`、一鍵收藏與 UTF-8 BOM + 防公式注入之 CSV 匯出）。
- 動能選股新增可獨立啟用的「收盤創近 k 日新高」與「波動收縮」。收縮可調算法、近期與基準區間、兩段間隔、略過末端天數和最低收縮幅度，可先檢查突破前的整理，再與當日新高、量比、PR 等條件取交集。確認需求為可自訂的兩個網站條件，數值預設與算法為本版設計選擇，詳見 [026 驗收](../specs/026-daily-screener-website/spec.md)。
- 2026-12-18 確認方案 C。選股器可選「日均真實波幅」納入跳空，另可獨立限制「近期區間振幅」，兩者同開時取交集。保留原兩種算法、私人設定與動能追蹤口徑，詳細驗收見 026 第 15–17 點。
- 動能交易流程使用各市場可編輯的「整理觀察池」及「今日突破股」預設，從新版上線開始保留逐日進出與原因、未來 5／10／20 個交易日的評估與缺值。必須能確認名單在次交易日收盤前已留存，才計入假設進場績效。遲到名單留在每日紀錄。先核對母體、股本事件、零成交改寫與報表版本一致，再發布至 Railway。詳見 [026 規格](../specs/026-daily-screener-website/spec.md)。
- 台股市值每日順手抓取免費證交所／櫃買公司股本 OpenAPI 並與美股同採「最新已知股本／還原價比例 × 當日收盤價」滾動計算每日市值（保留 `market_cap_shares_as_of` 基準日）。
- 獨立 `/sectors/` 強勢族群統計頁可直接點擊跳回對應清單。

## 5. 每日自動化與雲端一體化

- 台股每日自動核對交易所股本事件，按股票、事件日和公告明細驗證。還原限事件前交易日，不含普通現金股利。缺明細或有衝突時保留先前證據並暫停相關訊號，不以參考價推算股數。

- **預設純網站模式（`delivery_mode: "web_only"`）**：每日盤後增量同步、原子切換 `daily-web-bundle.sqlite3` 並產出 `.xlsx` 即完成；Telegram／Gmail／LINE／Notion 推播退居可選通道，單一失敗不阻擋網站與其他通道。
- **雲端免 Mac 部署與本機每日同步**：單一容器（`Dockerfile` 鎖定 `uv.lock` + `Caddy` 啟用 `encode zstd gzip` 與 `/static/*` `Cache-Control: no-cache` + PID 1 `SIGTERM/SIGINT` 優雅停機 + 台北時間 `09:30`／`15:30`／`17:30` 排程，全年涵蓋美股冬／夏令 `20:15 America/New_York` EOD 門檻）運行於 Railway（Singapore + `/data` Volume）或亞洲 VPS，作為單一外部行情抓取來源以避免免費 API 金鑰併發衝突；支援輕量版本輪詢 `/screener/version/` 與 HTML 殼層快查、非阻斷延後、美股拆股按追蹤母體過濾、美股跨日個股明細按需刷新（`metadata-overrides.json`）、台股連續 `fugle_404` 下市股減量與品質落後警示、建置前後自動清理過期暫存 `outputs/runs/*/daily-web-bundle.sqlite3` 與失敗殘留檔（即便 `held_*` 未發布亦不累積暫存 SQLite，同時保護舊 `.xlsx` 與 `daily-sources/` 直至 `published_local` 才清理過期來源並預設留 2 份）、來源未變時跳過無謂重建（已發布回 `unchanged_retained`、未發布 `held_*` 亦依指紋短路免重複建置）、開機偵測版本或已就緒 `current-sources.json` 日期超前時自動背景離線 `startup_rebuild`、以及歷史回退發布防線（`held_history_regression` ＋安全 `regression_summary`，對真實成交／收盤序列與基準指數維持零容忍，排除非基準標的 `source_volume=True` 且 `volume=0` 之預掛棒被上游撤除的假性回退（同時於 K 線序列化保留 `0 < volume < 1` 之已驗證正小數成交量如反向拆股或碎股，不得四捨五入為 `0` 而誤判為零成交；原始列 `close <= 0` 未使用時不標記 `source_volume=True`），允許單市場有界 `<= 5` 檔之非基準同代碼改制重掛牌在已驗證 `new_listed_on > old_listed_on` 且 `>= new_listed_on` 無缺棒時豁免舊法人歷史棒，並區分現役缺 K 與台／美股有界自然下市）。本機 Mac 透過 `launchd` 定時執行 `railway_sync`（台北時間 `10:00`／`16:00`／`18:00`／`20:30`，以短效可撤銷並驗證 GraphQL 刪除結果之 SSH 金鑰增量同步原始快取、離線重建成功後才標記已同步並清理舊快取），確保本機與 Railway 資料每日更新且完全同步，絕不覆蓋會員資料庫或憑證。

## 6. AI Agent 純唯讀 MCP 擴充與後續方向

- **雲端純唯讀 MCP Server 與無狀態看盤深連結（[027 規格](../specs/027-readonly-mcp-server/spec.md)、[串接指南](integrations/hermes-mcp-setup.md)）**：於正式機提供預設關閉（未設 `STOCK_REPORT_MCP_TOKEN` 回 `404`）、常數時間 Bearer 金鑰保護與滑動視窗限流之 100% 純唯讀 `POST /mcp` 與 `/mcp/` 端點（8 個唯讀工具、0 寫入工具、`?mode=ro` 物理隔離與 `web/db.sqlite3` 完全分離；另支援 `python -m daily_stock_report.mcp_server --demo` 離線合成資料模式）及 `/screener/` 無狀態深連結（`symbols`、`label`、通用 `filters`、`rs_*` 與頂部預設隱藏之一鍵返回提示條，不覆蓋既有草稿），動態題材表由雲端 Hermes 端維護並以代碼陣列傳入篩選。
- 市場或族群預設選股的 MCP 結果連結也以無狀態檢視開啟，沒有成分的篩選條件顯示零筆。雙日期 RS 連結使用相同的精確門檻，增幅相同時依強勢條件、有效 PR 與固定的代碼順序排列。
- 自然語言條件沙盒早期 Swing Low 語意使用例（[natural-language-examples.md](natural-language-examples.md)）。
- 第二版 YouTube／Podcast KOL 逐字稿自動化管線（目前由雲端 Hermes 端結合公開 RSS／搜尋擷取並呼叫唯讀 MCP 查核）。

## 7. 開發協作規範

- 實作遵循 [constitution.md](../.specify/memory/constitution.md) 與 [AGENTS.md](../AGENTS.md)：TDD／行為測試、小增量 Git 追蹤、每次對話與階段更新接力文件；**任何新的程式碼重構須事前提出範圍並取得本人明確同意**。

## 8. 履歷作品集交付

- 面試版發佈至獨立公開 GitHub 倉庫，使用獨立的 Git 歷史。交付精選程式碼、測試、CI 設定及可在本機執行的合成資料 Demo。
- README 以繁體中文為主、附英文摘要，面向企業 AI 應用工程師職缺。說明資料品質、權限、失敗隔離、測試與 AI 協作開發，並據實描述正式網站的計算方式。
- 公開版以明確檔案清單輸出，排除正式行情、會員資料、憑證、私有部署資訊、內部交接文件與原專案歷史。驗收包含公開 README／原始碼瀏覽，以及免行情金鑰之合成 Demo 和測試執行。
