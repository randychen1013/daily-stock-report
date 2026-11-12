# Feature Specification: 三通知共用報表與預覽

**Feature Branch**: `feat/notification-report-previews`
**Created**: 2026-11-12
**Status**: Implemented and verified locally
**Input**: 每天在Gmail、Notion與LINE取得同一份完整股票清單。

## User Scenarios & Testing

### User Story 1 — 核對同一份報表 (Priority: P1)

**Why this priority**: 發送前先固定報表與三管道內容，避免各自重算或漏股。
**Independent Test**: 固定run純函式產生三份格式，逐字還原共同內容。
**Acceptance Scenarios**:

1. **Given** 保存結果，**When** 產生報表，**Then** 設定名稱／版次、run、行情日期、來源與所有符合股票一致。
2. **Given** 未就緒／未知個股，**When** 預覽，**Then** 明示，不冒充全市場0檔。
3. **Given** 長清單與emoji，**When** LINE／Notion分段，**Then** 不丟字、不破壞Unicode，各批次在限制內。
4. **Given** 名稱有HTML或換行，**When** 呈現，**Then** 安全轉義或拒絕不安全標頭，不能注入HTML／郵件標頭。

### User Story 2 — 登入唯讀預覽 (Priority: P1)

**Why this priority**: 使用者可從結果頁實際核對未來收到內容。
**Independent Test**: 本人與其他成員GET預覽成功、匿名登入、無新run／設定／網路發送。
**Acceptance Scenarios**:

1. **Given** 成員，**When** 開啟run報表預覽，**Then** 三種格式可見，明示未投遞；舊版使用保存名稱／結果。
2. **Given** 非GET或未登入，**When** 要求預覽，**Then** 拒絕或登入，不產生寫入。

### Edge Cases

未就緒、空但完整清單、待判斷個股、舊版、惡意名稱、超長Unicode、來源調整未知、損壞保存結果。

## Requirements

### Functional Requirements

- **FR-001**: 純報表模組只接收固定執行metadata與結果，不存取DB／網路／憑證，不重算選股。
- **FR-002**: 完整結果包括所有matched symbols及RS／所用期間；未完整市場不得宣稱正常0檔。
- **FR-003**: 顯示run／版次、執行日、各市場as_of、cutoff、來源、demo／research與price_basis限制。
- **FR-004**: Gmail預覽是無收件地址的MIME base64url內容；LINE純text messages分批；Notion純paragraph blocks分批，完整不截斷。
- **FR-005**: 登入成員唯讀GET預覽；模板自動轉義、無inline HTML渲染／外部網址注入，無投遞副作用。
- **FR-006**: 壞資料明確拒絕，無任意來源路徑／郵件地址／目的地輸入。

### Key Entities

Report（不可變標題、完整純文字、結果識別）、三管道格式（recipient-free）及預覽。通知偏好／每日Notion表格結構／投遞狀態另行處理。

## Success Criteria

### Measurable Outcomes

- **SC-001**: 三管道均可還原共同完整純文字，長資料分段符合限制且無漏字。
- **SC-002**: 匿名／非GET拒絕，其他成員可讀，預覽不新增run或設定。
- **SC-003**: 來源、未就緒與安全案例及必要回歸／HTTP／建置通過。

## Assumptions

本輪只有報表與格式預覽，不發送也不設定目的地；Notion paragraph內容能後續附於每日頁面，尚未決定每日資料庫／表格結構。正式服務需帳號連結、授權資料、目的地隔離及投遞／重試機制。
