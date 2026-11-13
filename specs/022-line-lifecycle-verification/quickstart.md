# LINE lifecycle純驗證

`daily_stock_report.integrations.line`公開verify_lifecycle_events與LineLifecycleEvent。呼叫簽章與verify_binding_events相同，傳原bytes、X-Line-Signature、server channel_secret與bot destination；不要先decode／重編碼，敏感值不記錄。

回tuple是unfollow(user)或leave(group)證據，沒有actor、沒有app state change。timestamp是發生時間，保留原順序／active或standby／redelivery；同ID一致OR去重，矛盾整批拒絕。follow／join不自動恢復授權，room與其他type忽略。

```sh
uv run --locked pytest tests/test_line_lifecycle.py tests/test_line_webhook.py
sh scripts/check.sh
```

純標準庫，已以Python -S驗官方dummy vector，不依賴Django。錯誤只看固定LineWebhookError.code，不記body／簽章／IDs。

此功能尚未接HTTP callback或DB撤銷；現有callback仍只處理binding。後續需一次驗證整個支援事件集合、跨類別event ID統一持久ledger、可靠的亂序／重新綁定比較，再atomic更新connection／identity／intents。不能直接依arrival順序逐條撤銷，也不能把本parser當LINE失效處理已完成。
