# LINE管理網頁操作

登入後從導覽列「LINE 連結」進入`/connections/line/`。未配置時會顯示尚未設定，不建立假連結；你仍能查看及撤銷已有連結。

由網站管理者依[設定指南](../../docs/integrations/line-setup.md)準備測試LINE官方帳號／Messaging API。server私有環境設定STOCK_REPORT_LINE_CHANNEL_SECRET及STOCK_REPORT_LINE_BOT_USER_ID，勿將實值放在命令列、聊天、Git或一般選股設定。公開HTTPS部署完成後，callback路徑為`/integrations/line/webhook/`；現在只有本機端點，沒有可直接填進LINE Console的真實外部網址。

1. 取得個人LINE綁定指令，完整一行只在該回應顯示。傳給網站測試官方帳號，勿轉傳其他人。
2. 進狀態頁重新整理，收到回傳後核對為自己的操作，再輸入目前網站登入密碼確認。
3. 個人連結完成後可取得群組指令，由同一個LINE身份傳到已加入官方帳號的群組；回網站確認。
4. 更換連結先撤銷。個人撤銷會連帶相關群組；群組撤銷保留個人。錯密碼五次共用15分鐘鎖定。

目前連結管理可操作，但沒有真正通知投遞、LINE生命周期／reachability核對、全市場正式行情或公開部署。active指app已確認，不是LINE已接受／已收到訊息。

```sh
uv run --locked pytest tests/test_line_web.py
sh scripts/check.sh
smoke_state=$(mktemp -d)
STOCK_REPORT_STATE_DIR="$smoke_state" STOCK_REPORT_SMOKE_PORT=8766 sh scripts/check_web_http.sh
```

HTTPsmoke強制未配置LINE，防止繼承runtime密鑰；用新空示範目錄，8766完成會清理，不影響8765。合成signed DM→group完整流程另由隔離Django test client驗證，不用真實帳號／LINE發送。瀏覽器控制停用，不宣稱手機或視覺驗收。
