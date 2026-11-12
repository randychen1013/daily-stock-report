# Tasks: 可配置低點比較研究核心

**Input**: spec／plan／research／data-model／contracts。
**Tests**: BDD情境見spec，純計算、來源適配及CLI先red再實作。

## Setup

- [x] T001 specs/005-swing-low-core/progress.md資源及交付範圍；建立spec／plan／research／data-model／contracts／quickstart及品質清單。

## US1／US2 — 獨立計算

- [x] T002 [US1] tests/test_swings.py 先定義明示參數、嚴格pivot、基準前提及手算符合情境，再在src/daily_stock_report/swings.py實作LowBar與compare_swing_lows。
- [x] T003 [US2] tests/test_swings.py 驗證模糊窗口完整性、候選排序／重疊、缺漏／截止／左側不足及ETF排除；錯誤與未定狀態分開。

## US3 — 本機真實研究

- [x] T004 [P] [US3] tests/test_market_swings.py先red，再在market_data/importer.py實作build_research_low_input，從同一驗證後資料取日Low，不改004輸出。
- [x] T005 [US3] tests/test_swing_cli.py先red，在cli.py加swing-research及結構化錯誤；參數必填、未定退出1。
- [x] T006 [US3] 真實QQQ資料選點研究與兩次重跑，結果留data/local/，validation.md寫實際狀態，不預設使用者例子成立。

## Validation & Delivery

- [x] T007 執行全回歸、locked/build、乾淨wheel安裝／研究命令，README.md及docs/requirements-summary.md更新實際範圍；記validation及progress，檢查diff並Git提交合併main。

T002→T003；T004可與核心平行，T005依賴公開契約，T006／T007待整合。純核心可先獨立提交，不阻擋既有003／004操作。

- [x] T008 全市場資格修正：swings.py區分已知IPO比較資格與來源缺漏，tests/test_swings.py及tests/test_swing_rs_eligibility.py驗證新股仍參與部分RS而不阻擋其他股低點；規則升v2，更新契約與驗證證據，344項及wheel通過後提交合併。
