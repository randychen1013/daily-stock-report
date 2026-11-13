# 官方邊界（2026-11-13查核）

[LINE事件表](https://developers.line.biz/en/docs/messaging-api/receiving-messages/)定義unfollow為封鎖官方帳號，leave為官方帳號離開／被移出群組或多人聊天；memberLeft是另一事件，不能混用。刪好友不全等於封鎖。[官方schema](https://raw.githubusercontent.com/line/line-openapi/main/webhook.yml)group／room source有chat ID，不可要求leave一定有user actor。

[重送文件](https://developers.line.biz/en/docs/messaging-api/receiving-messages/#webhook-redelivery)說明重複／順序可能變動，timestamp是事件發生時間。工程推論：不能以抵達順序或任意新鮮度cutoff當現在狀態，也不因follow/join自動恢復會員收件授權。

本輪只支援產品需要的user/group，room忽略；opaque identifier、bounded int、mode evidence與batch policy均是本專案保守契約，不宣稱官方完整schema檢查。持久ledger／時序設計仍需下一單位。
