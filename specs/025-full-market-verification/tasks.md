# Tasks: 全市場驗證準備

- [x] T001 即時額度、規格差異、來源可行性與私有輸入核對。
- [x] T002 SpecKit template／spec／checklist、002需求補充、技術計畫與API契約。
- [x] T003 tests/test_verification.py先missingmodule RED與數學／coverage案例。
- [x] T004 純MA／歷史RS線／全列PR／明示scope輸出。
- [x] T005 獨立審查、完整回歸／build、操作／validation／Git。
- [ ] T006 真實全市場資料取得／母體與口徑核對。
  - [x] T006a 免費Fugle／Massive真實連線與有界行情／原始母體存取驗證；不代表母體已分類完整。
  - [ ] T006b 美股314交易日、三交易所完整分頁與可中斷續傳下載；保留來源指紋，不先標PR／上市歷史已驗證。
  - [ ] T006c 台股免費價格與事件調整口徑核對；若仍無法符合既定口徑，明示缺口。
- [ ] T007 真實可篩選XLSX／視覺與欄位核對、Gmail本人寄送與receipt。

T001→T002→T003/T004→T005；T006依外部資料帳號／授權與價格口徑，不得假稱完成；T007依T006。此tasks涵蓋完整使用者目標，準備單位完成不能將T006/T007勾選。
