# 022驗證

2026-11-13：scripts/check.sh完整1541 Python＋9前端通過，Django check零問題、migration無漂移、sdist／wheel成功。新增136 lifecycle案例；代理先missing public DTO/API RED。既有136 binding案例未修改且通過。兩API另以Python -S驗官方公開dummy signature，證實不需Django/site packages。

覆蓋user unfollow／group leave無actor、不採額外actor、active與standby證據、room及非支援事件忽略、exactint64／bool／identifier／constructor／frozen／repr、壞source／metadata／deliveryContext、原bytes簽章先於parser、strictJSON／UTF8／duplicate／overflow／surrogate、256KiB／100事件邊界、同ID OR／4類語意衝突整批拒絕、保留原順序／舊timestamp、兩subset API的跨類別邊界明示。

既有協作代理read-only未見material問題，非完整EGM。純module未接HTTP／DB／clock，沿用020已驗HTTP，不重跑無變更HTTP。沒有migration／新行情／LINE API或發送。Python研究資料仍截止2026-11-11，瀏覽器控制停用，未稱手機／視覺驗收。

現有callback仍binding-only，不能把這次稱為LINE失效已會撤銷；下一單位須有mixed typed batch／跨類別持久event namespace、亂序及重綁時序規則，然後atomic撤銷並接callback。room不在第一版。
