# LINE mixed evidence API

從`daily_stock_report.integrations.line`匯入verify_line_events。簽章呼叫與016/022相同，回有序tuple，元素為LineBindingEvent或LineLifecycleEvent。一次驗簽／strict parse後，整批支援事件都完成驗證才返回；同ID跨類別或語意衝突拒絕，重送OR旗標，保留首次ID位置。

```sh
uv run --locked pytest tests/test_line_mixed_events.py tests/test_line_webhook.py tests/test_line_lifecycle.py
sh scripts/check.sh
```

兩個舊subset API保持相容。新API供下一步統一持久接收使用，現在仍沒有DB／HTTP接入。不要在完整tuple取得前寫入，也不能把取得tuple當已完成持久去重或會員授權；下一單位須atomic ledger與既有receipt遷移／亂序及重綁規則。
