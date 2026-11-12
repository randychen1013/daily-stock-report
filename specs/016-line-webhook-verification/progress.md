# 016資源預估

2026-11-13，main0a9e7f0，875 Python＋9前端基線，RS文字小修54項回歸通過。使用者要求LINE個人與群組都要。這輪先縮為純簽章／綁定命令驗證API，不先公開未完成的webhook或啟用目的地。
估小至中型：A官方signature／source schema與契約、先RED；B限長raw body簽章優先驗證／命令與來源型別／不可變私有事件；C拒絕／重播／資料邊界測試、回歸／文件／Git。預留修正與下一步私有intent資料模型接續。精確token／quota不可讀，使用可回覆既有代理，不重試新增quota失敗代理。

本輪不存token／nonce、不處理OAuth／真實帳號、不建立公開route、不發訊息。真正綁定還需owner-only intent、nonce hash／expiry、個人身份／群組actor比對與確認、event id持久去重；不能把驗簽成功當綁定或已投遞。若資源不足先交付純模組，保留後續狀態，不跳過安全拒絕。

完成：1010全回歸＋9前端、另1官方固定向量後136個LINE子集合通過（現1011 Python）；獨立只讀復核＋156型別變體無確定缺陷。未改webhook公開路徑或啟用connection。下一單位私有一次性intent核心，需先界定code hash／15分鐘TTL、owner-only、group actor需對應個人身份、持久eventid去重，確認／reauth與公開HTTP可分下一單位；驗證成功不得自動啟用。現有8765 session89003。
