# 025準備單位驗證

2026-11-13：tests/test_verification.py先missingmodule RED，後60個synthetic案例通過。完整scripts/check.sh 1623 Python＋9前端通過，Django check零問題、migration無漂移、sdist／wheel成功。

涵蓋exact MA獨立窗口／tie／缺價／sub-float差異、251/252/313/314/315日期邊界、63-anchor首尾、today非高但先前高、已知positive搭未知／無positive未知、benchmark與上市／觀測起點、100+列保留／IPO／REIT與ADR／ETF index排除、PR與舊score/rank一致／ties／stock gap阻擋全池／市場獨立／舊RSonly缺價不影響PR、frozen／不修改snapshot、explicit JSON／exactweights／ISO／scope。既有協作代理只讀無高／中問題，另600組deterministic隨機案例與獨立brute-force252窗口oracle一致；600不算pytest案例。

既有FinMind研究7股另作本機整合煙霧：驗loader→新export，仍明示declared scope與unverified價格，沒有新全市場下載／寄送。真實資料來源及口徑對帳T006、真實XLSX與GmailT007未完成，不將純計算或研究列稱實際交付。

本單位無HTTP／DB／UI變更，沿用024 HTTP基線，不重跑無關HTTP。XLSX呈現若接續完成，另記錄render／XML篩選結構證據；瀏覽器控制仍停用，沒有手機或圖表視覺驗收。

附件renderer準備：先missing model.mjs Node RED，後7個JS model tests GREEN（count／typed date／unknown非false／201列保留／formula literal／NaN與日期／exact旗標／demo與幣別）。使用bundled Node24.22.1及artifact-tool建立唯一合成測試XLSX，兩工作表均render並實際view_image檢視，字形／欄名／數值／未知與TWD/USD標示可讀，無clipping。輸出ZIP XML驗兩個table各18欄、ref及autoFilter A6:R10、pane xSplit2/ySplit6/C7，兩表各4股票完整；不是native Excel點擊驗收。合成檔保存在忽略的data/local，不作使用者交付。

新增renderer／model語法與7個model tests至check_frontend.sh；最後完整檢查1623 Python＋16 JavaScript／Django／migration／build通過。bundled artifact renderer不在CI自動跑，native filter結構與渲染為本機驗證；一般CI只跑無外部依賴的model tests。T006/T007真實全量資料／附件／寄送仍未完成。
