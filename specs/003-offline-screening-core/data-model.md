# 離線計算核心資料模型

本契約屬 `schema_version=1`、`rule_version=partial-rs-v1`。只驗證呼叫者宣告的快照；不證明真實市場涵蓋、資料授權或供應商調整正確性。沒有帳號、HTTP、資料庫、通知或排程狀態。

## 輸入快照

以下欄位全部必填；只有明列的欄位可為 `null`。所有層級拒絕未知鍵；不默認補值、忽略條件或修正輸入。JSON 重複物件鍵亦拒絕。布林與整數分別驗證，`true` 不是合法門檻。

| 型別 | 欄位與型別 |
| --- | --- |
| `Snapshot` | `schema_version: "1"`, `snapshot_id: str`, `is_demo: bool`, `price_basis: "split-adjusted-price-v1"`, `rule_version: "partial-rs-v1"`, `cutoff: AwareTimestamp`, `markets: list[Market]` |
| `Market` | `market: "TW" \| "US"`, `as_of: Date`, `calendar_id: str`, `calendar_version: str`, `universe_id: str`, `universe_version: str`, `sessions: list[Session]`, `universe: list[Instrument]`, `series: list[PriceSeries]`, `benchmark: str \| null`, `filters: Filters` |
| `Session` | `date: Date`, `closed_at: AwareTimestamp` |
| `Instrument` | `symbol: str`, `kind: "common_stock" \| "adr" \| "reit" \| "etf" \| "index"`, `listed_on: Date` |
| `PriceSeries` | `symbol: str`, `price_basis: "split-adjusted-price-v1"`, `bars: list[Bar]` |
| `Bar` | `date: Date`, `close: DecimalString`, `available_at: AwareTimestamp` |
| `Filters` | `rs_threshold: int[1..99] \| null`, `rs_operator: ">" \| ">="`, `sma_enabled: bool`, `rs_line_mode: null \| "at_high" \| "breakout"` |

- `Date` 嚴格使用有效的 `YYYY-MM-DD`。`AwareTimestamp` 是有明確 UTC offset 或 `Z` 的 ISO 8601 時間；比較時轉為同一 UTC 時間尺度。識別字為非空且無首尾空白的字串，按原字串比較，不自動改大小寫。
- `DecimalString` 為符合 `(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?` 的字串，轉為精確十進位後必須有限且大於零。JSON 數字、NaN、Infinity、空白及底線形式皆拒絕。輸入至多128字元、十進位係數至多40位、數量級為10的−100至100次方，超出以 invalid_value 拒絕，避免無界整數分數分配。
- `markets` 含一或兩個不同市場。每個市場 `sessions` 非空、日期唯一且嚴格遞增，`as_of` 等於最後日期；各 `closed_at` 不晚於 `cutoff`。呼叫者宣告其為完整市場交易日曆；離線核心不由平日推測休市日，也不能驗證真實日曆有無漏日。
- `universe` 的 `symbol` 唯一，可以為空。所有 `listed_on` 必須存在於本市場日曆且不晚於 `as_of`；日曆須涵蓋從最早上市日至 `as_of` 的完整市場交易日。`H = index(as_of) - index(listed_on) + 1`，不用下載列數計算股齡。
- TW 排名只支援普通股；US 支援普通股、ADR、REIT。TW 的 ADR／REIT 為不支援設定，拒絕整份輸入；ETF／指數在兩市場都可宣告為基準，會列入報告但排除排名及匹配。未知資產分類拒絕，不猜測。
- `series` 的 `symbol` 唯一且必須存在於同市場 `universe`，每條口徑須與快照相同。`bars` 日期唯一、嚴格遞增、在日曆內且不早於該標的 `listed_on`；必須 `closed_at <= available_at <= cutoff`。未收盤、未來、重複、無效價格或錯口徑屬輸入錯誤，不是可略過的缺值。
- `benchmark` 非空時須存在於同市場母體，可為任一支援分類；RS 線啟用時不得為空。不隱含沿用其他功能的基準。

## 完整性與計算資格

日曆、母體及上市資訊是獨立的預期資料清單，不能從成功下載的序列反推。每個排名資格股票及非空 `benchmark` 必須有序列與 `as_of` 價格；其他 ETF／指數可不提供序列。缺少此必需序列／價格為來源缺漏，不是 schema 錯誤。

