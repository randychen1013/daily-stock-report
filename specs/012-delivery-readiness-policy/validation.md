# 012驗證

2026-11-12，632 Python＋9前端全數通過，Django check零問題、migration零變更、sdist／wheel完成。50個新政策案例先缺模組RED再實作；回歸含報表來源修正後的89項通知／HTTP子集合。

資料政策：明確雙市場不同預期日、舊／超前as_of、未來cutoff、未就緒、unresolved、正式demo／research／價格未核實阻擋，非法／naive時間拒絕。共用來源一致性驗證，不能把頂層is_demo改false掩蓋內層demo。

retry政策：accepted只限有效receipt，不稱送達；Gmail／Notion unknown／2xx缺receipt／5xx需verify；LINE缺key／24h邊界／409缺accepted receipt需verify。429／Notion529遵守秒數或HTTP-date Retry-After及bounded backoff；blocked429、5次與7天（含界線）停止。未送出與不確定分開，沒有真實HTTP傳輸。

獨立代理唯讀審查重現4項拒絕／界線缺口並復核修正，也以純記憶體確認63／126／189 partial RS、空RS匹配及unavailable不被誤拒絕。未稱完整EGM五階段審查；代理未改檔或讀憑證。

修正後重啟本機8765及全新隔離8766 HTTP完整smoke均通過，保留登入／設定／更新／圖表／三報表與成員權限。8766自動停止；8765 session95939持續運行。瀏覽器控制停用，無視覺驗收。純政策尚未接worker／queue／授權日曆，不代表通知上線。
