# 007介面

純設定：default_settings、validate_settings、settings_digest；SettingsValidationError.issues以ValidationIssue表達。無輸入修補或隱藏策略預設。
服務：list_strategies(user)、get_strategy(user,id)、get_preview(user,id)、create_preview(user,*,strategy_id=None,name,config,expected_revision=None,evaluator=None)、confirm_preview(user,preview_id)。所有方法驗證active authenticated user；草稿與寫入限本人；read策略可跨人。
ServiceConflict.code區分stale_revision、replayed_preview、expired_preview、invalid_preview；交易失敗不部分保存。

GET /login/公開；POST /login/節流與CSRF。POST /logout/；GET/POST /password/change/本人密碼。
GET / 為共享列表；GET /strategies/<uuid>/唯讀；GET/POST /strategies/new/與/<uuid>/edit/本人編輯及產生草稿；GET /previews/<uuid>/本人預覽；POST /previews/<uuid>/confirm/本人單次確認。
不得用GET修改，不接受owner_id決定身分，不提供admin或公開註冊。所有POST保留CSRF；頁面private no-store，CSP禁止inline／第三方腳本，僅允許本站封裝模組（009圖表），環境／版本／資料明示。
