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

- 採「大類／中類／小類」三層結構，允許單股多標籤歸屬並保留分類來源／版本，上層統計依代碼去重。
- 族群強勢綜合分數為 `0.5 × (強勢股比例 × 100) + 0.5 × 平均 PR`（強勢股：`PR > 80` 且 `close > SMA50 > SMA150 > SMA200`），僅納入有效成分 `>= 5` 檔的族群並揭露覆蓋率。

## 4. 響應式看盤網站

- 支援電腦與手機響應式瀏覽：單視窗／上下雙視窗獨立選股與同步時間軸、成交量＋20MA、線性／對數刻度、預設鎖定下方基準與手機單手操作列、三段式標籤密度切換。
- 支援全套篩選條件（[screener-filter-catalog.md](egm/screener-filter-catalog.md)）、兩日期相對強弱比較（`/screener/rs-compare/`，保留 `/screener/lows/`）、跨台美共用草稿與帳號私有 `ScreenerPreset`、以及個人自選觀察清單（`/watchlists/` 與一鍵收藏）。
- 獨立 `/sectors/` 強勢族群統計頁可直接點擊跳回對應清單。

## 5. 每日自動化與雲端一體化

- **預設純網站模式（`delivery_mode: "web_only"`）**：每日盤後增量同步、原子切換 `daily-web-bundle.sqlite3` 並產出 `.xlsx` 即完成；Telegram／Gmail／LINE／Notion 推播退居可選通道，單一失敗不阻擋網站與其他通道。
- **雲端免 Mac 部署與本機每日同步**：單一容器（`Dockerfile` + `Caddy` + 台北時間 `08:30`／`15:30`／`17:30` 排程）運行於 Railway（Singapore + `/data` Volume）或亞洲 VPS，作為單一外部行情抓取來源以避免免費 API 金鑰併發衝突；支援美股 EOD 開放門檻（美東 `20:15`）、非阻斷延後、美股跨日個股明細按需刷新（`metadata-overrides.json`）、雲端匯入前置檢查與歷史回退發布防線（`held_history_regression` ＋安全 `regression_summary`，區分現役缺 K 與有界美股正常下市）。本機 Mac 透過 `launchd` 定時執行 `railway_sync`（台北時間 `09:00`／`16:00`／`18:00`／`20:30`，以短效可撤銷 SSH 金鑰增量同步原始快取並離線重建驗證相同 `snapshot_id`），確保本機與 Railway 資料每日更新且完全同步，絕不覆蓋會員資料庫或憑證。

## 6. 後續長期方向（未納入目前實作）

- 自然語言條件沙盒（[natural-language-examples.md](natural-language-examples.md)）。
- 第二版 YouTube KOL 逐字稿重點整理（Gemini）。

## 7. 開發協作規範

- 實作遵循 [constitution.md](../.specify/memory/constitution.md) 與 [AGENTS.md](../AGENTS.md)：TDD／行為測試、小增量 Git 追蹤、每次對話與階段更新接力文件；**任何新的程式碼重構須事前提出範圍並取得本人明確同意**。
