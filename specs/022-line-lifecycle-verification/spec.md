# Feature: LINE lifecycle純驗證

依商用品質帳號與通知邊界，準備處理user封鎖官方帳號的unfollow及bot離開群組的leave。先完成可信原始證據，不改目前HTTP或資料狀態。

## BDD

1. Given原bytes簽章有效／同bot，When解析unfollow(user)或leave(group)，Then回immutable evidence含發生timestamp／mode／redelivery及private target；leave不要求或猜移除者actor。
2. Given錯簽／壞JSON／duplicate／nonfinite／錯source或必要metadata，When解析，Then沿用固定LineWebhookError且不回部分批次。
3. Given相同id重送，When語意一致，ThenOR redelivery去重；語意矛盾整批拒絕，保留原順序與timestamp，不自行判現在是否失效。
4. Given既有binding API，When共用驗簽envelope helper，Then既有136案例及全部應用回歸不變。

不處理room（忽略）、follow/join/memberLeft等（忽略），不自動恢復／確認／發送。不把刪好友都稱unfollow。TDD代理先missing public API RED。
