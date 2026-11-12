# Tasks: 私有LINE intent核心

執行紀錄依spec／plan與017契約整理；細項清單於核心實作後補齊，不聲稱先完成完整SpecKit任務生成流程。BDD情境先於實作，代理先驗missing model RED。

- [x] T001 資源／spec／plan／契約與EGM格式設計筆記；明示退出互動審批workflow。
- [x] T002 [US1] tests/test_line_link_intents.py先RED，驗owner／hash／TTL／rate／group證據。
- [x] T003 [US1] line_models.py三模型／0003 migration、line_services.py create/get/cancel。
- [x] T004 [US2] signed intake／CAS claim／receipt去重與衝突整批rollback；不啟用identity。
- [x] T005 [US2] 錯碼／過期／身份撤銷、CODE碰撞／DB競爭／DB約束測試。
- [x] T006 settings與test隔離、LINE config公開helper及SQLite extended busy回歸。
- [x] T007 獨立只讀審查、完整回歸／migration／build／本機HTTP驗證。
- [x] T008 quickstart／validation／README／接續索引、diff與Git提交合併main。

T001→T002→T003→T004；T005與T006可按不同檔案平行；T007與T008於核心穩定後收尾。
