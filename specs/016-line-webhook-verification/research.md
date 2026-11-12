# 官方依據

2026-11-13核對：[signature](https://developers.line.biz/en/docs/messaging-api/verify-webhook-signature/)指定先對未改寫body做HMAC-SHA256／base64，比對x-line-signature；不可先deserialize／重編碼，不能用來源IP代替。
[Webhook接收](https://developers.line.biz/en/docs/messaging-api/receiving-messages/)及[LINE官方OpenAPI](https://raw.githubusercontent.com/line/line-openapi/main/webhook.yml)提供destination U32hex、events空陣列、mode／timestamp／eventid／deliveryContext、user/group source。group userId可能缺；本模組因此不能把缺actor事件當已授權綁定。
官方eventid為ULID，本模組當opaque識別而不解碼時間；source IDs也不猜group內部格式。上述262144bytes／100events上限是工程限制，不稱官方上限。搜尋曾出非官方鏡像，未據此實作，改讀LINE官方raw schema。
