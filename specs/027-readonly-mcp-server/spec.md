# 雲端純唯讀 MCP Server 與無狀態看盤深連結規格（方案甲）

- **日期**：2026-12-07（Asia/Taipei）
- **部署基線**：Railway 正式站已部署 `ade72bf`。正式 MCP 端點預設關閉，Bearer 啟用與實際 Hermes 客戶端驗收另行記錄。
- **前置基線**：依賴 [025 規格](../025-full-market-verification/spec.md) 與 [026 規格](../026-daily-screener-website/spec.md) 已上線之每日 SQLite 快照（`daily-web-bundle.sqlite3`）、排程狀態檔（`daily-update-status.json`）與響應式看盤網站（`/screener/`）。

---

## 1. 目標與設計原則（只增不減、100% 純唯讀）

在不依賴本機 Mac、不新增外部第三方 Python 套件、不執行任何資料庫 Migration、且**絕對不開放任何寫入介面**的前提下，於既有雲端正式機（Railway）擴充標準 **MCP（Model Context Protocol）純唯讀服務端點** 與 **看盤頁無狀態 URL 深連結（Stateless Deep Link）**，供部署於獨立雲端環境的 **Hermes Agent**（或其他相容 MCP 客戶端）安全串接，完成以下三項核心應用：

1. **自然語言複合選股與一鍵進站看盤**：由 Hermes 將自然語言轉為結構化篩選條件或兩階段日 K 精算（如波動率收縮 VCP），呼叫正式機純唯讀計算並回傳帶條件／代碼的 `/screener/` 網址，點開即可檢視雙視窗 K 線並混用網站原有篩選器。
2. **動態題材（如低軌衛星、CPO、BBU）跨系統無損協作（方案甲）**：
   - **動態題材對應表存放於 Hermes 自身的持久化資料夾（`/opt/data/`）**，由 Hermes 負責聯網蒐集與增量合併維護（預設新增新股、保留未提及舊股，僅明確指定時移除）。
   - **股票正式機維持 100% 絕對純唯讀（0 寫入工具）**：外部任何程式或 Agent 均不可能透過 MCP 新增、修改或刪除正式機上的任何檔案或資料庫內容。
   - 選股與看盤時，Hermes 將題材成分股代碼陣列 `symbols` 傳入正式機 `screen_stocks` 進行確定性量化過濾，並透過 `/screener/?market=...&symbols=...&label=...` 無狀態網址將名單與標籤帶入看盤頁。
3. **每日 KOL 題材查核與排程維運診斷（RCA）**：爬影片字幕／搜尋新聞完全由雲端 Hermes 端執行（正式機維持 **0 爬蟲程式碼**）；正式機僅提供唯讀代碼模糊對齊、技術結構查驗與資料管線異常狀態（如 `held_history_regression`）根因讀取。

---

## 2. 資安、權限與資料隔離邊界

1. **預設關閉（Fail-Closed）與常數時間金鑰驗證**：
   - 新增遠端端點同時接受 `POST /mcp` 與 `POST /mcp/`（避免無斜線 `POST` 遭 `301` 重導向遺失請求內容）。
   - 若環境變數 `STOCK_REPORT_MCP_TOKEN` 未設定、為空白或長度小於 `32` 字元，端點一律回傳 `404 Not Found`（預設不對外暴露）。
   - 啟用時僅接受 HTTP Header `Authorization: Bearer <token>`，以 `hmac.compare_digest` 執行常數時間比對；缺漏或錯誤一律回傳 `401 Unauthorized`（附 `WWW-Authenticate: Bearer`），**嚴禁退回使用瀏覽器 Session Cookie 驗證**（徹底消除 `@csrf_exempt` 下之跨站請求偽造風險）。
   - 非 `POST` 方法（如 `GET`、`PUT`、`DELETE`）依 MCP Stateless Streamable HTTP 規範一律回傳 `405 Method Not Allowed`（附 `Allow: POST`）。
   - 請求大小嚴格限制 `<= 65,536` bytes，強制檢查 `application/json` UTF-8 編碼、禁止重複 JSON key 與 `NaN`/`Infinity` 常數。
   - **防拖慢看盤之速率限制（Rate Limiting）與快取**：因正式機 Gunicorn 採精簡 `2 workers × 4 threads` 與看盤網站共用資源，全市場 `compare_relative_strength` 內建有界記憶體 LRU 快取（上限 16 組，相同快照與參數 0ms 回應），且 `/mcp/` 內建滑動視窗限流（一般查詢每分鐘上限 `60` 次、未命中快取之全市場 RS 比較每分鐘上限 `30` 次），超額立即回傳 `429 Too Many Requests`（附 `Retry-After`），兼顧多步平行分析流暢度與看盤服務保護。
