# Feature: LINE本人確認與撤銷核心

2026-11-13，branch feat/line-confirmation-core；依嚴格帳號／外部憑證隔離要求延伸017，安全參數為工程設計而非新使用者偏好。

## BDD驗收

1. Given本人active、同bot未過期claimed且receipt證據一致，When再次輸入正確現行密碼，Then單次confirm並保存私人connection；user建立verified identity，group核對既有身份，不能因驗簽自動啟用。
2. Given他人／staff／inactive、尚未claim／過期／取消／換bot或receipt破損，When確認，Then拒絕且不建立連結。
3. Given五次密碼錯誤，When確認或撤銷，Then第五次起鎖15分鐘；計數跨intent及兩種操作，錯誤交易仍持久，重啟服務不清除。
4. Given已綁本人或LINE user被另一會員占用，When確認，Then拒絕，不偷偷改綁；需本人撤銷再重建。
5. Given本人私人連結，When正確密碼撤銷，Thengroup僅撤group，user會連帶撤銷身份及其group；未確認請求取消，receipt保留。停用channel仍可撤銷。
6. Given其他會員可以讀篩選設定，When讀私人connection，Then仍拒絕。DTO僅遮蔽後綴，不能透過共享API取得raw ID。

## Scope

新增LineConnection、LineReauthGuard及0004；明確service API、模型約束、錯誤／邊界tests。沒有新增HTTP、公開callback、通知訂閱／送出或LINE帳號。連結確認不等於現在可正式投遞，仍需全套資料／授權／環境政策。

## TDD／成功條件

代理依契約先missing module RED，再實作服務；核心權限／密碼節流／證據／atomic／撤銷皆GREEN，全回歸／migration／build通過後提交main。EGM沿用017設計note邊界，未啟動需逐節人工核准的draft workflow。
