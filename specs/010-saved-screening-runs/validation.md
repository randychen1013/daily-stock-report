# 010驗證

2026-11-12；543 Python＋9前端通過；Django check零問題，migration drift零、sdist／wheel成功。22項新測試涵蓋同版去重、隔日舊行情、owner／staff拒絕、過期版本、計算中改版／停用、無CSRF、資料未就緒／非法結果、舊版歷史與批次狀態。最初先確認缺少ScreeningRun的RED，再完成模型與服務。

本機DB成功套用0002，重啟8765。smoke_web.py及全新隔離8766兩套實際HTTP均通過：本人refresh、CSRF拒絕、重複沿用同一URL、stale409、friend唯讀歷史與拒絕更新、匿名要求登入，以及所有既有登入／設定／圖表流程。隔離server自動停止，不影響8765。CLI在隔離state回報processed1／reused1／created0／not_ready0／conflicts0。

Wheel確認包含新service／view、0002 migration及全部3個templates；本輪未另做乾淨wheel環境安裝，沿用先前已證實的打包路徑並檢查產物內容。沒有把內容檢查稱為安裝測試。

讀取目前頁面固定使用同一revision的history及run，避免跨讀取混版。設定已更新時原run仍可查；資料未就緒沒有空matches冒充正常。不可變限應用介面，非資料庫不可修改保證。

使用SpecKit現有spec／plan／tasks模板及prerequisite檢查；無extensions.yml hooks。未執行EGM完整五階段審查，不冒稱完整審查。既有代理額度限制，主代理完成實作與回歸。Work瀏覽器控制停用，未做視覺驗收。

限制：沒有新行情下載、cron、通知投遞、雲端部署或手機App；來源仍demo或明確本機研究。執行日與行情日不同。歷史表格使用保存設定／結果，圖表連結仍使用目前來源，尚不重現舊快照圖表。
