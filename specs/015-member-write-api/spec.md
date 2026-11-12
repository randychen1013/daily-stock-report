# Feature Specification: 會員JSON設定寫入

**Feature Branch**: `feat/member-write-api`
**Created**: 2026-11-13
**Status**: Implemented and verified locally
**Input**: 網頁／手機可共用本人設定預覽、確認保存與更新清單介面。

## User Scenarios & Testing

### User Story 1 — API預覽確認設定 (Priority: P1)

**Why this priority**: 手機端需要相同權限／版本流程，不繞過預覽。
**Independent Test**: 本機session與合成資料，POST私人preview後再確認，不依賴原生SDK。
**Acceptance Scenarios**:

1. **Given** 登入owner與CSRF，**When** 新建／修改預覽，**Then** 先保存私人draft；確認前不變更正式Strategy。
2. **Given** 本人draft，**When** 確認，**Then** 單次保存、版本保護；過期／重播／計算中改版拒絕。
3. **Given** 其他會員或staff，**When** 讀草稿／修改，**Then** 後端拒絕且不計算。
4. **Given** 帳號在計算中停用，**When** 保存，**Then** 拒絕，不新增正式設定。

### User Story 2 — API更新本人清單 (Priority: P1)

**Why this priority**: 與原HTML更新共用固定結果與去重。
**Independent Test**: run新201／重用200、跨人拒絕、舊版409，不發通知。
**Acceptance Scenarios**:

1. **Given** 已確認設定，**When** 本人更新，**Then** 使用既有run service，結果仍綁該版；朋友只能讀。
2. **Given** stale／計算中改版，**When** 更新，**Then** 拒絕，不掛錯版本。

### User Story 3 — 嚴格輸入與CSRF (Priority: P1)

**Why this priority**: 避免重複JSON keys、非有限數或錯誤內容繞過應用限制。
**Independent Test**: 錯誤／過大／無CSRF請求不觸發計算或寫入。
**Acceptance Scenarios**:

1. **Given** 缺CSRF，**When** POST，**Then** JSON403；正確同源session token才進入服務。
2. **Given** 錯media／UTF8／root／keys／NaN／surrogate／64KiB超限，**When** POST，**Then** 明確拒絕，不回原始值或stack。
3. **Given** 姓名含控制字元，**When** 保存，**Then** 拒絕；HTML字樣仍可當普通文字。

### Edge Cases

重複nested keys、1e999、空confirm body、fake owner/evaluator、bool冒充revision、CSRF先於body拒絕、匿名／停用、舊六GET405不變。

## Requirements

- **FR-001**: 五個新路徑依contracts，所有POST session＋CSRF，無新的公開／密碼登入／token。
- **FR-002**: 共用既有service owner／active／CAS／去重，不提供evaluator/source/owner輸入。
- **FR-003**: 草稿API只限owner；已確認資料分享不代表草稿或秘密分享。
- **FR-004**: 限UTF8 JSON object與精確keys，限讀64KiB，拒絕duplicate／非有限數／surrogate。
- **FR-005**: 共享serializer與共用error wrapper保持六GET契約，CSRF錯誤JSON化；session帶非機密app環境／版本。
- **FR-006**: 名稱無控制字元，避免保存無法產生後續報表的輸入；HTML僅文字。

## Success Criteria

- **SC-001**: 正常preview→confirm→run、版本競態與拒絕案例通過，無未授權計算／寫入。
- **SC-002**: 嚴格JSON與CSRF邊界完整覆蓋，錯誤不洩秘密，原讀取／HTML回歸保持。
- **SC-003**: 全check／build與實際JSON HTTP流程通過，不稱原生App或通知上線。

## Assumptions

同源session基礎；原生登入／手機安裝、真實母體／授權與外部目的地未完成。POST run不下載新行情、不投遞。
