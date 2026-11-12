# Tasks: 台美真實行情研究增量

**Input**: 本目錄spec／plan／research／data-model／contracts。
**Tests**: BDD情境見spec；來源、匯入、版本相容採TDD；真正下載獨立驗證，測試不假裝連網。

## Phase 1: Setup

- [x] T001 在 specs/004-market-data-pilot/progress.md 記資源及可交付邊界；建立spec.md、plan.md、research.md、data-model.md、contracts/market-data-api.md及quickstart.md；.gitignore排除data/local/。

## Phase 2: User Story 1 — 取得證據

- [x] T002 [US1] 先寫 tests/test_market_fetch.py 來源正常／拒絕／空值／中斷／來源識別及不覆寫測試，確認red。
- [x] T003 [US1] 在 src/daily_stock_report/market_data/fetch.py 實作固定11請求、限速、原始保存與complete/incomplete來源清單。
- [x] T004 [US1] 保存實際下載證據於 data/local/，在本目錄validation.md記不含原始行情的範圍與指紋摘要。

## Phase 3: User Story 2 — 正規化與研究計算

- [x] T005 [P] [US2] tests/test_research_schema.py 先定義schema2成熟歷史下限／已知新股／口徑隔離／schema1相容情境；確認red後在models.py、snapshot.py、screen.py實作。
- [x] T006 [P] [US2] tests/test_market_import.py 先定義來源清單、指紋、路徑、日期、無效價、重跑及缺漏gate情境並確認red。
- [x] T007 [US2] src/daily_stock_report/market_data/importer.py 實作build_research_snapshot及ResearchImport，核對provenance、樣本日曆、觀測下限與品質診斷，不暗中下載。
- [x] T008 [US2] 以真實資料離線重跑兩次，確認核心coverage及樣本範圍，結果保存data/local/，證據記validation.md。

## Phase 4: User Story 3 — 可重跑命令

- [x] T009 [US3] 在 tests/test_market_cli.py 先寫下載／匯入／品質／設定錯誤及screen串接情境；cli.py新增薄命令，不改demo／screen舊契約。
- [x] T010 [US3] 更新README.md及本目錄quickstart.md，用命令說明來源、研究限制與後續工作。

## Phase 5: Validation & Delivery

- [x] T011 依EGM新鮮上下文readiness檢視，處理具體問題並記review.md；執行完整tests、locked/build、乾淨wheel安裝及真實快照重現比對。
- [x] T012 更新docs/requirements-summary.md、docs/project-intake.md及progress.md；檢查明示路徑diff／暫存差異、分段Git提交，完成後FF合併main。

## Dependencies & Execution Order

T001→US1；T005與US1可平行；T006→T007→T008；來源及匯入介面固定後T009；全部完成後T010–012。
各代理只修改指定檔案；Git由主代理統一處理。T004可重用已取得的原始位元組及當時取得時間，不能重算成歷史公布時間。
