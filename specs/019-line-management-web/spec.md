# Feature: LINE私有管理網頁與signed callback

2026-11-13，branch feat/line-management-web。服務核心沿用017/018，將已授權流程接到可操作網頁；並提供LINE部署時使用的raw body callback，沒有實際公開部署。

## BDD

1. Given本人已登入，When進入LINE連結頁，Then僅見本人遮蔽連結／最近撤銷狀態；朋友或staff不能查改私人intent／connection。
2. Given已配置channel，When建立user/group請求，Then200僅該回應顯示完整命令一次；DB／session／URL不存raw code，GET不復原。group先驗個人身份。
3. Givenclaimed候選，When本人輸入正確現行密碼，Then確認並回管理頁；錯密碼／過期／不一致需人話錯誤、不得回顯密碼或私人IDs。
4. Given本人連結，When輸入密碼撤銷，Then依018生命週期撤銷；未配置channel仍可查看與撤銷。
5. Given跨站POST或其他會員，Whencreate/cancel/confirm/revoke，ThenCSRF／owner仍拒絕。共享選股API不包含私人連結。
6. GivenLINE callback，When沒有session但raw bytes有效簽章，Then只claim候選，回固定200；錯簽403、壞payload400、超界413、缺config503、DB競爭503、已存矛盾409，沒有自動confirm或任何發送。

## Limits

唯一CSRF豁免是LINE signed callback，私人forms一律CSRF。callback無外部呼叫；原始body最多262144bytes、read(limit+1)，與016一致。一般會員上限仍64KiB。未處理LINE unfollow/leave生命周期／實際reachability，已確認不代表已投遞。瀏覽器控制停用，HTTP/模板驗證不稱視覺或手機驗收。

## TDD

代理先針對新route RED，再覆蓋正常／拒絕／錯誤／一次性／raw bytes；核心不重做。服務新增get_line_connection owner-only DTO供HTTP在解析mutation表單前驗權限，其他018行為不變。
