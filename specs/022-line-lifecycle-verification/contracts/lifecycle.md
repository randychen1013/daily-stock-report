# LINE lifecycle evidence v1

from daily_stock_report.integrations.line import LineLifecycleEvent,verify_lifecycle_events,LineWebhookError

verify_lifecycle_events(body:bytes,signature:str,*,channel_secret,destination)->tuple[LineLifecycleEvent,...]。config與limits／signature／strictJSON／destination沿用016。同batch同id語意（含type/source/target/timestamp/mode）一致去重，is_redelivery OR；衝突conflicting_event，不返回部分結果。只處理unfollow+user及leave+group；leave+room忽略，其餘type忽略。任何raw event不是dict仍invalid_payload。已識別且支援類別必要欄位缺／錯invalid_event；不要求leave userId，也不回actor／rawpayload。

frozen DTO fields：event_id(str reprFalse)、event_type(str unfollow|leave)、source_type(str user|group)、target_id(str reprFalse)、timestamp_ms(int nonbool 0..2**63-1)、mode(active|standby)、is_redelivery(exactbool)。unfollow只能user，leave只能group；identifier沿用opaque ASCII1..128。constructor違反亦LineWebhookError invalid_event。timestamp是發生時間，無freshness cutoff或排序；mode兩值均保留，後續policy決定處理，不自動變更app。

其他errors同016：not_configured／invalid_payload／body_too_large／invalid_signature／wrong_destination／events_too_large。無DB／HTTP／code／confirm／revoke／follow reactivation／send。本API不是完整LINE schema或跨類別global去重器，下一單位須統一持久event ledger與發生時序，不直接逐條接到production callback。
