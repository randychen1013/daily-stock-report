# LINE測試帳號與頻道設定

2026-11-13，使用者確認目前沒有LINE官方帳號／Messaging API頻道。先準備測試用帳號；綁定核心仍可用合成資料開發，不需要現在提供密鑰。

1. 開啟[LINE官方開始指南](https://developers.line.biz/en/docs/messaging-api/getting-started/)，用自己的LINE帳號或email建立Business ID，再建立測試用LINE官方帳號。名稱可用「每日選股助手－測試」，個人資料由本人填寫。
2. 在[Official Account Manager](https://manager.line.biz/)啟用此帳號的Messaging API，再選管理此專案的Provider。Provider之後不能改掛；使用自己管理、與不相關服務分開的Provider。
3. 到[LINE Developers Console](https://developers.line.biz/console/)確認新頻道。現在是先從官方帳號啟用API，不是在Console直接新建Messaging API channel。
4. 準備Channel secret供webhook驗簽；Channel access token是另一個值，供bot資訊／訊息API使用。兩者之後放伺服器私有設定，不寫入Git、聊天或共享選股設定。
5. Bot user ID應取機器人本人的`userId`；`@...`基本ID與管理者個人的user ID不能替代。後續連線檢查會透過[Get bot info](https://developers.line.biz/en/reference/messaging-api/#get-bot-info)協助確認，避免填錯。
6. 先以手機把測試帳號加好友，再準備測試LINE群組供兩種綁定驗收。正式與測試環境使用不同頻道憑證／目的地。

網站部署到可由LINE存取的HTTPS位置、且公開webhook與綁定確認流程完成後，才有實際callback網址。本機127.0.0.1或虛構網址都不能當成已完成的外部webhook；可先完成帳號／頻道步驟，網址由部署階段提供。

目前沒有建立真實外部帳號、驗證真實LINE連線或發送訊息。配額與正式發送條件在實際接通前另核對。

本機已實作[管理頁與callback端點](../../specs/019-line-management-web/quickstart.md)，部署後的callback路徑為`/integrations/line/webhook/`。真正外部HTTPS host尚未指定，不能把本機路徑當成已接通。
