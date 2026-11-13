# 從 iPhone 交接行情金鑰

適用於 iPhone 與開發用 Mac 已使用同一 Apple 帳號、且兩邊開啟 iCloud Drive 的情況。不需要購買軟體，不把金鑰貼進聊天、截圖或 Git。目前專案沒有已部署的手機金鑰設定頁。

## 手機步驟

使用內建「捷徑」App 建立以下三個動作：

1. 點「＋」，加入「要求輸入」。類型選「文字」，開啟「允許多行」。提示可寫「輸入行情 API 設定」；提示與預設值都不要填真實金鑰。
2. 加入「設定名稱」。輸入接上一個動作的結果，名稱固定填 `stock-api-keys.txt`。這樣不會拿金鑰內容當檔名。
3. 加入「儲存檔案」。儲存上一個動作重新命名的結果，開啟「詢問儲存位置」。
4. 按執行鍵，在執行時的輸入框填入下列兩行，將範例文字換成各自真正的 key；不要把填好的內容回傳聊天。

```text
FUGLE_API_KEY=你的富果金鑰
MASSIVE_API_KEY=你的Massive金鑰
```

5. 儲存到自己未共享的 iCloud Drive 資料夾，確認檔名是 `stock-api-keys.txt`。不要選「我的 iPhone」或建立分享連結。
6. 回覆檔名與資料夾位置即可，例如「已存於 iCloud Drive 根目錄的 stock-api-keys.txt」。不附檔、不貼內容，也不傳有金鑰的畫面。

Apple 官方依據：[要求輸入與多行選項](https://support.apple.com/en-us/101583)、[設定輸出名稱](https://support.apple.com/en-ca/guide/shortcuts/apd4dcacc115/ios)、[儲存檔案動作](https://support.apple.com/guide/shortcuts/share-actions-apdaf74d75a5/ios)、[iCloud Drive 同步設定](https://support.apple.com/118443)。動作名稱與按鈕可能隨語言／版本略有差異；未實際在本人手機操作驗收。

## Mac 端接續

本人回報存好後，只讀取指定路徑，不搜尋其他 iCloud 文件。先核對同步／可讀狀態，再以不輸出值的方式讀入私有設定；不得把檔案內容、金鑰、請求認證標頭或帶 key 的 URL 印進工具結果。憑證保存在 Git 忽略的本機位置並限制權限，不以 shell `source` 執行傳入內容，也不自動覆蓋既有憑證。

這份檔案是暫存的明文憑證，不是保險庫，也沒有因使用 iCloud 就保證端對端加密。確認匯入成功後，請本人從 iCloud Drive 刪除暫存檔並清除「最近刪除」。只回報設定項目是否就緒；接通與行情口徑驗證完成前不宣稱已取得完整資料或寄出清單。

此流程只定義交接方式；目前尚未收到、讀取或驗證真實金鑰。若檔案不同步或本機權限拒絕，先回報實際狀態，不假稱手機存檔即已接通。
