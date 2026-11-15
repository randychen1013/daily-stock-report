# Tasks: 全市場驗證準備

- [x] T001 即時額度、規格差異、來源可行性與私有輸入核對。
- [x] T002 SpecKit template／spec／checklist、002需求補充、技術計畫與API契約。
- [x] T003 tests/test_verification.py先missingmodule RED與數學／coverage案例。
- [x] T004 純MA／歷史RS線／全列PR／明示scope輸出。
- [x] T005 獨立審查、完整回歸／build、操作／validation／Git。
- [ ] T006 真實全市場資料取得／母體與口徑核對。
  - [x] T006a 免費Fugle／Massive真實連線與有界行情／原始母體存取驗證；不代表母體已分類完整。
  - [x] T006b 美股314交易日、三交易所完整分頁與可中斷續傳原始下載；保留來源指紋，不先標PR／上市歷史已驗證。
    - [x] T006b1 離線普通股／ADR分類與逐股缺價稽核；未知IPO保留，不縮母體。
  - [ ] T006c 台股免費價格與事件調整口徑核對；若仍無法符合既定口徑，明示缺口（已整合 TWSE/TPEx `spendi` 暫停交易紀錄，82 檔標註官方暫停交易缺日；尚餘 407 檔具未經逐日零成交／停牌證據之缺價日期）。
    - [x] T006c1 官方母體／335日曆與加權指數對帳、1986普通股候選plan、私有續傳與有界實測。
    - [x] T006c2 3914個台股原價分段（含 1 筆 404 absence proof）與1986個免費逐股股利歷史回填全部完成，各自保留進度與來源指紋。
      - [x] T006c2a 為106筆近期掛牌建立212段獨立轉板補史plan與順序佇列；不改v1身分或假造IPO。
      - [x] T006c2b 完成212段轉板補史取得、原始重疊資料對帳與真實上市歷史邊界整合（保留缺頁404誠實註記）。
    - [ ] T006c3 現金／股票股利、減資／面額變更對帳與純股本調整重建，不用含息價格替代（尚待全量零成交／缺價稽核）。
      - [x] T006c3a 離線台股原價／股利稽核與精確股份比例計算器；不冒稱實際事件已完整核對。
      - [x] T006c3b 整合官方TWSE/TPEx減資、面額變更、除權息與停牌／無量證據及轉板補史至台股調整序列；並以完成之1986檔FinMind股利完成交叉稽核（0筆遺漏配股，僅`4414`於`2025-07-03`異常參考價已由官方停牌證據排除）。
  - [x] T006d schema3區分已驗價格口徑與至少253日觀測下限，保留真實／未知IPO與整池缺價阻擋。
    - [x] T006d1 schema4保留未知短／零資料候選，MA可獨立計算、PR不誤當新股；4專用品質欄位與附件原因。
  - [ ] T006e 美股目前證券上市日、改名／類型矛盾與缺日原因核對（5,672 檔 Massive details 已全數回填完成，0 筆身分衝突；已排除 263 檔上市前假缺日，尚餘 49 檔無 `list_date`、1,003 檔上市後／未驗上市日缺價待核對）。
    - [x] T006e1 免費Overview續傳worker完成全部5672檔個股明細取得（`metadata_acquisition_complete`、`absent_requests: 0`）。
    - [ ] T006e2 補齊49檔缺上市日股之歷史reference與alias證據、核對1,003檔缺價原因，不能從首次bar推IPO。
    - [x] T006e3 全候選schema4 materializer與真實5672列試算、品質sidecar；未解除PR完整性閘門。
- [ ] T007 真實可篩選XLSX／視覺與欄位核對、Gmail本人寄送與receipt（方案一已確立保留嚴格閘門並採研究樣本版寄送；待本人於本機完成 `gmail.send` OAuth 2.0 授權寫入 `data/local/gmail-credentials.json` 後執行 `scripts/run_daily_verification.sh` 寄送）。
- [x] MVP-DELIVERY 本人新授權明示範圍之最小可用附件／Gmail，已驗receipt及附件readback，不能勾選T007；範圍見mvp-delivery.md。
- [x] T008 細粒度族群分類（如記憶體／散熱／功率元件）與各市場前 5 強綜合強勢摘要模組（含通知報告投影與覆蓋揭露）。
- [x] T009 台股全量驗證快照整合（合併轉板補史、減資／面額變更／除權息純股本還原、官方停牌／無量缺日與真實缺漏分離），補齊台股完整技術欄位。
- [x] T010 專案原生 Python `openpyxl` 獨立 `.xlsx` 匯出（總覽＋前 5 強族群／台股／美股）、整合每日執行入口 `verification_runner`（含 `--preflight` 與 `scripts/run_daily_verification.sh`）及獨立安全 Gmail 寄送 CLI（支援 `gmail.send` OAuth 2.0 與隔離 SMTP、`delivery-receipt.json`）。

T001→T002→T003/T004→T005；T006依外部資料帳號／授權與價格口徑，不得假稱完成；T007依T006、T008、T009、T010。此tasks涵蓋完整使用者目標，準備單位完成不能將T006/T007勾選。
