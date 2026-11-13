# 本人授權的最小可用版（2026-11-14）

已於2026-11-14寄送本人：Gmail接受後，以full-message readback核對SENT／INBOX、實際XLSX附件名與822759 bytes，與本機交付檔一致。私有delivery-receipt.json保存message/thread ID、收件人、SHA256與時間；這不表示本人已閱讀。完整T007仍未完成，僅MVP-DELIVERY完成。首次上傳因attachment_files誤用JSON陣列字串在tool-upload層失敗、未送信；改為單一真實路徑後僅成功寄送一封。

使用者要求「立刻給我最小可用成果，判斷這個要求會不會造成問題再決定是否執行」。本次判斷可以交付明示範圍的部分成果；不將此授權解讀為原完整需求已完成。

美股仍保留全部5672候選，MA／獨立比較／RS線沿用既有經驗證算法；全市場PR保留未就緒，新增獨立「可計算樣本PR（非全市場）」欄，用精確ScoreResult.raw及rank_scores，不能從float重建或替換原PR。樣本4573檔，缺資料者只排除於這個具名樣本、不刪清單列；補齊後排名可能改變。美股行情截止2026-11-12，QQQ基準。

台股保留1986候選（上市／上櫃與創新板），只給2026-11-13當日實際正值原始收盤價，1961檔有值；沒有當日價不補舊價。股本調整待核對，均線／RS／PR全數停用，不能給誤導數值或旗標。台股與美股價格口徑在各表分開標示。

美股工作表優先，兩張原生Excel Table共19欄、header filter、freeze2cols/6rows；樣本PR在S欄，全市場PR在K欄保持未就緒。保留真實名稱／代碼與文字formula-injection防護。基礎報表與策略定義不變，最小版沒有修改舊完整性閘門。

範圍／資源：起始即時primary1%used、weekly16%used，足以完成既有資料離線轉接、必要TDD／完整檢查、XLSX驗收／Git與本人寄送；不開新長時間下載或擴充架構。新增3個Python案例先missingmodule RED後GREEN、5個JS樣本母體／拒絕誤植案例；既有Python全2193 passed、前端23 passed，Django／migration／sdist／wheel通過。獨立安全review接受此範圍，錯誤的台股未核對上市原因已改為正確的股本調整待核對說明。

實際XLSX兩表均render／視覺查看、XML table／autoFilter／freeze／列數／無formula檢查；正式ExcelApp點擊未驗，不宣稱手機或原生App操作通過。檔案與原始輸入／metadata／summary／寄送receipt留在ignored data/local/verification-mvp-20261114，不入Git。信箱與密鑰不寫此文件。

完整T006/T007仍未完成。本最小版寄送以本人先前Gmail授權與本次立即交付要求執行；只有取得實際provider receipt才記為已寄送，不能將草稿、匯出成功或寄送呼叫失敗說成已寄。

重建：
```sh
.venv/bin/python -m daily_stock_report.verification_mvp \
 --us-directory data/local/us-verification-20261112-v1 \
 --tw-plan data/local/tw-verification-source-20261113-v1/plan.json \
 --tw-price-directory data/local/tw-prices-20261113-v1 \
 --destination data/local/verification-mvp-20261114
```
使用bundled Node執行既有renderer並加第四參數`--mvp`；不要用普通renderer省略部分交付標示。重新取得資料後樣本數必須以當次輸出為準。
