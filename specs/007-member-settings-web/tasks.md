# Tasks: 成員設定保存與網頁

**Input**: spec／plan／research／data-model／contracts。
**Tests**: 純設定與服務TDD；框架／模板先整合，再做HTTP／安全行為驗證。

- [x] T001 建立本目錄資源／設計與品質清單，查核官方框架相容性；pyproject.toml／uv.lock加入依賴。
- [x] T002 [P] [US2] strategy_config.py及test_strategy_config.py嚴格設定與digest，先red再green。
- [x] T003 [P] [US1] webapp/models.py、services.py、migrations及test_settings_service.py，先寫測試；代理中斷後主代理完成所有權、active身分、previewTTL、CAS／單次確認／history及驗證。
- [x] T004 [US3] webapp/settings、security.py、manage.py，分離環境、登入節流／session／CSRF／CSP及create_member命令。
- [x] T005 [US2] webapp/forms.py、evaluation.py、views.py、urls.py及templates／static，串接設定／預覽／確認與唯讀分享。
- [x] T006 [US1] test_web.py及相關環境／來源測試覆蓋HTTP允許／拒絕、CSRF、節流、Cookie、XSS、密碼修改、未就緒及重送／舊版。
- [x] T007 執行全回歸、migrations drift、Django checks／部署check、build／wheel、實際本機HTTP；結果記validation.md，檢視後修正具體問題。
- [x] T008 更新README及開發接續、Git分段提交合併main；服務本機可啟動，帳號／key／DB不進Git。

T002與T003可平行；T004基礎先供資料服務測試，T005依服務與設定契約；T006–008完成後才稱本增量可用。持續授權下完成一段後繼續下一段，不要求例行繼續確認。
