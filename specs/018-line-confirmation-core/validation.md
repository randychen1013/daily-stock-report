# 018驗證

2026-11-13，完整scripts/check.sh：1184 Python＋9前端通過，Django check零問題、migration無漂移、sdist／wheel成功，wheel含確認服務與0004。新tests/test_line_connections.py共74通過；代理先missing model RED，之後完成核心與邊界案例。

測試覆蓋fresh owner／staff拒絕、receipt fingerprint破損、group身份重查、換bot／停用、TTL exact與密碼驗證跨TTL、舊user object密碼、無效輸入／unusable、錯密碼counter持久、跨confirm/revoke五次鎖定、exact解鎖與window、成功清零、禁止默默改綁、另一會員identity拒絕、本人list私密DTO、group局部／user連帶撤銷、停用後撤銷與重複撤銷、重綁與unique／FK／kind約束。

以注入IntegrityError及SQLite BUSY_SNAPSHOT／LOCKED_SHAREDCACHE驗證confirm新增identity後與revoke cascade中途的原子回滾，並驗caller-owned nested atomic拒絕。這不是多process實際負載／競態測試；正式多實例與PostgreSQL仍未驗。

既有獨立協作代理只讀復核未發現高／中問題，非完整EGM／全新Goldfish。0004已套用忽略的本機開發DB，沒有建立假verified身份或真實LINE資料；未新增HTTP，沿用017本機HTTP基線，不宣稱新的LINE網頁驗收。server session99687仍運行；下一步HTTP／UI時重啟。

無真實LINE連線／外部通知／公開部署。資料仍截止2026-11-11、瀏覽器控制停用，未稱手機或視覺驗收。
