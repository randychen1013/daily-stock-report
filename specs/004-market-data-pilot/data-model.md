# 研究資料模型

## AcquisitionManifest 1

source=FinMind、usage=local_noncommercial_research_only、status=complete/incomplete，requested_start/end與11份records。每份有dataset、symbol、request、url、file、retrieved_at、sha256、api_status、rows、fields、first_date/last_date。失敗清單保留成功資料，不能匯入。

## ResearchSnapshot 2

沿用003的頂層、market、sessions、series、filters；schema_version=2，price_basis=provider-close-unverified-v1，rule_version=partial-rs-v1。is_demo=false，不代表正式行情已驗證。
每個universe項多了必填history_start（日期或null）；listed_on可null。已確認上市日位於日曆內時，歷史長度仍從上市日算，不能用觀測起點縮短窗口；其他情形需history_start在日曆且至少253個交易日，歷史長度為下限。
快照cutoff為所有採用回應的最晚取得時間；價格available_at為該檔實際取得時間。快照ID由來源清單及設定指紋產生，不含執行當下時間。

## ResearchImport

snapshot為可由parse_snapshot驗證的字典；quality為來源指紋、口徑警語、無效價格及日曆方法等診斷。美股日曆取固定五份回應日期聯集，保留單一基準漏日給完整性gate；共同漏日仍無法獨立識別。零價格視為無價：不放入series，保留品質紀錄，交由核心gate檢查是否必要。負數或非法數值拒絕。不得靜默重複、截斷超界日期或填值。

## ResearchReport 2

mode=local_research，scope=declared_snapshot_universe；逐股history_start、history_sessions_is_lower_bound；頂層research_warnings列出樣本、調整、日曆及取得時間限制。complete僅表示宣告快照所需價格齊全，不證明正式市場完整或已授權。
Schema1輸入、價格口徑及序列化欄位維持不變。
