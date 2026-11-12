# Feature Specification: 會員私有LINE綁定請求核心

**Feature Branch**: `feat/private-line-link-intents`
**Created**: 2026-11-13
**Status**: Implemented and locally verified
**Input**: LINE私訊與群組都要，帳號與外部憑證嚴格保護；先建立待本人確認的候選。

## User Scenarios & Testing

### User Story 1 — 私有一次性請求 (Priority: P1)

**Why this priority**: 共享選股設定不能讓其他成員讀／改外部連結。
**Independent Test**: 本機會員／dummy channel config，create/get/cancel與DB檢查。
**Acceptance Scenarios**:

1. **Given** active owner與已配置bot，**When** 建立intent，**Then** 私有ticket只回碼一次，DB只有hash，15分鐘到期。
2. **Given** 其他會員／staff／inactive，**When** 查或取消，**Then** 拒絕；本人取消冪等。
3. **Given** 同kind新intent，**When** 建立，**Then** 舊未確認碼取消；每分鐘超5次拒絕。
4. **Given** group intent，**When** 沒有同owner／bot的已驗個人身份，**Then** 拒絕，不能猜身份。

### User Story 2 — 可信候選與持久去重 (Priority: P1)

**Why this priority**: LINE會重送，且驗簽不等於會員收件授權。
**Independent Test**: 合成signed webhook以016模組驗證，再claim／receipt；不連真實LINE。
**Acceptance Scenarios**:

1. **Given** 有效pending intent，**When** 收到相符user／group事件，**Then** 保存claimed候選與receipt，仍未啟用目的地。
2. **Given** 過期／取消／wrong kind／inactive／wrong group actor，**When** 收到，**Then** 忽略且不消耗或取代nonce。
3. **Given** 同event，**When** 重送，**Then** reused；同id矛盾則整批rollback。
4. **Given** 取消／接收並行，**When** CAS，**Then** 最多一個candidate／receipt，DB競爭可重試而不掛錯owner。

### Edge Cases

UUID、secret未配置、CODE碰撞rollback、exact TTL、重播跨request、group身份撤銷／改owner／bot、receipt fingerprint衝突、SQLite extended busy與claims欄位約束。

## Requirements

- **FR-001**: 四個明確service API，只有owner可管理private intent；所有會員共享設定規則保持。
- **FR-002**: 高熵一次性碼hash／TTL／每分鐘5次／同kind取消，碼與私人IDs不在repr或共享DTO。
- **FR-003**: 接收只經原rawbody驗簽，不接受caller裸事件或secret，group需與既有已驗個人actor一致。
- **FR-004**: atomic CAS與持久receipt unique，衝突rollback，錯誤固定code；candidate不自動成為active identity或通知目的地。
- **FR-005**: config缺省disabled、test不吃runtime env；不新增HTTP／activation／reauth／外部發送。

## Success Criteria

- **SC-001**: owner／hash／TTL／rate／kind與group身份邊界全部通過，DB無raw code。
- **SC-002**: signed claim、持久去重／衝突／rollback及DB競爭測試通過，沒有identity啟用。
- **SC-003**: migration／全回歸／build與操作文件通過，不稱LINE已接通。

## Assumptions

LineIdentity verified資料由下輪本人reauth＋confirmation產生；本輪測試seed只模擬已有證據。外部帳號、callback host、頻道secret／bot id仍待提供。15分鐘與5/min是工程安全參數，非使用者新需求。
