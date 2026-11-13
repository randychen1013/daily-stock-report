# 022計畫

integrations/line.py同一私有整合內抽_verified_events(body,signature,*,channel_secret,destination)，保留HMAC先於parse、256KiB／100events與strict JSON；binding public呼叫同helper，外部介面不變。

新增LineLifecycleEvent frozen fields event_id reprFalse,event_type(unfollow|leave),source_type(user|group),target_id reprFalse,timestamp_ms,mode(active|standby),is_redelivery bool。兩種mode保留為證據，consumer不得把parser當授權／當前狀態。

verify_lifecycle_events public與binding同簽章；新增_lifecycle解析，只檢所支援event。unfollow必source user/userId；leave必group/groupId、不取actor；leave room直接忽略。timestamp exact int0..2**63-1／eventid與target opaque ASCII1..128／mode列舉／redelivery exactbool，dataclass建構亦驗。去重OR且矛盾拒絕，無clock／Django／network／DB。跨binding與lifecycle event-ID持久衝突與亂序撤銷由下一單位ledger統一，這裡各public函式僅驗自己類別，不稱完整webhook schema。
