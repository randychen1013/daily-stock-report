# Feature Specification: LINE簽章與綁定命令驗證

**Feature Branch**: `feat/line-webhook-verification`
**Created**: 2026-11-13
**Status**: Implemented and verified locally
**Input**: LINE第一版同時支援個人私訊與群組；先建立可信事件輸入。

## User Scenarios & Testing

### User Story 1 — 拒絕偽造事件 (Priority: P1)

**Why this priority**: 不能相信任意POST的LINE帳號／群組ID。
**Independent Test**: 原始bytes與本機dummy secret的純HMAC案例，不用真實帳號。
**Acceptance Scenarios**:

1. **Given** 正確secret及原始body簽章，**When** 驗證，**Then** 只在通過後解析；Unicode／空白保持原樣。
2. **Given** body修改／錯secret／缺signature，**When** 請求驗證，**Then** 拒絕，沒有JSON處理或事件輸出。
3. **Given** signed但壞JSON／重複keys／錯bot／超限，**When** 驗證，**Then** 安全錯誤，不回原值。

### User Story 2 — 私訊與群組的精確綁定命令 (Priority: P1)

**Why this priority**: 為兩種目的地提供相同可信輸入邊界。
**Independent Test**: 本機user／group signed fixtures與binding_message。
**Acceptance Scenarios**:

1. **Given** 有效綁定命令與source，**When** 驗證，**Then** 不可變事件包含actor／target／eventid，不猜會員身份。
2. **Given** 正常聊天或其他event，**When** 處理，**Then** 忽略，不把自然語言當程式或綁定碼。
3. **Given** batch重複／衝突，**When** 處理，**Then** 相同去重、衝突拒絕；未知actor不能綁群組。

### Edge Cases

empty verification events、standby／room、孤立surrogate、事件int64／bool、missing actor、錯碼、redelivery、repr洩密與大小界線。

## Requirements

- **FR-001**: 純獨立integrations模組，原bytes簽章優先、constant-time，不讀secret檔或網路。
- **FR-002**: 嚴格有界JSON及bot一致性，只輸出精確綁定事件，普通訊息不保存。
- **FR-003**: user／group來源分開、actor必有、不可變且repr遮蔽敏感欄位。
- **FR-004**: batch去重不部分交付，錯誤只固定code；不新增公開route／實際綁定／通知。

## Success Criteria

- **SC-001**: 偽造／變更／錯secret／signed錯JSON等全部拒絕，簽章失敗不觸發解析。
- **SC-002**: 私訊與群組正確事件、ignore、dedupe／conflict、資料邊界／不洩值測試通過。
- **SC-003**: 全回歸／build通過，明示不是LINE接通或收件人已驗證。

## Assumptions

後續服務仍需owner-only intent、nonce hash／expiry、個人身份與群組actor比對、確認／撤銷、持久event去重；未處理離群／封鎖。LINE群組userId可能缺，這種事件不足以安全認定操作者，需另處理，不能自動放行。
