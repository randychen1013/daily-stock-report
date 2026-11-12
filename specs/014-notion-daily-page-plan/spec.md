# Feature Specification: Notion每日頁面與完整股票表格

**Feature Branch**: `feat/notion-daily-page-plan`
**Created**: 2026-11-13
**Status**: Implemented and verified locally
**Input**: 使用者確認每天新增一個Notion頁面，內含完整股票表格。

## User Scenarios & Testing

### User Story 1 — 每日頁面內容 (Priority: P1)

**Why this priority**: 對齊已確認通知形式，取代單純段落示意。
**Independent Test**: 固定report純函式建立不含目的地的頁面內容計畫。
**Acceptance Scenarios**:

1. **Given** 固定已保存結果，**When** 產生計畫，**Then** 每日頁面標題／來源／行情日／版次與完整TW／US表格，沒有重算。
2. **Given** 超過100列清單，**When** 分批，**Then** header與每筆資料完整一次，所有payload在限制內。
3. **Given** 未定／未知或真零，**When** 預覽，**Then** 狀態明確分開，不假造空結果。
4. **Given** 手工純文字report或矛盾結構，**When** 建頁計畫，**Then** 拒絕，不能從自然語言猜股票。

### User Story 2 — 網頁核對表格 (Priority: P1)

**Why this priority**: 使用者可直接核對未來Notion內容。
**Independent Test**: 本人／成員開啟已有通知預覽，來源／表格與保存結果一致，仍無外部寫入。
**Acceptance Scenarios**:

1. **Given** 原run，**When** 看Notion預覽，**Then** 每日頁面與股票表格可見，舊版保持。
2. **Given** 惡意名稱／未登入，**When** 預覽，**Then** 轉義／拒絕保持，不提供parent／tokens。

### Edge Cases

Unicode／JSON轉義、header100界線、空清單、未定個股、incomplete、unavailable、舊版、缺結構與HTML注入。

## Requirements

- **FR-001**: Report擴充不可變結構欄位，text與sections一致；舊Report(subject,text)及三文字格式相容。
- **FR-002**: 純頁面計畫無目的地／網路，所有股票完整且每欄與原RS／期間一致。
- **FR-003**: page metadata與各市場table分階段，table response id後續可綁定；不猜遠端id。
- **FR-004**: HTML預覽使用同一結構，所有成員唯讀，無真實投遞／parent輸入。
- **FR-005**: 來源／版本／資料日期與research／demo限制保持，未知／未定／零區別。

## Success Criteria

- **SC-001**: 長表格逐列精確還原且每array／richtext／request byte不超界；舊格式text逐字相容。
- **SC-002**: 網頁與純API結果核對，拒絕／權限回歸通過，無任何外部寫入。
- **SC-003**: 完整check／build與實際HTTP通過，不稱Notion帳號已接通。

## Assumptions

表格欄位為本輪技術／介面設計，非使用者另行指定；完整包括所有已確認符合及仍未能判斷標的，未定市場不發正常日報。實際母頁與連結／訂閱、每日去重與worker另做。LINE私訊／群組兩種已確認，本輪不取消或偷偷只做其中一種。
