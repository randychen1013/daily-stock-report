# 官方依據

- [LINE retry key](https://developers.line.biz/en/docs/messaging-api/retrying-api-request/)與[reference](https://developers.line.biz/en/reference/messaging-api/index.html.md)：同key24小時、accepted409含accepted-request-id，超時後不能換key盲重送。
- [Notion limits與寫入503](https://developers.notion.com/reference/request-limits)：429／529遵守Retry-After，寫入503可能已提交，應讀取核對。
- [Gmail errors](https://developers.google.com/workspace/gmail/api/guides/handle-errors)：rate limits與backoff；本專案對無法確認是否已寫入的郵件採保守verify，不宣稱API一般重試會精確一次。

2026-11-12核對。未呼叫真實寄送／append／push；政策測試為模擬，不是第三方整合驗收。
