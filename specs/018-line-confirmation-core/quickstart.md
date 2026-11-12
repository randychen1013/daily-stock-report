# LINE確認／撤銷核心操作

先套用0004：`uv run --locked stock-report-web migrate --noinput`。獨立驗證：

```sh
uv run --locked pytest tests/test_line_connections.py tests/test_line_link_intents.py
sh scripts/check.sh
```

Django已啟動的伺服器程式呼叫`webapp.line_connection_services`三個public service，詳見[契約](contracts/connections.md)。先由017建立／接收signed claim，owner以當前密碼confirm才會建立私人connection；不是收到LINE事件就啟用。user身份必須先確認，再開group請求，group的LINE actor必須相同。

確認／撤銷是durable transaction邊界，不可放在caller atomic或ATOMIC_REQUESTS中。每人兩種操作共用持久密碼失敗限制：15分鐘內5次錯誤，鎖15分鐘，鎖內不延長。不要把密碼放命令列／日誌／測試輸出，這些API僅供下一輪受session＋CSRF保護的HTTP adapter。

不能默默改綁；先用當前密碼撤銷，再建立新intent。group撤銷只影響群組；user撤銷連帶identity、相關group與未確認請求，收件證據歷史仍保留。停用channel後也能本人查詢／撤銷。list僅回本人遮蔽資訊，他人共享選股設定不包含連結。

這裡沒有HTTP頁面／callback、真正LINE帳號、通知排程或發送；active只表示app已確認該連結，正式投遞仍要資料、授權、環境與生命周期檢查。設定指南見[LINE準備](../../docs/integrations/line-setup.md)。
