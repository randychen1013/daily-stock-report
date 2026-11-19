# Antigravity 協作接續

此文件提供使用者分工時可採用的接續方式；實際任務及修改範圍仍以使用者指派為準。開工同步與接力規則一律依根目錄 [AGENTS.md](../AGENTS.md) 執行。
安裝、登入及遠端連線是不同步驟，不能以安裝完成宣稱另一個代理已開始工作。

## 同時修改程式

兩個代理同時寫程式時，使用不同 Git worktree 及短期分支，從明確提交開始。
不要在另一個代理使用中的工作目錄切換分支、合併或清除變更；完成後回報提交、
實際檢查結果及未完成事項，再由整合者檢查與合併。

`data/local/` 的資料及下載狀態不會自動跟隨 worktree。保留既有限速及鎖，
不要重複啟動共用行情下載，不將 API 金鑰、登入狀態或生成附件加入 Git。
本機分工不代表授權建立遠端、發布程式或分享私人資料。

## 手機登入及控制

桌面版及 CLI 均從 [Google 官方下載頁](https://antigravity.google/download) 取得。
無法操作桌面時，可由電腦端啟動官方終端登入：

```sh
~/.local/bin/agy acp --login
```

本人在手機開啟 CLI 產生的 Google 授權網址，完成登入及授權後，須由本人將顯示的
授權碼直接輸入正在等待的官方 CLI；不透過代理對話轉交。
授權碼及含授權碼的回呼網址屬敏感登入資料，不貼入聊天、不傳授權碼截圖，
也不將授權碼、登入網址或任何 token 寫入共享文件或 Git。
若只有手機，可在本人明示授權、且兩端共用既有 iCloud 雲碟時，將授權碼存成
雲碟最上層的 `agy_code.txt`，由暫時的本機程式直接經 stdin pipe 送入同一個
官方登入程序，再刪除該來源檔。不要將檔案內容讀回工具輸出或聊天，
不要操作其他雲碟檔案；來源檔刪除不代表 iCloud 的歷史或可復原副本立即永久消失。
沒有此同意或同步通道時，保留待登入狀態，不為一次性授權另外建立 VPN 或收碼網站。
詳見[官方終端整合說明](https://antigravity.google/docs/ide/extensions/acp)。

驗收須在隔離的暫時目錄，以登入後的帳號執行最小 `agy -p "Reply with exactly ok"`
請求並核對結果；不讀取專案內容、不以 API key 或 ADC 代替帳號驗證。
`agy --version` 只驗證工具版本，不能證明已登入；刪除聊天也不能代替撤銷帳號授權。

完成登入後，須另行啟用及實測 Remote Control，才能從手機的
[官方入口](https://antigravity.google.com) 操作該電腦上的 Antigravity 工作階段。須使用同一 Google 帳號，
並確認帳號支援、電腦連線及執行狀態；不得僅因功能文件存在就宣稱手機已連通。
設定與停止方式見[官方 Remote Control 文件](https://antigravity.google/docs/remote-control/)。

### 不經 Codex 的官方遠端入口

本人可明示授權後，由官方 CLI 建立登入期間的背景服務：

```sh
~/.local/bin/agy remote-control start --session --name daily-stock-report
~/.local/bin/agy remote-control status
# 不再需要時停止並解除背景服務
~/.local/bin/agy remote-control stop
```

在 iPhone Safari 開啟上述官方入口，登入同一 Google 帳號，在裝置切換器選擇
`daily-stock-report`，即可直接管理 Antigravity 工作階段；不用經 Codex 轉交指令。
這不是整台 Mac 的遠端桌面。Mac 須保持登入、清醒及連網；登出或睡眠可能中斷連線。
`status` 的 running／active 僅證明本機服務已啟動，仍須核對上游連線或本人手機操作。
本機註冊、帳號狀態、服務日誌與驗收結果放在忽略的本機紀錄，不加入 Git。
