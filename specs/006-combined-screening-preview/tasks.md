# Tasks: 多條件組合預覽核心

**Input**: spec／plan／research／data-model／contracts。
**Tests**: BDD情境見spec，preview先red後green。

- [x] T001 建立本目錄資源、spec／plan／research／data-model／contracts／quickstart及品質清單。
- [x] T002 [US1] tests/test_preview.py先寫disabled／AND／母體排名不變，在src/daily_stock_report/preview.py實作SwingRule／preview。
- [x] T003 [US2] tests/test_preview.py驗證市場獨立gate、個股未知及已知IPO排除、非法規則與輸入不變。
- [x] T004 真實資料相同來源ID／manifest指紋核對及兩次重跑，結果留data/local，validation.md記證據；全回歸／locked/build／乾淨wheelAPI驗證。
- [x] T005 README.md及docs/requirements-summary.md更新範圍、progress接續命令，檢查diff與Git提交合併main。

T001→T002／T003→T004→T005。模組僅組合既有輸出，不改RS／swing；不新增保存／帳號／前端或通知。
