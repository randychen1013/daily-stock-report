# Offline screening core API v1

公開套件名稱為 `daily_stock_report`，distribution 為 `daily-stock-report`，以本地 Python 套件及 `stock-report` CLI 交付；沒有 HTTP endpoint。所有資料欄位與規則見 [data-model.md](../data-model.md)。公開資料類別 immutable；`Snapshot`／`Market` 為 parser 驗證後的值，Market 帶有唯讀的 snapshot cutoff、price basis 與 rule version 計算脈絡，避免子模組自行猜測。

## Python 介面

```python
def load_snapshot(path: str | Path) -> Snapshot: ...
def parse_snapshot(mapping: Mapping[str, object]) -> Snapshot: ...
def score_security(market: Market, symbol: str) -> ScoreResult: ...
def rank_scores(scores: Mapping[str, Fraction]) -> Mapping[str, RankResult]: ...
def evaluate_conditions(
    market: Market, symbol: str, score: ScoreResult, rating: int | None
) -> tuple[ConditionResult, ...]: ...
def screen(snapshot: Snapshot) -> Report: ...
def report_to_dict(report: Report) -> dict[str, object]: ...
```

| 函式 | 契約 |
| --- | --- |
| `load_snapshot` | 唯一會讀檔的核心入口；以 UTF-8 讀 JSON，拒絕重複鍵與非標準 JSON 常數，轉交 parser。不得下載或回補資料。 |
| `parse_snapshot` | 驗證型別、已知鍵／版本、日期、排序、價格、時間截止、參照與支援設定。資料列缺少不等於無效結構，保留給完整性檢查。純函式，不改傳入資料。 |
| `score_security` | 不讀其他股票；回傳 symbol、H、採用期間、精確權重、raw、12位排序分數、score_status、原因與缺漏日期。H<64 回 insufficient_history 狀態；來源不足回 source_incomplete，不改用較短期間。排除資產回 excluded_asset。不直接給市場 RS。 |
| `rank_scores` | 輸入同一市場全體可計算 raw；統一12位半入、同分平均排名及1–99映射。回傳每股 sorting_score、rs 與排名狀態；N<2 為 null。此低階函式不知道母體完整性，不能直接用它宣稱批次完整。 |
| `evaluate_conditions` | 只計算三個已定義條件，固定順序回傳狀態與原因。RS rating 可為 null；RS 線不用排名結果。來源缺漏與結構不足保留不同原因，不自行變更 benchmark、filters 或窗口。 |
| `screen` | 先確立母體並檢查必要資料，再計分／排名，最後計算條件及 AND；各市場獨立。完整性失敗時依模型阻擋該市場所有評分與 matches，保留診斷。不因門檻或均線刪減排名池。 |
| `report_to_dict` | 只做契約化 JSON 值轉換與穩定排序，不重算、補值或加入現在時間；相同輸入結果一致。 |

`ScoreResult` 使用資料模型中逐股計算欄位，額外含 `missing_dates: tuple[date, ...]`。`RankResult` 有 `sorting_score: str`、`rs: int | None`、`ranking_status: str`。Python `ConditionResult` 另含 `coverage_issues: tuple[CoverageIssue, ...]`；JSON 由 MarketReport.coverage_issues 彙整這些細節，條件本身維持資料模型的固定欄位。`CoverageIssue` 有 symbol、reason_code、dates；缺整條序列時 dates 為空，不列出虛構日期。`Report` 不隱含持久化，呼叫者可自行保存 stdout 作快照驗證。

evaluate_conditions 收到 rating=None 時，RS啟用則 state=insufficient；依 score_status 使用 insufficient_history、來源錯誤原因，或 computed 時的 insufficient_population。市場不完整的 market_incomplete 覆寫由 screen 執行，非此函式猜測。匹配清單及覆寫優先序見資料模型。

`SnapshotValidationError` 是公開錯誤，含 `issues: tuple[ValidationIssue, ...]`，每項 `code: str`, `path: str`（如 `markets[0].series[2].bars[4].close`）, `message: str`。至少區分 `invalid_json`, `io_error`, `unknown_field`, `unsupported_version`, `invalid_type`, `invalid_value`, `duplicate`, `invalid_reference`, `unsupported_configuration`, `cutoff_violation`；依 path、code、message 排序。錯誤訊息不含整份輸入或私有主機路徑。公開計算函式傳入不在 Market 的 symbol，拋 `ValueError`；呼叫者不可跳過 parser 建立未驗證輸入。

頂層 schema／rule／price-basis 版本不支援用 unsupported_version；已知欄位的非法枚舉用 invalid_value；有效類型但不支援的資產／市場或缺少啟用條件必需基準用 unsupported_configuration。價格精度與範圍上限依資料模型，超限拒絕，不截斷或捨入價格。

## CLI

```text
stock-report demo [--snapshot]
stock-report screen PATH
```

- `demo` 無參數時以內建 `is_demo=true` 固定快照呼叫同一 screen；`--snapshot` 為無參數旗標，改輸出示例輸入 JSON，供查看及另存後交給 screen。`screen` 讀取指定快照，可為 demo 或非 demo；報告一律 `mode=offline_validation`、`scope=declared_snapshot_universe`，不證明真實市場完整性。
- 成功解析及執行後，stdout 僅一個 UTF-8 JSON report，加最後換行；不混入日誌、進度或額外說明。完整且零檔匹配或 N<2 仍 exit 0。任一市場 incomplete 則輸出含所有市場的 report、exit 1；不完整市場 ratings／matches 為 null，完整市場仍保留結果。
- 檔案、JSON、schema 或設定錯誤：stdout 為空，stderr 僅一個 `{ "error": "invalid_snapshot", "issues": [...] }` JSON 物件，加最後換行，exit 2。CLI 語法錯誤亦 exit 2；`--help` 為人可讀說明、exit 0。錯誤不輸出 Python traceback。
- 不接受低點、市值、成交金額、結果上限或其他未實作規則鍵；不默默略過。CLI 不修改輸入、不建立排程、不發通知、不存帳號、無網路行為；除讀取指定快照與套件示例外沒有檔案副作用。

## 必要契約驗證

採 TDD 驗證 parser 的型別／未知鍵／時間／價格／參照拒絕、H 窗口與精確半入、同分排名、跨市場隔離、覆蓋 gate、條件獨立及 AND 優先序。整合驗證內建 demo 在兩市場皆得1／33／66／99、重跑結果一致、輸入排序不影響結果，以及 CLI 三個退出碼與 stdout/stderr 分流。API 測試只走公開介面，確認不修改呼叫者輸入；不假裝驗證行情供應商、使用者權限、雲端部署或實際投遞。
