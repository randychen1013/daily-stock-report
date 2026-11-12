# 017驗證

2026-11-13：scripts/check.sh完整1110 Python＋9前端通過，Django check零問題、migration無漂移、sdist與wheel完成；wheel含LINE服務／模型／0003。新增93個私有intent案例與6個runtime/test config隔離案例。代理先缺models RED，修正3處過度約束測試假設（app label／遮蔽符號）後GREEN，沒有以產品改動迎合。

涵蓋owner／staff拒絕、inactive fresh檢查、hash-only／私密repr、15分鐘exact TTL、5/min開區間邊界、同kind替換／code碰撞rollback、group同owner／bot／verified／revoked與actor、raw signature、持久去重與event語意衝突整批rollback、錯碼不消耗、DB約束、基本及extended SQLite busy。既有協作代理另只讀檢查模型／migration／service，未發現高／中風險缺陷；不是完整EGM五階段或全新Goldfish。

0003已套用本機開發DB，未建立假verified身份。8765已重啟並通過既有實際HTTP煙霧（登入／CSRF／跨會員／preview／confirm／run／圖表／三報表／JSON API）；不把這次稱為新LINE HTTP流程驗證，因本輪尚無該route。當前server工具session99687。

未連真實LINE、未發送／啟用通知。SQLite已驗，PostgreSQL未驗。瀏覽器控制停用，無圖表視覺或手機驗收。原始資料仍截止2026-11-11，沒有新行情下載。
