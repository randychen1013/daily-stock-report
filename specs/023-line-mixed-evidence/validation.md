# 023驗證

2026-11-13：20個新mixed tests通過，舊binding／lifecycle共272個不變。scripts/check.sh完整1561 Python＋9前端通過，Django check零問題、migration無漂移、sdist／wheel成功。

驗mixed原序與timestamp、interleaved重送OR保留first-ID位置、跨DTO同ID雙向衝突、後段malformed使全批拒絕、legacy subset隔離、standby／room／ignore、僅一次HMAC→parse、錯簽不解析與duplicate JSON、private repr／frozen／keyword-only。既有協作代理read-only未發現material問題，非完整EGM。

沒有DB／HTTP／clock變更或外部LINE呼叫，callback仍binding-only；沿用020實際HTTP基線。下一步須統一持久ledger／receipt遷移與發生時序／重綁規則，再atomic接失效；不以取得typed tuple當已持久去重。
