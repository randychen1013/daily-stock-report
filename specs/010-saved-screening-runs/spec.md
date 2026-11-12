# Feature Specification: 已確認設定的清單執行與歷史

**Feature Branch**: `feat/saved-screening-runs`
**Created**: 2026-11-12
**Status**: Implemented and verified locally
**Input**: 設定可隨時更新；會員能查看他人清單但不能修改，為每日通知建立固定結果。

## User Scenarios & Testing

### User Story 1 — 本人更新清單 (Priority: P1)

本人以已確認版本重新計算並保存獨立結果。
**Why this priority**: 提供實際更新行為，後續通知能引用。
**Independent Test**: 本機固定來源，不依賴外部帳號。
**Acceptance Scenarios**:

1. **Given** 已確認設定，**When** 本人更新，**Then** 保存設定版本、結果、來源、建置與執行日。
2. **Given** 同版／同執行日／相同結果，**When** 再更新，**Then** 沿用原紀錄。
3. **Given** 計算期間改版或停用，**When** 保存，**Then** 拒絕，不將舊結果套入新版。
4. **Given** 資料未就緒，**When** 更新，**Then** 明示未就緒，不能冒充找到0檔。

### User Story 2 — 成員唯讀歷史 (Priority: P1)

**Why this priority**: 共享清單與設定，不共享寫入權限。
**Independent Test**: 另一成員讀取成功，更新403。
**Acceptance Scenarios**:

1. **Given** 他人紀錄，**When** 登入查看，**Then** 唯讀；staff／superuser也不能越權更新。
2. **Given** 新版尚未執行，**When** 開啟目前設定，**Then** 顯示該版確認預覽，不混用舊版結果。
3. **Given** 未登入，**When** 查看紀錄，**Then** 要求登入。

### User Story 3 — 一次批次入口 (Priority: P2)

**Why this priority**: 讓後續每日工作共用相同服務。
**Independent Test**: 連續兩次命令重用紀錄，未就緒非成功退出。
**Acceptance Scenarios**:

1. **Given** 有效成員設定，**When** 執行批次，**Then** 各設定新增／重用結果，停用成員排除。
2. **Given** 未就緒或衝突，**When** 批次完成，**Then** 統計並失敗退出，不宣稱投遞。

### Edge Cases

過期版本、停用競態、CSRF、非POST、非法結果／NaN、不同執行日但舊行情、舊名稱、匿名與分頁。

## Requirements

### Functional Requirements

- **FR-001**: 只計算已確認版本，保存前重新檢查active owner、版本與digest。
- **FR-002**: 保存revision FK、設定／結果指紋、來源、建置、狀態、觸發與時間；應用介面不改寫／刪除歷史。
- **FR-003**: 同revision／本地執行日／結果指紋由DB唯一限制去重，不同結果可另存。
- **FR-004**: 本人POST需CSRF；有效成員唯讀結果與每頁25筆歷史；無staff例外。
- **FR-005**: 執行日不同於行情日，保留原始as_of／cutoff與來源限制。
- **FR-006**: CLI共用服務逐項統計，不安裝排程或發通知。

### Key Entities

ScreeningRun屬於已確認StrategyRevision，狀態complete／incomplete／data_unavailable。

## Success Criteria

### Measurable Outcomes

- **SC-001**: 版本／停用競態、跨帳號寫入、無CSRF與匿名被拒絕，不產生新紀錄。
- **SC-002**: 相同輸入同日一筆；隔日不偽造行情；改版仍可查看舊結果。
- **SC-003**: 回歸、migration、build及實際HTTP通過，CLI未就緒非成功退出。

## Assumptions

預設合成來源，明確啟用的FinMind只限本人本機研究。更新不下載新行情，不代表每日全市場上線。圖表仍讀目前來源，歷史結果連結不代表重現舊圖表快照。排程與通知另做。
