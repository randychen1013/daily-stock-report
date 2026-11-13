# 024驗證

2026-11-13：兩個DEBUG=False真實Django ExceptionReporter測試先RED（service locals有未遮蔽內容），加兩個all-vars decorator後2 GREEN。assert先確認frame存在與code/message/_或body/signature/secret/events存在，才確認全部框架mask，非空集合假通過；RED只輸出bool／固定訊息，不列值。非retry OperationalError仍傳出，DB rollback保持。

scripts/check.sh完整1563 Python＋9前端通過，含15次真實SQLite競爭的單一pytest gate；Django check零問題、migration無漂移、sdist／wheel成功。既有協作代理只讀確認最小修復與已驗in-memory control一致，business logic與純模組依賴不變。非完整EGM。

8765已重啟session53156並通過完整實際HTTPsmoke，登入／設定／跨成員／report／LINE私有web/API／CSRF／unconfigured callback均正常。沒有新migration／真實LINE／外部發送／行情下載。此finding為production reporter資料，未證實public HTTP500 response或真實事件外洩。瀏覽器控制停用，無手機／視覺驗收。
