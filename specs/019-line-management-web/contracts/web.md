# LINE web v1

所有private routes需現有session／fresh active member，GET無DB寫入，POST CSRF，Cache-Control private,no-store。HTML僅人話固定錯誤；ServiceConflict409；PermissionDenied403／Http404404。POST form-urlencoded，拒絕未知／重複keys（csrfmiddlewaretoken例外僅允許單一值）、非form400；密碼不echo。

- GET /connections/line/ name line-connections：本人active與最近10筆revoked；未配置說明設定尚未完成，不印server config。
- POST /connections/line/requests/ name line-intent-create：exact kind=user|group（加csrf token），成功200ticket page顯示ticket.message一次；不可放session／URL／DB。其他kind400。若group無personal identity則409。
- GET /connections/line/requests/<str:intent_id>/ name line-intent-detail：owner-only狀態／遮蔽target，完整code不可復原。
- POST 同上/cancel/ name line-intent-cancel：exact空form（csrf可），owner取消後302 detail。
- POST 同上/confirm/ name line-intent-confirm：exact password:str非空<=1024（csrf可）；owner檢查先於form，服務決定密碼成功／節流，成功302 line-connections。缺／錯型form400不執行密碼嘗試；值錯誤由018持久節流。
- POST /connections/line/<str:connection_id>/revoke/ name line-connection-revoke：同password form，owner先查後parse，成功302 line-connections。新增公開get_line_connection(user,id)->018 State，fresh owner-only／404／403，不依賴config，不寫DB。

public authenticated-by-signature route:
- POST /integrations/line/webhook/ name line-webhook，login_not_required＋csrf_exempt僅此處；不用cookie／member身份授權，raw read(262145)，X-Line-Signature不重編碼。只呼叫receive_line_binding_webhook(body,signature)；成功固定JSON {ok:true}200，不回counts／private metadata。GET等405 AllowPOST；超長413；invalid_signature403；其他LineWebhookError400；line_not_configured／line_concurrent_update503；line_event_conflict409。其他可預期ServiceConflict固定409，不echo message。沒有網路呼叫／confirm／send。

templates nav新增LINE連結，說明私訊先個人、再群組；確認與個人撤銷的連帶影響可見，只有claimed顯示確認form，無code復原。Code包含於text/code普通autoescaped模板，不用safe／inlineJS／外部資源。
