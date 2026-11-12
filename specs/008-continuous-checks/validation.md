# 008驗證

2026-11-12：新增狀態準備3項測試先red再green；**501項完整測試**、Django check零問題、migration零變更、sdist／wheel通過。
Ruby安全解析workflow，頂層及5個step結構正確；sh -n通過。這不是actionlint或GitHub runtime驗證。
完整SHA／固定uv／contents:read／無secrets／不持久化git credential／10分鐘timeout已逐項檢視；沒有remote，沒有在GitHub或Linux實跑，沒有CD發布。

本機以獨立/private/tmp/stock-report-ci-http.*目錄、8766埠、demo及公開ci-smoke-working-tree版本標記實際執行check_web_http.sh成功：準備私密帳號、登入／CSRF／預覽／確認、重送409、互讀200／他人寫403、草稿403、CSS及登出。
結束後socket探測確認8766關閉；原8765/login/仍200。未覆寫原DB，也未輸出測試密碼。這證明本機等效命令與清理流程，不宣稱遠端作業成功。
新helper以直接Python子程序及wait收尾，僅停止自己建立的server。既有一般開發server保持運作。

限制：Docker／actionlint未安裝；GitHub遠端、權限、branch protection、hosting／CD尚未設定。後續提供目的地與必要授權後才能啟用，不以本機測試冒充雲端部署。