| 計算 | 結構資格與必要日期 |
| --- | --- |
| 主 RS | H <64 無完整窗口；否則取 k=63/126/189/252 中 `k < H` 的全部窗口，驗證 `t-max(k)` 至 t 的每個市場交易日，共 `max(k)+1` 筆。不能只驗證報酬端點。 |
| SMA 條件 | H >=200 才可能具備完整條件；啟用時須有含當日在內200個交易日，從中分別算50/150/200日均線。 |
| RS 線條件 | 個股與基準 H 都 >=252 才可能具備完整條件；啟用時驗證兩者 t-251 至 t 的252個相同市場交易日。 |

不足上市歷史為 `insufficient_history`，不使市場資料完整性失敗。任何應存在且本次計算需要的日期缺漏則為 `missing_required_bar`，使該市場 `incomplete`。主 RS 始終計算母體，不隨篩選開關改池；關閉 SMA／RS 線時不因其額外歷史缺漏阻擋批次。來源截短不能降低應有窗口。無停牌補值或跨日對齊政策，不能用前值補齊。

市場不完整時，該市場全部 RS 評分及最終 `matches` 為 `null`，`ranking_status=blocked_incomplete`；可保留已算得的 raw 與個別條件診斷並明示阻擋。另一市場獨立計算。完整但 N<2 時 `ranking_status=insufficient_population`，並非來源錯誤；RS 門檻啟用時無評分者不能通過。

## 精確數值與排名

價格先由十進位轉為 `Fraction`，R(k)=P[t]/P[t-k]-1。原權重為2/5、1/5、1/5、1/5，只對應具備窗口正規化；raw 保持精確分數，不先捨入權重。`H=64/127/190/253` 且適用報酬為30%/50%/70%/100%時，raw 分別為3/10、11/30、9/20、14/25。

排序分數才將 raw 以小數點後12位、正負皆絕對值半入（`ROUND_HALF_UP`）捨入；必須從精確分數完成捨入，不依賴不足精度的 Decimal 除法。相同排序分數共用平均名次：`r=L+(E+1)/2`，`p=100*(r-1)/(N-1)`，`RS=max(1,min(99,floor(p)))`。N<2 不給評分；N>=2 全同分為50。

`at_high` 為當日個股／基準比值 >= 前251日最高比值；`breakout` 為嚴格 >。SMA 條件為 `close > SMA50 > SMA150 > SMA200`；相等不通過。所有比較使用精確值，顯示格式不參與比較。

## 報告與狀態

回傳 immutable dataclasses；JSON 轉換統一將 `Fraction` 表示為 `{ "numerator": int, "denominator": int }`（最簡分數、正分母），排序分數為固定12位小數字串。缺少數值為 `null`；不輸出 NaN 或 Infinity。

| 型別 | 固定欄位 |
| --- | --- |
| `Report` | `schema_version`, `snapshot_id`, `is_demo`, `price_basis`, `rule_version`, `cutoff`, `mode: "offline_validation"`, `scope: "declared_snapshot_universe"`, `status: "complete" \| "incomplete"`, `markets` |
| `MarketReport` | `market`, `as_of`, `calendar_id`, `calendar_version`, `universe_id`, `universe_version`, `benchmark`, `filters`, `status`, `ranking_status: "ranked" \| "insufficient_population" \| "blocked_incomplete"`, `counts`, `reason_codes`, `coverage_issues`, `matched_symbols: list[str] \| null`, `securities` |
| `counts` | `declared`, `ranking_eligible`, `excluded_asset`, `scoreable`, `insufficient_history`, `source_incomplete`, `ranked`, `matched`（市場不完整時 matched 為 null，其餘為整數） |
| `SecurityResult` | `symbol`, `kind`, `listed_on`, `history_sessions`, `short_history`, `periods`, `weights`, `raw`, `sorting_score`, `rs`, `score_status: "computed" \| "insufficient_history" \| "source_incomplete" \| "excluded_asset"`, `ranking_status`, `reason_codes`, `conditions`, `matches: bool \| null` |
| `ConditionResult` | `name: "rs" \| "sma" \| "rs_line"`, `state: "disabled" \| "pass" \| "fail" \| "insufficient" \| "excluded"`, `reason_codes` |

