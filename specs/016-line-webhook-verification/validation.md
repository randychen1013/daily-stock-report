# 016驗證

2026-11-13：整套1010 Python＋9前端通過，Django check零問題、migration零變更、sdist／wheel完成。之後新增1個LINE官方固定簽章向量，再跑136個LINE子集合通過；現有共1011 Python案例已驗，不把新增向量說成已包含於先前1010那次全跑。

代理先missing integrations module RED，再完成135個合成HMAC／signed JSON／source／bounds／dedupe／privacy案例。曾加一個1200層JSON期待拒絕，但契約無深度上限且合法可解析，移除該未約定斷言，沒有修改產品迎合。官方公開dummy vector固定signature通過，並以Python -S＋PYTHONPATH=src證實不依賴site packages／Django。

簽章錯誤decoder sentinel證明不先parse；rawbody Unicode／空白、錯secret／signature／body變更、UTF8／duplicate／NaN／overflow／surrogate、wrong bot、262144bytes／100events、opaque／int64／bool、私訊／群組缺actor、ignore／OR去重／5類衝突與frozen／repr遮蔽均通過。錯誤不回rawbody／secret／signature。

獨立代理只讀復核未發現確定缺陷，另做156組型別／欄位變體均為tuple或固定LineWebhookError，無其他例外。非完整EGM五階段。只用本機合成資料和官方公開dummy，沒有真實LINE或外部發送。

本輪未改HTTP路徑／middleware，無新增CSRF例外或migration；沿用015已通過HTTP基線，不重跑無關整套HTTP。瀏覽器控制停用，未稱視覺／手機驗收。跨request去重、私有intent／身份比對／確認、封鎖或離群生命周期、真正webhook部署與投遞仍待完成。
