# 020驗證

2026-11-13：scripts/check.sh完整1404 Python＋9前端通過，Django check零問題、migration無漂移、sdist／wheel成功；wheel含LINE API／DTO serializer／共用JSON reader。新增tests/test_line_api.py130通過，代理先新route404 RED；抽取helpers後既有218讀寫API測試先單獨回歸通過，完整再驗。

覆蓋7端點auth／fresh owner／staff無例外、private DTO不含raw資料、owner先於JSON讀取、一次性message、不接受任意kind／額外欄位、root exactkeys／nestedduplicate／NaN／overflow／UTF8與surrogate／64KiB及較低cap、無法讀stream400、CSRF正反、密碼錯型／長度／不echo、跨操作持久counter／TTL、25/26分頁／UUID同時序排序／非法page、合成DM與group signed callback後仍需明確confirm。

既有協作代理read-only審查未見material問題，沒有新增CSRF exemption、沒有stale privatehelper引用；不是完整EGM。實際8765及新空8766 HTTPsmoke均通過，含本人LINE API／JSON CSRF403／未配置409／匿名401；8766已自動清理，8765session95637運行。沒有新migration／行情下載或外部LINE呼叫。

list API目前對本人DTO集合排序／分頁，初期量小可用，未作大量歷史負載驗證。SQLite原子失敗已驗；另有實際thread競爭實驗結果如下。沒有CORS／App專用登入／Android發行／真實LINE或HTTPS部署／通知發送；瀏覽器控制停用，無手機或視覺驗收。研究資料仍截止2026-11-11。

獨立實驗用temporary file SQLite DB／各thread獨立connection／真實check_password後的barrier，3種情境各5次，共15次forced races通過。正確密碼同intent：每次1成功＋1受控line_concurrent_update，恰1connection／verified identity。首次錯密碼：1invalid＋1競爭，持久counter1、無啟用。原counter4：1limited＋1競爭，持久counter5與lock、無啟用。receipt均保留。實際SQLite busy，未注入；SQLite3.53.1、delete journal、2秒timeout、測試MD5hasher。未驗production密碼成本／PG／WAL／multiprocess，暫存DB已清理。實驗不算在1404 pytest案例數中；重現harness另保存。