2. **三層物理唯讀防禦（Defense in Depth）**：
   - **介面層**：僅暴露 8 個固定商業語意之唯讀查詢工具，不提供任何檔案寫入、資料表變更、Raw SQL 查詢、Shell 執行或觸發外部行情 API（Fugle／Massive）抓價之工具。
   - **引擎層**：所有對 `daily-web-bundle.sqlite3` 的存取一律複用 `_connect_readonly`（拒絕 Symlink 並強制以 `file:...?mode=ro` URI 唯讀開啟）。
   - **資料層**：完全不連接會員資料庫 `web/db.sqlite3`（帳號、密碼雜湊、私人 `ScreenerPreset` 與私人 `Watchlist` 100% 物理隔離），亦不讀取 `market-data-credentials` 目錄；狀態診斷僅讀取經過安全過濾之 `daily-update-status.json`，絕不在回應中洩漏伺服器內部絕對路徑或機密環境變數。
3. **雙棲傳輸支援（雲端正式機 HTTP ＋ 本機／面試離線 `stdio`）**：
   - 同一套核心模組 `src/daily_stock_report/mcp_server.py` 同時支援：
     - **雲端正式機**：透過 `webapp/mcp_views.py` 提供標準 Stateless Streamable HTTP JSON-RPC 2.0（通知訊息如 `notifications/initialized` 回 `202 Accepted`）；並嚴格檢查 `bundle_mode_enabled()`，當 `STOCK_REPORT_OUTPUT_DIR` 未配置或處於 `demo` 模式時安全回傳合成資料或結構化 `source_not_configured` 錯誤，絕不因 `None` 路徑拋出 `500` 例外。
     - **CLI／面試離線展示**：直接以 `python -m daily_stock_report.mcp_server --demo`（`stdio` JSON-RPC 2.0）執行，**完全不修改 `pyproject.toml` 與 `uv.lock`**，確保 CI `uv sync --locked` 與 Railway `Dockerfile` `uv sync --frozen` 零鎖版失敗風險。

---

## 3. 純唯讀 MCP 工具清單（共 8 個工具，0 寫入）

所有工具回傳之數值與布林指標皆嚴格遵守**三值邏輯（`true` / `false` / `null`）**：歷史交易日不足或停牌缺值一律維持 `null`，絕不補 `0`、不前值填補、不誤轉為 `false`，並於每次回應附帶實際市場交易日 `as_of` 與快照版本 `source_id`。

