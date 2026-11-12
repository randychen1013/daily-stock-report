# 011驗證

2026-11-12：574 Python＋9前端測試通過，Django check零問題、migration零變更、sdist／wheel成功。31項新增（22純報表／格式＋9HTTP），先看到缺notifications模組及缺run-notifications route的RED，後實作。

驗證所有matched股票／RS／期間與原run一致；缺資料、未知個股及真零分開；MIME含中文Subject且純文body逐字還原，沒有From／To。LINE UTF16界線／5則分批與Notion2000units／100blocks／JSON bytes上限，長清單與emoji完整無截斷，payload修改不影響Report。Gmail即使原文字無尾端newline也保持精確內容。

HTTP本人及朋友可讀、匿名登入、POST405／未知404、private no-store、惡意HTML名稱轉義、舊版仍用原設定。修改結果、設定、status、source或digest與自洽但錯誤matches均409；無新run／設定，monkeypatch證明不重新評估或呼叫urllib。

本機8765與全新隔離8766的完整smoke均通過（報表三格式、成員讀、匿名拒絕及既有設定／清單／圖表流程），隔離server自動停止。Wheel內容核對包含新模組／view／templates；本輪未聲稱另做全新wheel安裝。

SpecKit模板與prerequisites通過，無extensions hooks。未執行EGM完整審查；既有代理額度限制由主代理完成。Work瀏覽器控制停用，未做視覺驗收。無實際Gmail／LINE／Notion請求、帳號連結、投遞、排程或雲端部署；第三方API接受與重試另驗。

後續整合修正：新增ensure_ascii=True大小案例先失敗，Notion分批改按escaped JSON保守計數，避免未來預設序列化超500KB。31項純報表／HTTP回歸通過，UTF8與escaped兩種都在上限內。

獨立代理只讀審查重現來源／RS fallback／日期拒絕缺口，新增7個RED案例後修正：必須有base_report與完整row集合、matched原始rs／periods不可缺，內外source／mode／cutoff／日期必須一致。缺RS本身仍允許真實null值，未有完整期間時不聲稱權重已歸一化。非完整EGM五階段流程。
