# LINE connection core v1

public webapp.line_connection_services:

- confirm_line_link_intent(user,intent_id,*,password) -> frozen LineConnectionState(connection_id:UUID,kind:str,state:active|revoked,target_suffix:str,created_at:datetime,revoked_at:datetime|None)。只owner、fresh active、claimed未過期、同目前bot配置、receipt語意fingerprint有效。user actor=target；group identity必須同owner／bot、verified且未revoked，actor相等。正確現行密碼後user新建LineIdentity verified_at與LineConnection；group引用既有identity。intent CAS claimed→confirmed。同owner同kind已有active或user已有active identity拒絕line_already_connected；另一owner同bot/user已active拒絕line_identity_unavailable，不回owner或raw ID。重複確認line_intent_confirmed，不默默改綁。
- list_line_connections(user) -> tuple[LineConnectionState,...]，僅目前user全部active／revoked按created_at,id排序，不接owner參數，不依賴config，無raw IDs／identity／secret／code hash。state只依revoked時間，不表示可投遞。
- revoke_line_connection(user,connection_id,*,password) -> State。owner／staff無例外；需現行密碼；重複撤銷同state（仍需密碼）。撤group只撤該connection並取消本人group未確認intents；撤user連帶所有引用identity的本人connection、identity及所有本人未確認intents。receipt不刪，channel停用仍可撤。

LineConnection欄位id,owner,identity FK(nonnull PROTECT),bot_user_id,kind(user|group),target_id,confirmed_intent OneToOne PROTECT,created_at,revoked_at(nullable)。active(owner,kind)唯一，kind有DB CHECK。
LineReauthGuard owner OneToOne primary key PROTECT,failed_attempts(default0),window_started_at(nullable),locked_until(nullable)。所有confirm/revoke共用；now鎖後取得，自第一次失敗起算15min固定window，window_start<=now-15min重設；1-4錯line_password_invalid，5錯起line_reauth_limited／鎖至now+15min，鎖內嘗試不延長。解鎖邊界now>=locked_until重設；正確密碼重設。password非str／空／>1024字或unusable視為錯誤，不存密碼。錯誤計數必須在回傳ServiceConflict前commit，不可raise造成rollback；不接caller reauth token或verified_at。

權限PermissionDenied，非法／不存在UUID Http404。ServiceConflict：line_not_configured、line_intent_not_claimed（pending／cancelled）、line_intent_expired、line_intent_confirmed、line_proof_invalid（receipt或candidate不一致）、line_identity_unavailable、line_already_connected、line_password_invalid、line_reauth_limited、line_concurrent_update。DB retryable依既有判斷；IntegrityError整批rollback為line_concurrent_update。

receipt fingerprint依017相同canonicalkeys bot,event_id,kind,actor,target,code_digest,timestamp_ms重建；不需raw code，timestamp從receipt讀，fingerprint須64小寫hex且compare_digest。候選bot／owner、identity仍適用，receipt必存在。服務不產生raw webhook／credentials日誌、不啟用通知或送出。

confirm／revoke是durable transaction邊界，不得包在呼叫者atomic／ATOMIC_REQUESTS交易裡；錯誤counter需在ServiceConflict送到呼叫者前真正提交。Django durable nesting RuntimeError會拒絕這種不受支援的組合，不能降為普通atomic再略過保護。本專案ATOMIC_REQUESTS預設false。