| # | 工具名稱 | 輸入參數重點 | 唯讀輸出與用途 |
| :--- | :--- | :--- | :--- |
| 1 | `get_pipeline_status` | 無（或選填 `market`） | 讀取快照 `meta` 與 `daily-update-status.json`：回傳台美最新交易日 `as_of`、`source_id`、`is_demo`、`is_full_market_complete`、`ranking_status`、基準標的近期波段高低點日期摘要，以及最新排程狀態（含 `held_history_regression` 與 `regression_summary` 供自動 RCA 診斷）。 |
| 2 | `describe_screener_schema` | `market`（`TW` / `US`） | 回傳全部 30+ 個預計算指標欄位定義（如 `eff_pr`、`equity_eff_pr`、`distance_sma50`、`sma200_slope`、`rsi14`、`macd_histogram`、`atr14_pct`、`volume_ratio20`、`avg_turnover20`、`market_cap` 等）、允許運算子、快速模式、12 種排序鍵與三層官方族群清單，供 Hermes 自動組裝複雜條件。 |
| 3 | `get_top_sectors` | `market`、`level`（`major`/`middle`/`small`）、`top_n`（1–50） | 回傳當日強勢官方族群排行（有效檔數、強勢股數、強勢比、平均 PR、綜合強勢分）與對應 `/screener/` 族群深連結。 |
| 4 | `resolve_stocks` | `market`、`queries`（代碼或中英文名稱片段陣列，上限 50 筆） | 批次模糊對齊股票代碼與名稱（解決 KOL 口語簡稱、字幕同音錯字，並供 Hermes 將動態題材存入自身筆記本前校驗代碼真實存在於有效母體），回傳標準 `symbol`、`name`、`kind`、`exchange` 與所屬官方細分族群。 |
| 5 | `get_stock_detail` | `market`、`symbols`（上限 30 檔） | 回傳指定個股完整確定性指標（收盤價、多週期報酬、混排 PR 與純個股 PR、50/150/200 MA 數值／乖離／斜率、Minervini 各子項、RSI、MACD、ATR%、量比、成交值、市值、三層族群路徑）與單股看盤深連結。 |
| 6 | `screen_stocks` | `market`、`kind`、`mode`、`sector_id`、`symbols`（選填代碼白名單，上限 300 檔，供傳入動態題材成分股）、`exclude_symbols`、`filters`（通用 `[{key, op, value}]` 陣列，上限 80 條）、`sort_by`、`label`（選填顯示名稱，如 `低軌衛星`）、`limit`（1–100） | 以與網站前端完全一致的確定性規則過濾並排序，回傳命中總數、前 `limit` 檔指標摘要，以及**可直接點開看盤的無狀態 `/screener/` Deep Link URL**（環境變數 `STOCK_REPORT_PUBLIC_BASE_URL` 設定網域，未設時預設 `http://127.0.0.1:8000`）。 |
| 7 | `compare_relative_strength` | `market`、`benchmark`（預設 `IX0001`/`QQQ`，可填任意同市場代碼如 `2330`/`NVDA`）、`first_date`、`second_date`、`lookback_days`（預設 60）、`min_gain_pct`、`require_non_decline`、`symbols`、`sector_id`、`filters`、`limit` | 若未提供起訖日期，回傳基準近 `lookback_days` 內之近期波段高低點交易日供確認；若已提供有效交易日且指定 `symbols`（上限 300 檔），**僅讀取該批代碼之日 K 計算 RS 增幅**（避免無謂掃描全市場 1.2 萬檔消耗 CPU），未指定 `symbols` 時複用 `load_bundle_rs_comparison`，附帶 `/screener/` RS 比較深連結。 |
| 8 | `get_stock_candles` | `market`、`symbols`（**上限 200 檔**）、`bars`（10–120，預設 60） | 批次唯讀取出候選股最近 `bars` 根交易日之原始 OHLCV 與還原收盤價序列（單次支援最高 200 檔，涵蓋多頭行情下完整初篩強勢股池且維持毫秒級低記憶體回應），供 Hermes 於「初篩漏斗後」在自身 Python 沙盒精算未預先內建的新指標（如**波動率收縮 VCP**、布林通道壓縮、特殊 K 線型態），免修改正式站程式碼即可研發新策略。 |

---

## 4. 看盤網站 `/screener/` 無狀態深連結（Stateless Deep Link）規格

維持既有 `/screener/` 所有預設行為、草稿記憶與 API **零刪減、零相容性破壞**，純新增解析以下選用網址查詢參數（Query Parameters）：

