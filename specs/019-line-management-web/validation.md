# 019驗證

2026-11-13：scripts/check.sh完整1274 Python＋9前端通過，Django check零問題、migration無漂移、sdist／wheel成功；wheel含兩個HTTP adapter與四模板。新tests/test_line_web.py共90通過，代理先新route404 RED。

覆蓋私有session／fresh active／owner與staff拒絕、嚴格forms、CSRF正反向、一次性ticket不入session／URL／DB、GET無法復原、密碼不echo且五次鎖定持久、完整合成DM→group建立／rawsigned callback／待確認／密碼confirm／revoke、停用後撤銷、shared API不含private link。驗證callback無session／CSRF token可驗有效HMAC，但不自動啟用；原Unicode／空白bytes、壞簽403／payload400／body413／101events400／config與busy503／conflict409／receipt重送／固定JSON與method405。

既有協作代理只讀審查未見material security問題，指出最近撤銷排序原用created_at；已改按revoked_at排序，新增12筆反向時間資料驗最近10筆。非完整EGM或全新Goldfish。

實際本機8765與新空狀態8766 HTTPsmoke均通過，含新LINE頁／CSRF／未配置409／匿名redirect／callback無配置503，8766已自動停止，8765目前session52027。未配置測試強制unset LINE runtime env；合成已配置流程由Django test client隔離驗證，沒有真實LINE或外部發送。瀏覽器控制停用，沒有視覺／手機驗收。

沒有新migration或行情下載；真實研究資料仍截止2026-11-11。尚無公開HTTPS host、真實channel／provider驗收、LINE unfollow/leave生命周期或投遞worker。active是app已確認，不能稱LINE已接受或收到訊息。
