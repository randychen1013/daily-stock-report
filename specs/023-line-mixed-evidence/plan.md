# 023計畫與契約

integrations.line新增verify_line_events(body,signature,*,channel_secret,destination)->tuple[LineBindingEvent|LineLifecycleEvent,...]。同一_verified_events取得原raw事件一次；type為unfollow/leave走_lifecycle，其餘走_binding（非dict仍invalid_payload），最後共用_deduplicate，跨DTO類別同ID比較必衝突conflicting_event。空tuple、redelivery OR、first-ID position與所有limits/errors沿用016/022。沒有新public rawdict或私有helper跨模組。

tests/test_line_mixed_events.py測混合有序、重送OR、跨類別sameID整批衝突、later malformed使wholebatch拒絕、legacy subset保持、selector mode/ignore及單次HMAC/parse、private repr。只需既有依賴；完整舊binding/lifecycle／HTTP安全回歸，純模組不重跑無變更真實HTTP。下一工作不能把mixed API直接接逐事件寫入；須先統一持久event namespace與atomic batch／舊receipt遷移。
