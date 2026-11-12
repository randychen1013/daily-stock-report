# 015驗證

2026-11-13：875 Python＋9前端通過，Django check零問題、migration零變更、sdist／wheel完成。112項新增寫入測試由代理依契約編寫，先新路徑404 RED，再與實作並行補案例；不是每個案例單獨觀察RED。兩個空body測試原因為Django Client省略Content-Type而先415，補明確header後按契約400，沒有修改產品迎合錯誤fixture。

涵蓋preview→confirm→update、private owner／staff拒絕且不eval、單次確認／過期／stale、run新增／重用、嚴格JSON media／root／keys／所有層duplicates／NaN／overflow／UTF8／surrogate／64KiB、控制姓名拒絕／HTML文字、Settings issues只code/path、計算中停用／改版拒絕、匿名／停用／非法id與methods、實際CSRF Client及foreign origin拒絕。原六GET與HTML依賴回歸通過。

api_common／api_serializers為公開共用邊界，無私有跨模組呼叫。CSRF failure僅API安全代碼，HTML沿用Django；session增加非秘密app metadata。未關閉middleware、未新增CORS／API密碼登入／bearer tokens。request.read(limit+1)限讀，不只相信Content-Length。

8765與全新隔離8766實際HTTP都通過：真實cookie/header CSRF、JSON新preview／owner讀／friend403／confirm與replay409／修改第二版／run201→200／foreign403／stale409／app metadata，以及全部既有流程。8766自動停止，8765 session89003運行中。Wheel的common／serializers／write_views／csrf逐位元等於source。

獨立既有代理只讀審查主代理實作，未發現確定缺陷；非完整EGM五階段。瀏覽器控制停用，未做視覺／手機操作。沒有新行情下載、真正通知、公開部署或原生App；API run仍只對目前來源計算，data_unavailable不是0檔。
