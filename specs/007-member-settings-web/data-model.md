# 007模型

Strategy UUID、owner、name、config、revision、created／updated。SettingPreview UUID、owner、原strategy可null、expected_revision、name、config、config_digest、result、created／expires／consumed及confirmed_strategy。
StrategyRevision與strategy/revision唯一，關聯單次preview，保存該版name/config；只由確認交易產生，不提供修改歷史入口。
設定schema1精確含TW／US、benchmark、filters及可選swing；所有低點參數明示；未知鍵／憑證拒絕。
新設定只有確認後建立；現有設定CAS比對owner與revision後更新。草稿先原子claim、任何後續失敗整筆rollback；回放／過期／舊版本409。權限403，未知ID404。
草稿15分鐘，未確認僅本人可讀；已確認版本及預覽可由成員唯讀。資料未就緒時保存的是參數與當時未定狀態，不生成假股票清單。
