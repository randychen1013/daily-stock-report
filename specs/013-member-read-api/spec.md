# Feature Specification: 會員唯讀JSON API

**Feature Branch**: `feat/member-read-api`
**Created**: 2026-11-12
**Status**: Implemented and verified locally
**Input**: 每個功能清晰API，網頁與手機App可共用設定與清單。

## User Scenarios & Testing

### User Story 1 — 會員讀取設定與清單 (Priority: P1)

**Why this priority**: 提供前端共用資料介面，不各自重做權限與版本邏輯。
**Independent Test**: 固定DB示例，登入後JSON讀取，不依賴手機SDK或外部服務。
**Acceptance Scenarios**:

1. **Given** 已登入會員，**When** 列表／詳情／歷史，**Then** 可讀他人已確認資料，can_edit只屬owner。
2. **Given** 新版尚無run，**When** 取詳情，**Then** 讀同版確認預覽，舊run仍可依id讀。
3. **Given** 認證失效／停用，**When** 取資料，**Then** 拒絕，不回HTML登入頁冒充JSON成功。
4. **Given** 非法UUID／頁碼／非GET，**When** 請求，**Then** 明確JSON錯誤或既有CSRF拒絕，無產品寫入。

### User Story 2 — 固定報表資料 (Priority: P1)

**Why this priority**: 未來手機預覽與網頁可核對同一份內容。
**Independent Test**: 取既有run報表，無新計算或通知。
**Acceptance Scenarios**:

1. **Given** 保存run，**When** 取report，**Then** 原名稱／版本／來源與內容，無收件憑證或投遞副作用。
2. **Given** 損壞指紋，**When** 取report，**Then** JSON409。

### Edge Cases

匿名、停用、staff他人唯讀、非法UUID、空清單、25筆分頁、跨版、報表損壞、權限與CSRF、無任何未確認draft端點。

## Requirements

- **FR-001**: 六個GET-only v1 JSON端點，契約見contracts；session認證且private no-store，預期錯誤JSON。
- **FR-002**: 只分享已確認設定／結果，無email、password、sessionid、外部服務token／收件目的地或私人preview。
- **FR-003**: 與HTML頁面共用捕捉同版state與報表驗證服務，不重算篩選，不新增產品資料。
- **FR-004**: 列表固定25筆、明確頁碼拒絕，拒絕越界及非法UUID。
- **FR-005**: 不新增CORS、長效token、寫入API、原生登入或外部串接。

## Success Criteria

- **SC-001**: owner／friend允許與匿名／停用拒絕、版本一致性、分頁與資料損壞測試通過。
- **SC-002**: 六端點無新產品寫入，結果與HTML服務一致；敏感帳號欄位不輸出。
- **SC-003**: 全回歸／build與實際HTTP通過，不將API交付當成Android App交付。

## Assumptions

同源session API供前端整合；未來原生手機需另定登入／分發。API member內容與已確認網頁同權，不能因App通道增加公開權限。
