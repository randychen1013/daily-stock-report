# Feature Specification: 上下同步K線

**Feature Branch**: `feat/synchronized-candles`
**Created**: 2026-11-12
**Status**: Ready for implementation
**Input**: 上方個股、下方自選大盤，兩張K線時間軸同步；成員可查看清單內標的。

## User Scenarios & Testing

### User Story 1 — 同日比較個股與基準 (Priority: P1)

登入成員可查看上方股票及下方基準日K線，明示資料來源與截止。
**Why this priority**: 使用者需要直接比較兩個標的的走勢。
**Independent Test**: 固定交易日及OHLC可驗證配對，不依賴通知。

**Acceptance Scenarios**:

1. **Given** 個股與基準資料，**When** 查看，**Then** 上下使用同一市場交易日座標，個別缺日不使後續日期移位。
2. **Given** 缺少必要OHLC或上市前日期，**When** 查看，**Then** 留空並分開標示，不填零或沿用前價。
3. **Given** 未登入，**When** 請求圖表或資料，**Then** 拒絕資料存取。

### User Story 2 — 同步操作並切換基準 (Priority: P1)

成員可平移、縮放、對齊游標，並選目前來源可用的比較基準。
**Why this priority**: 比較時不必分別對準時間。
**Independent Test**: 共用視窗狀態、邊界與日期配對測試；畫面與手勢另做視覺驗收。

**Acceptance Scenarios**:

1. **Given** 任一圖的操作，**When** 平移或縮放，**Then** 上下共用同一可視日期範圍。
2. **Given** 游標移到交易日，**When** 讀取行情，**Then** 上下讀值對應同日，無價時明示。
3. **Given** 切換圖表基準，**When** 更新圖表，**Then** 不修改已保存的RS或低點設定。

### Edge Cases

來源切換／更新、非法標的、不一致OHLC、非有限價格、缺日、上市前空白、資料未就緒、登入過期及極短歷史。

## Requirements

### Functional Requirements

- **FR-001**: 上方個股、下方同市場基準，依共用交易日序列顯示日OHLC。
- **FR-002**: 共用水平視窗及游標，支援拖曳、滾輪／按鈕及鍵盤操作，日期邊界不得超出來源。
- **FR-003**: 只顯示已收盤且在截止前可用資料，缺日不補值或壓縮；圖表與篩選日低價一致。
- **FR-004**: 成員登入後唯讀選來源內標的／基準；沒有任意來源網址、路徑或設定寫入。
- **FR-005**: 明示來源、截止、研究口徑及示範狀態；來源改變時要求重新載入，不混批。
- **FR-006**: 本輪最多最近1000個交易日，範圍明示；正式歷史分頁另擴充。

### Key Entities

日OHLC、共享交易日、圖表來源、單一可視範圍、游標交易日、缺漏與上市前區間。

## Success Criteria

### Measurable Outcomes

- **SC-001**: 測試資料的所有上下配對均同日，缺漏仍保留原日期位置。
- **SC-002**: 平移／縮放／游標邊界與非法OHLC情境全數通過，登入與唯讀限制保持。
- **SC-003**: 本機網頁及資料請求成功、套件資源可用，視覺驗收未能執行時明示限制。

## Assumptions

此增量是簡單上下兩圖，不擴寫完整TradingView或下單平台。預設合成資料；FinMind仍僅本人本機研究，正式授權／調整需求不變。瀏覽器控制目前停用，不繞過；程式模型與HTTP證據不能冒充視覺驗收。
