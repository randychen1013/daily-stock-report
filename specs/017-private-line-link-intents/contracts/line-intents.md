# Private LINE intent core v1

`webapp.line_services` public functions:

- create_line_link_intent(user,kind=user|group) -> frozen LineLinkTicket(intent_id:UUID,code:str,message:str,expires_at:datetime)。kind keyword-only；code CSPRNG token_urlsafe(24)，只回傳一次，code／message不在repr。需要有效會員及已配置bot／secret；group需同owner／同bot的verified且未revoked LineIdentity。
- get_line_link_intent(user,id) -> frozen LineIntentState(intent_id,kind,state,expires_at,claimed_at,target_suffix)。只owner，staff無例外；狀態pending／claimed／cancelled／confirmed，尚未確認且已過期則只在DTO顯示expired，GET不寫DB。target_suffix僅最後6字且不含actor／raw ID／code hash。
- cancel_line_link_intent(user,id) -> 同State，pending／claimed可取消，重複取消冪等；confirmed拒絕line_intent_confirmed。
- receive_line_binding_webhook(body:bytes,signature:str) -> frozen LineIntakeSummary(claimed,ignored,reused)。server settings取得secret／bot，再呼叫016驗簽；不接受裸事件物件／caller secret。無HTTP route。

新增models在line_models.py並由models.py匯入註冊：LineIdentity(id,owner,bot_user_id,line_user_id,verified_at nullable,revoked_at nullable,created_at)；active指verified非null且revoked為null，active owner唯一、同bot＋line_user_id唯一。只作後續驗證證據模型，本輪不提供建立verified identity的service。

LineLinkIntent(id,owner,bot_user_id,kind,identity nullableFK,code_digest unique,state,created_at,expires_at,claimed_at,claimed_actor_id,claimed_target_id)。user不能帶identity，group必有identity；state與claim欄位須一致。新intent取消本人同kind所有未確認舊intent；15分鐘TTL，每人每分鐘最多5次，line_request_limited。只存SHA256 code hash，不存code/message/raw body。

LineLinkReceipt(id,bot_user_id,event_id,fingerprint,intent OneToOne, event_timestamp_ms,created_at)，unique(bot,eventid)。fingerprint為固定binding語意（含code hash／actor／target／timestamp／kind／bot／eventid）canonical SHA256，不含redelivery flag／raw code／額外payload。

receive以單一atomic batch：相同receipt fingerprint reused，不再變更intent；衝突line_event_conflict整批rollback。只claim同bot、未取消／未過期pending code；owner仍active，kind匹配；group的captured identity仍verified／未revoked、同owner／bot，actor精確相同。錯碼／過期／inactive／wrong kind／wrong group actor忽略不消耗nonce、不製造receipt；同code不同新event不能取代先前candidate。重新確認TTL須在鎖取得後。claim與receipt一起CAS保存，沒有identity啟用或通知。

權限PermissionDenied，非法／不存在UUID Http404，輸入／前置狀態與DB競爭ServiceConflict（invalid_line_kind／line_not_configured／personal_link_required／line_request_limited／line_intent_confirmed／line_event_conflict／line_concurrent_update）。驗簽／payload沿用LineWebhookError。無profile activation／password reauth／公開webhook／send，需下輪。

settings.base預設LINE_CHANNEL_SECRET／LINE_BOT_USER_ID=None；dev／production只明確讀STOCK_REPORT_LINE_CHANNEL_SECRET／STOCK_REPORT_LINE_BOT_USER_ID；test不從環境繼承。create／receive設定不完整一律ServiceConflict(line_not_configured)，不推斷配置；get／cancel不依賴目前channel設定，仍須owner權限，確保停用／換key後可撤銷舊請求。016新增公開validate_line_configuration helper供core共用，不跨模組引用私有函式。

5/min使用最近60秒開區間created_at > now-60s；整整等待60秒後最舊一筆不再計入。
