# 開發恢復點（2026-11-13）

本輪最後完整單位024已驗證，先讀本文件與development-status，勿重做環境／下載／帳號。main最新提交用git log確認；檢查git status後建立短期feat分支。使用者已授權持續開發與Git，沒有例行確認待問；下一單位需完整資源預估。當前長上下文餘裕不足以安全完成整個ledger migration／backfill／競態與時序整合，已保留完整驗證及恢復資料，不能把該未做工作標完成。

已可用：LINE私人管理網頁／7個v1 API、一次性碼hash／TTL／限流、signed binding callback、本人密碼再次確認／durable失敗限制、DM與group actor證據、手動撤銷。callback仍只呼叫receive_line_binding_webhook；未配置真實channel、HTTPS／遠端Git、沒有發送。帳號指南docs/integrations/line-setup.md已依使用者『尚未建立』準備。

純API：integrations.line的verify_line_events會一次驗簽／strict parse整個mixed typed tuple，跨binding/lifecycle同ID拒絕；兩個舊subset API相容。LineLifecycleEvent支援user unfollow與group leave，保留active/standby／發生timestamp，無actor、room忽略、無clock／DB副作用。尚未接失效撤銷。

下一工作建議先完整設計與審查（以下為工程接續方向，未實作）：

1. 統一持久(bot,event_id) namespace／canonical fingerprint，讓binding與lifecycle無法各自接受同ID；規劃舊LineLinkReceipt遷移／backfill及corrupt資料處置。不要兩個獨立交易依次parse／寫入；typed tuple先完整驗完再同一atomic batch。
2. 以LINE發生時間處理延遲／亂序，研究binding receipt的event_timestamp_ms作activation證據。不能直接用arrival或server verified_at猜provider先後，也不解析opaque ID推順序。同ms歧義、重綁前後與已見失效再confirm均須明示fail-closed規則與tests。
3. leave無移除者actor，要依同bot/group target處理全部相關連結；unfollow依已驗身份與既有撤銷生命週期設計。follow/join不自動恢復會員收件授權。尚無真實LINE lifecycle或reachability驗收。
4. 決定owner鎖→intent／identity／connection／event鎖序，測跨owner共群、同event競爭、全批rollback／cancel／revoke／confirm、升級前receipt及inactive會員；SQLite已用真競爭gate，不稱PG／多process通過。
5. 只有上述準備完成才將mixed receiver接現有callback，維持唯一CSRF豁免與raw bounded read，固定JSON／status、沒有投遞。仍需商用行情／日曆／owner／provider就緒政策後才能發送。

目前5個LINE ORM models位於line_models.py：Identity／Intent／Receipt／Connection／ReauthGuard；0003與0004已套用本機DB。024只加Django sensitive_variables()於create／receive，確保DEBUG=False unexpected DB error report不含raw nonce／body／signature／secret。pure module仍標準庫。

已驗：1563 Python＋9前端、check／migration drift／sdist／wheel、8765真實HTTP；021單一pytest自動跑15次file SQLite forced races。最新scope證據見024validation。研究真實資料仍固定2026-11-11、11回應5029列，沒有新增下載／正式全市場或授權。Work瀏覽器控制停用，未視覺／手機驗收。

本機http://127.0.0.1:8765/，LINE頁/connections/line/；工具session53156，停止前核對自己的程序，若已消失先查lsof，不殺陌生PID。重啟用.venv/bin/python -m daily_stock_report.webapp.manage runserver 127.0.0.1:8765 --noreload。帳密只在忽略的data/local/web-development/local-test-accounts.json，勿輸出或提交。

完整檢查：UV_CACHE_DIR=/private/tmp/daily-stock-report-uv-cache UV_PYTHON_INSTALL_DIR=/Users/randychen/randy_project/daily_stock_report/.local-python sh scripts/check.sh。獨立HTTP需新空STOCK_REPORT_STATE_DIR與8766，sh scripts/check_web_http.sh，會unset真實LINE env並自動清理自身程序。Git staging用明確paths，務必檢查cached diff結果成功才commit／merge。
