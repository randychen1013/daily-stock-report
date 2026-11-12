# 013驗證

2026-11-12至13，本機Python3.14.10。738 Python＋9前端全數通過，Django check零問題、migration零變更、sdist／wheel完成。106項新增API測試由既有代理依契約編寫：最先session404 RED，再並行完成實作／其他行為測試；並非每個端點分別觀察RED。中間測試有錯誤monkeypatch到不存在屬性，代理修正後106單檔及整套通過，未把該錯誤當產品缺陷。

六端點owner／friend讀取、匿名JSON401、停用拒絕、所有非GET405、私有草稿／email／password／sessionid未外洩、no-store、staff無can_edit例外；跨版本固定結果、非法UUID JSON404、兩列表25／26筆不漏不重複、非法頁碼400／超頁404、損壞report409、無重新計算／產品寫入皆通過。

HTML詳情與JSON共用get_strategy_state，report驗證從view抽成report_services供兩者使用，相關HTML／服務回歸全過。Wheel新api_views及report_services逐位元與已測source一致，未聲稱本輪另做乾淨安裝。

重啟8765後，現有私有demo帳號HTTP完整流程及全新隔離8766均通過，包括六API／can_edit／匿名JSON401，以及既有登入、設定、清單、圖表、報表；8766自動停止。8765 session59430運行中。

新審查代理因usage limit失敗，沒有把它稱作已審；改由已可用既有代理只讀檢查主代理實作，未發現確定缺陷。非完整EGM五階段；Work瀏覽器控制停用，無視覺或手機驗收。無新資料下載／實際通知／公開部署／原生Android交付。

需求同步：docs/project-discovery的ba140a8確認Notion每日頁面含完整股票表格，LINE私訊與群組都要；此需求提交已帶入本分支，API不改通知形式。
