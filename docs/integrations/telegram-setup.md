# Telegram Bot 每日通知設定指南（最快速免費方案）

本專案支援透過 **Telegram Bot** 於每日股票資料與網站更新完成後，直接推播每日摘要訊息並夾帶 `.xlsx` 檢核活頁簿到手機／電腦（無每月推播則數限制，也不需要 Google OAuth 審核或 LINE 官方帳號）。

## 1. 建立 Telegram Bot（約 1 分鐘）

1. 在 Telegram 搜尋官方帳號 **`@BotFather`**（注意有藍勾勾）。
2. 輸入 `/newbot`，依提示輸入 Bot 名稱與帳號（必須以 `bot` 結尾，例如 `my_stock_report_bot`）。
3. 取得 `@BotFather` 回傳的 **HTTP API Token**（格式類似 `123456789:AAH...`）。
4. **重要**：點開你剛建立的新 Bot 對話視窗並按 **`Start`**（或傳任意一句 `hi`），Bot 才能抓到你的 `chat_id` 並主動傳訊息給你。

## 2. 一鍵寫入受保護憑證（`0600`）並自動偵測 Chat ID

在專案根目錄執行（全程由 stdin 讀取 token，不把機密留在終端機歷史或檔案外；同時自動更新 `data/local/daily-update.json`）：

```sh
.venv/bin/python -m daily_stock_report.notifications.telegram_delivery --init --register-config data/local/daily-update.json
```

執行後依照提示貼上 `@BotFather` 的 token，程式會呼叫 Telegram `getUpdates` 自動列出最近對 Bot 發訊的 `chat_id` 並寫入 `data/local/telegram-delivery-credentials.json`（權限嚴格設為 `0600`）。

若你想手動寫入設定檔（同樣請務必 `chmod 600`）：

```sh
umask 077
cat <<'EOF' > data/local/telegram-delivery-credentials.json
{
  "bot_token": "123456789:YOUR_BOT_TOKEN",
  "chat_ids": ["123456789"]
}
EOF
chmod 600 data/local/telegram-delivery-credentials.json
```

並在 `data/local/daily-update.json` 設定 `"telegram_credentials": "data/local/telegram-delivery-credentials.json"`（未使用的其他通道設為 `null` 即可）。

## 3. 驗證與測試發送

```sh
# 檢查設定是否就緒（不抓網、不發送）
sh scripts/run_daily_verification.sh --preflight

# 離線驗證完整流程並實際發送既有最新一期通知到 Telegram
sh scripts/run_daily_verification.sh --no-refresh
```