1. **支援參數**：
   - 既有參數保留：`market`（`TW`/`US`）、`sector`（官方族群 ID）、`symbol`（初始上方 K 線標的）。
   - 新增選用參數：
     - `symbols`：逗號分隔之有效股票代碼清單（最多 300 檔，例如 `symbols=3491,2313,6285,2367`），將左側候選清單限定於此組代碼集合，**同時完全保留右側所有篩選器（均線、PR、模式、排序、雙日期 RS）在該集合上繼續互動疊加篩選的能力**。
     - `label`：選填純文字標題（最長 40 字元，移除控制字元並嚴格以 DOM `textContent` 渲染防範 XSS），於清單上方提示目前正在檢視外部傳入清單（例如 `外部清單：低軌衛星`）並附「清除外部清單」按鈕一鍵恢復全市場瀏覽。
     - `kind`、`mode`（`all` / `strong` / `minervini` / `rs_high` / `aligned`）、`sort`（12 種排序）、`min_pr`（快捷設定 `eff_pr >= N`）與 `filters`（JSON 字串化之 `[{key, op, value}]` 條件陣列，經既有 `sanitizeScreenerDraft` 白名單校驗）。
     - `rs_bench`、`rs_first`、`rs_second`、`rs_min_gain`、`rs_non_decline=1`：存在且合法時，自動帶入並觸發雙日期相對強弱比較。
2. **不污染既有草稿鐵律（`skipDraftSave`）**：
   - 當網址包含任何上述新增外部篩選參數時，該次頁面載入**僅作單次無狀態檢視**，優先於瀏覽器 `localStorage` 草稿與帳號預設 `ScreenerPreset` 套用，且**絕不自動覆寫使用者原本儲存的 `localStorage` 草稿或後端 `ScreenerPreset`**。
   - 當網址未帶任何新增外部篩選參數時，100% 走既有初始化流程，行為分毫不變。
   - **醒目手機提示列與 ES Module 快取一致性防線**：於左側股票清單上方新增一條**預設 `hidden` 隱藏**之輕量提示列（`#external-filter-banner`，顯示如 `外部清單：低軌衛星` 與「✕ 返回全部」一鍵清除按鈕；無外部參數時完全隱藏不影響既有版面），並將網址條件轉為既有 `applyConfig()` 標準設定物件套用；凡更新 `chart-model.mjs` 匯出介面時，**必須同步升版所有內部 `.mjs` 之 `?v=` 查詢字串（`screener.mjs`、`chart-renderer.mjs`、`chart.mjs`、`watchlists.mjs`）**，杜絕瀏覽器讀取舊快取子模組引發 `SyntaxError` 白屏。
   - 若使用者點擊連結時剛好超過 1 小時登入時效，經 `/login/?next=...` 重新登入後，既有 `next` 隱藏欄位會將完整深連結參數原封不動導回看盤頁。

---

## 5. Hermes 端配套交付物（本專案內附範本與設定指南）

於本專案純新增文件與範本（不在正式機容器內安裝或運行 Hermes）：
- `docs/integrations/hermes-mcp-setup.md`：說明 Railway `STOCK_REPORT_MCP_TOKEN` 與 `STOCK_REPORT_PUBLIC_BASE_URL` 設定方式、雲端獨立 Hermes 容器掛載 `/opt/data` Volume 與 `~/.hermes/config.yaml` 連線設定，以及雲端機房 IP 擷取 YouTube RSS／搜尋摘要之防封鎖做法。
- `docs/integrations/hermes-skill-daily-stock/SKILL.md`：可直接放入 Hermes `~/.hermes/skills/` 的標準技能檔，明訂：
  1. **防幻覺與三值邏輯護欄**（必先呼叫工具、標註行情日、`null` 維持資料不足不補 `0`）。
  2. **動態題材本地維護規則**（於 Hermes 自身空間維護 `themes.json`，寫入前必呼叫 `resolve_stocks` 驗證母體代碼，預設採增量合併保留舊股、不因單集未提及而誤刪，查詢時把代碼傳給 `screen_stocks(symbols=..., label=...)`）。
  3. **未內建新指標（如波動率收縮 VCP）兩階段漏斗 SOP**（先 `screen_stocks` 初篩強勢股 → `get_stock_candles` 拉日 K 自算 → 組裝 `/screener/?market=...&symbols=...&label=...` 回傳看盤連結）。

---

## 6. BDD 驗收情境（Acceptance Criteria）與測試要求

每項變更均採 **TDD（先寫失敗測試，再實作通過）**，並確保既有後端測試與前端測試 100% 通過不退化：

