# Feature Specification: 投遞資料檢查與安全重試政策

**Feature Branch**: `feat/delivery-readiness-policy`
**Created**: 2026-11-12
**Status**: Implemented and verified locally
**Input**: 完整優先且盡快通知；不把未定／舊行情當每日結果，也不盲目重送。

## User Scenarios & Testing

### User Story 1 — 檢查預期行情 (Priority: P1)

**Why this priority**: 執行成功不等於行情已更新。
**Independent Test**: 固定結果、可信TW／US交易日與時間的純函式。
**Acceptance Scenarios**:

1. **Given** TW／US不同的預期交易日，**When** 檢查結果，**Then** 各自完整且as_of精確匹配才data_ready。
2. **Given** 舊／超前行情、未就緒、未定個股或未來cutoff，**When** 檢查，**Then** 明確阻擋。
3. **Given** demo／research，**When** 正式環境檢查，**Then** 阻擋；staging可用合成資料測試但不代表允許實際投遞。

### User Story 2 — 失敗後安全決定 (Priority: P1)

**Why this priority**: 避免重複郵件／頁面／訊息。
**Independent Test**: 模擬HTTP／連線觀察，不需真實帳號。
**Acceptance Scenarios**:

1. **Given** 有有效provider receipt的成功，**When** 分類，**Then** 只代表API接受，不代表使用者已收到。
2. **Given** Gmail／Notion寫入結果不確定，**When** 超時或5xx，**Then** 需核對，不自動重送。
3. **Given** LINE相同retry key仍在24小時內，**When** 不確定錯誤，**Then** 可在有效期內重試；缺key／過期需核對。
4. **Given** 429／Notion529，**When** 規劃重試，**Then** 遵守Retry-After、退避及嘗試上限。
5. **Given** 未寫出請求的連線失敗，**When** 規劃，**Then** 可有限重試；401／403等明確錯誤停止修正。

### Edge Cases

非法日期／naive時間、缺市場、boolean冒充數字、缺receipt、LINE409、過期key、Retry-After HTTP-date、極長等待、超過次數。

## Requirements

- **FR-001**: 純模組，不讀DB／網路／目的地或系統時鐘；明確傳入雙市場交易日及aware時間。
- **FR-002**: data_ready只代表資料政策通過，不能代替授權、母體驗證、active owner、連結、收件人同意與環境隔離。
- **FR-003**: 正式阻擋demo／local research及未核實價格口徑；未定不能當零。
- **FR-004**: 回傳不可變必要原因或retry action／time，不回傳機密或上游body，不自行重試。
- **FR-005**: 不確定寫入保留verify狀態；不自動生成新LINE retry key、不將accepted稱已送達。

## Success Criteria

- **SC-001**: 舊／未齊／研究資料的正式檢查皆阻擋，跨市場預期日期獨立可驗。
- **SC-002**: 不確定Gmail／Notion無retry，LINE只在相同有效key下retry；rate limit不早於指定時間。
- **SC-003**: 政策測試與全回歸／建置通過，無任何實際投遞。

## Assumptions

呼叫者提供可信交易日曆的expected_as_of，政策不猜休市日／固定一小時截止。將來worker須先驗證run完整性及owner／connection／環境；這輪未建立worker或queue。