`coverage_issues` 每項為 `{ "symbol": str, "reason_code": "missing_series" | "missing_required_bar", "dates": list[Date] }`；缺整條序列時 dates 為空，缺日期時列出實際必要日期。相同標的／原因合併日期並排序，使 RS 線基準缺漏可與個股缺漏分辨。

`periods` 是遞增整數清單，`weights` 為相同順序的精確分數；`short_history` 對排名資格股票為 H<253，排除資產為 false。逐股 `ranking_status` 為 `ranked`、`insufficient_history`、`source_incomplete`、`excluded_asset`、`insufficient_population` 或 `blocked_incomplete`；市場阻擋優先於個股其他排名狀態，`score_status` 仍保留診斷原因。

條件始終以 rs、sma、rs_line 順序輸出。完整市場的 AND 採 `fail > insufficient > pass`：任一啟用條件 fail 則 matches=false；無 fail 但有 insufficient 則 null；其餘 true，全部關閉亦 true。ETF／指數永遠 matches=false、條件皆 excluded。市場不完整時所有標的 matches=null，避免輸出可誤認為完整的清單。

RS 門檻啟用但無評分時，state 一律為 insufficient：短歷史理由為 insufficient_history，完整市場 N<2 為 insufficient_population，來源缺漏為 missing_series／missing_required_bar。不完整市場由 screen 將啟用的 RS 條件改為 insufficient、理由僅 market_incomplete；其他條件保留其診斷。關閉的 RS 不受此覆寫。matched_symbols 為 matches=true 的股票符號字典序清單，正常零檔為 []，市場不完整為 null；counts.matched 與清單長度一致。counts.source_incomplete 是有 coverage issue 的宣告標的數（包含基準），scoreable 是 raw 非空股票數。

固定原因碼至少包含 `excluded_asset`, `insufficient_history`, `missing_series`, `missing_required_bar`, `insufficient_population`, `market_incomplete`, `rs_below_threshold`, `sma_order_failed`, `rs_line_below_high`, `rs_line_not_breakout`。來源缺漏以報告中的標的、日期與條件對應定位；不得只給無法區分資料不足與正常不符合的文字。市場／逐股 reason_codes 取去重後字典序，詳細缺漏依市場、symbol、日期排序。市場 TW 在 US 前，股票依 symbol 字典序；輸入物件／股票順序不改分數或報告排序。報告無執行當下時間、亂數或自動寫入行為。

## 明示示例

內建示例兩市場各有四檔虛構普通股，H 為64／127／190／253，當日價663，對應窗口錨點為510／442／390／331.5，其精確報酬為30%／50%／70%／100%；其他必要日期提供正值，並有可獨立驗證 RS 線的虛構基準。示例日曆以明示的虛構平日序列產生，`is_demo=true`，不冒用真實交易所休市資訊。兩市場預期 RS 均為1／33／66／99。示例是輸入資料，沒有特例計分路徑。

固定生成：as_of=2026-11-11，往前取含當日253個週一至週五，升序排列（不扣真實休市日）。TW／US close time 分別為每日06:00Z／21:00Z，available_at=close+1分鐘，cutoff=2026-11-11T23:00:00Z。snapshot_id=synthetic-demo-v1，calendar_id=SYNTHETIC-WEEKDAYS、calendar_version=1，universe_id=DEMO-TW／DEMO-US、universe_version=1。各市場股票名為 TW_S0…TW_S3 或 US_S0…US_S3，上市日為倒數H日，bars 只含上市後日期。lag 為距as_of的市場交易日數；非錨點價格=max(20,663-1.2×lag)，錨點以本段數值覆寫。另有 TW_INDEX／US_INDEX，kind=index、H=253、每日close=100。其餘欄位依 schema 常數。filters={rs_threshold:85,rs_operator:>=,sma_enabled:true,rs_line_mode:at_high}。預期 S3 的三條件皆 pass、matches=true；S0/S1/S2 的 RS 條件 fail，因此 matches=false；index 排除。各市場 declared=5、ranked=4、matched=1，matched_symbols 僅含 S3。