1. **情境 1 — 預設關閉與金鑰驗證邊界**
   - **Given** `STOCK_REPORT_MCP_TOKEN` 未設定或長度 `< 32`；**When** 呼叫 `POST /mcp/`；**Then** 回傳 `404`。
   - **Given** 已設定有效 `STOCK_REPORT_MCP_TOKEN`；**When** 未帶 `Authorization`、帶錯 Token、或僅帶已登入瀏覽器 Session Cookie 呼叫 `POST /mcp/`；**Then** 回傳 `401` 且不執行任何工具。
   - **Given** 已設定有效 Token；**When** 發送 `GET /mcp/`；**Then** 回傳 `405` 且含 `Allow: POST`。
2. **情境 2 — 100% 物理唯讀與資料庫隔離**
   - **Given** 透過 `/mcp/` 或 `stdio` 呼叫 `tools/list`；**When** 檢視所有暴露工具；**Then** 僅含上述 8 個唯讀工具，無任何寫入或外部網路抓價工具，且底層 SQLite 連線若嘗試執行 `INSERT`/`UPDATE`/`DELETE` 必遭 SQLite `OperationalError (readonly database)` 阻擋。
3. **情境 3 — 複合選股、動態題材代碼過濾與三值邏輯保留**
   - **Given** 合成或測試快照中含多頭強勢股與歷史未滿 200 日之新股；**When** 呼叫 `screen_stocks`（含 `symbols` 白名單、`filters` 陣列與 `label="低軌衛星"`）及 `get_stock_detail`；**Then** 篩選結果與前端 `filterScreenerStocks` 完全一致，新股之 `sma200` 與 `price_above_sma200` 嚴格回傳 `null`（不為 `0` 或 `false`），且回傳正確編碼的 `/screener/` Deep Link。
4. **情境 4 — 任意基準相對強弱、批次日 K 邊界與速率限制保護**
   - **Given** 快照含基準與多檔個股日 K；**When** 呼叫 `compare_relative_strength`（含指定 `symbols` 快速路徑、全市場路徑與快取命中）與 `get_stock_candles`；**Then** 計算結果精確一致，當 `symbols` 超過 200 檔或 `bars` 超出 `10–120` 範圍時回傳明確參數錯誤，且當請求頻率超過上限時回傳 `429` 不拖垮看盤服務。
5. **情境 5 — 管線異常根因診斷（RCA）與機密不外洩**
   - **Given** `daily-update-status.json` 處於 `held_history_regression`（如模擬 `IVEA` 缺棒摘要）；**When** 呼叫 `get_pipeline_status`；**Then** 完整回傳線上保留快照 ID、異常狀態碼與 `regression_summary`，且不含任何伺服器路徑或憑證欄位。
6. **情境 6 — 前端 `/screener/` 無狀態深連結與原草稿保護**
   - **Given** 瀏覽器原本存有一份 `localStorage` 草稿；**When** 開啟帶 `?market=TW&symbols=2330,2454&label=測試題材&mode=aligned&min_pr=80` 之網址；**Then** 畫面正確限定顯示符合條件之指定標的與標題提示、可繼續操作右側篩選器，且原本的 `localStorage` 草稿內容完全不被覆蓋；點擊「清除外部清單」或重新進入無參數 `/screener/` 時恢復原草稿。
   - **Given** 瀏覽器儲存了篩選草稿或預設；**When** 開啟只指定市場或族群的 `screen_stocks` 結果連結；**Then** 明示的 `mode=all` 啟動無狀態檢視，使用連結的篩選範圍和預設排序，保留原草稿及顯示偏好。
   - **Given** 雙日期 RS 比較使用有效的小數門檻或多檔標的得到相同增幅；**When** 開啟 MCP 結果連結；**Then** 網站按相同門檻篩選，增幅相同時依強勢條件、有效 PR、股票代碼排序。
   - **Given** 外部連結指定的族群、交易所或標的類型在目前快照沒有成分；**When** 開啟連結；**Then** 網站保留條件並顯示零筆。外部連結以不受瀏覽器語系影響的股票代碼順序處理同分。
