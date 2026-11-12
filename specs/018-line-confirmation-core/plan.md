# 018計畫

LineConnection屬owner，captured identity、bot／kind／target、confirmed intent、created／revoked；active(owner,kind)唯一。LineIdentity既有active owner及(bot,user)唯一。LineReauthGuard以owner OneToOne，15min window內五次錯密碼鎖15min，持久且不得因拋錯rollback；成功清零。鎖owner→intent／connection／identity順序，SQLite CAS／unique／atomic；只測SQLite。

line_connection_services.py公開confirm/list/revoke，不跨模組引用017私有helper；共用公開require_member／retryable_database_error／validate_line_configuration。本人查詢可不用channel，confirm需有效同bot設定，撤銷不需。收到claim的LINE actor與target需檢查，receipt必須與保存claim重新計算fingerprint一致。user actor=target，group actor=當前captured active identity。保留intent confirmed狀態及receipt，撤銷寫revoked時間，不抹歷史。

API／錯誤詳見contract。無新依賴／不連網。DB CHECK限制kind與identity非null等，涉及跨FK欄位由服務在owner鎖下再檢查。先測試，再models／migration與service，最後docs／全回歸／build／Git；HTTP留下一單位。

確認／撤銷使用atomic(durable=True)，拒絕外層非測試transaction，避免caller將錯誤計數回滾。密碼驗證後再讀clock／重查intent expiry，不讓驗證耗時越過TTL仍成功。
