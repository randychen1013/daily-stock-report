# Gmail API OAuth 2.0 設定指南（僅限 `gmail.send` 最小權限）

相較於傳統 SMTP 應用程式密碼（會開放整個信箱存取權限），本專案優先推薦使用 Google 官方新式 **OAuth 2.0** 驗證，並於程式層級強制鎖定最小權限範圍 `https://www.googleapis.com/auth/gmail.send`（僅能代為寄信，**無法讀取收件匣、刪除郵件或存取 Google Drive**）。

相關實作模組：
- [`gmail_oauth.py`](../../src/daily_stock_report/notifications/gmail_oauth.py)（PKCE + `state` 授權流程、token 更新、`gmail.send` 呼叫）
- [`gmail_delivery.py`](../../src/daily_stock_report/notifications/gmail_delivery.py)（自動辨識 OAuth 2.0 或 SMTP 憑證並產出稽核回執）

---

## 1. 在 Google Cloud Console 建立 OAuth 用戶端

1. 前往 [Google Cloud Console](https://console.cloud.google.com/) 建立或選取一個專案。
2. 啟用 API：搜尋並啟用 **Gmail API**。
3. 設定 **OAuth 同意畫面（OAuth consent screen / Google Auth Platform）**：
   - 使用者類型選 **外部（External）**。
   - **權限範圍（Scopes）**：僅加入 `https://www.googleapis.com/auth/gmail.send`。
   - **發布狀態（Publishing status）提醒**：
     - 若維持在 **測試中（Testing）**（需將自己的 Gmail 加入「測試使用者」），依 Google OAuth 政策，非基本身分 scope 的 `refresh_token` 會在 **7 天後自動過期**，需每週重新授權一次。
     - 若要長期每日無人值守自動寄信，可在自己專用專案將狀態點選 **發布應用程式（Publish App -> In Production）**（僅個人使用不需通過 Google 公開審查；初次登入瀏覽器可能會顯示「Google 尚未驗證這個應用程式」，點「進階 -> 前往...」核准自己的個人測試專案即可）。
4. 建立憑證：**憑證（Credentials）** → **建立憑證** → **OAuth 用戶端 ID** → 應用程式類型選擇 **桌面應用程式（Desktop app）**。
5. 下載產生的 `client_secret_....json`，放至本機 Mac 受保護目錄並鎖定為 `0600`（`data/local/` 已被 `.gitignore` 排除，切勿提交進 Git）：

```sh
mkdir -p data/local
chmod 700 data/local
mv ~/Downloads/client_secret_*.json data/local/gmail-oauth-client.json
chmod 600 data/local/gmail-oauth-client.json
```

---

## 2. 本機一次授權產生 `0600` 寄信憑證

在專案根目錄執行（全程採 PKCE + `state` 防偽，僅寫入本機 `data/local/gmail-credentials.json`）：

```sh
.venv/bin/python -m daily_stock_report.notifications.gmail_oauth \
  --client-secrets data/local/gmail-oauth-client.json \
  --credentials-out data/local/gmail-credentials.json \
  --sender-email your.account@gmail.com \
  --recipient-email your.account@gmail.com \
  --open-browser
```

- 程式會啟動一次性的本機 `127.0.0.1` loopback 回呼伺服器並開啟 Google 授權頁。
- 畫面請**再次核對**只出現「代表您寄送電子郵件（`gmail.send`）」單一權限後按允許；完成後瀏覽器可關閉，終端機會自動將 `refresh_token` 以 `0600` 寫入 `data/local/gmail-credentials.json`。
- 若處於純終端機／SSH 環境（無本機瀏覽器），可改加 `--mode manual`；授權完成後即使畫面顯示無法連線 `127.0.0.1`，複製網址列貼回終端機隱藏輸入框即可（請勿貼進聊天視窗）。

---

## 3. 驗證與每日執行入口

```sh
.venv/bin/python -m daily_stock_report.verification_runner \
  --tw-source-dir data/local/tw-verification-source-20261113-v1 \
  --tw-prices-dir data/local/tw-prices-20261113-v1 \
  --tw-supplement-dir data/local/tw-history-supplement-20261113-v1 \
  --tw-events-dir data/local/tw-official-events-20261114 \
  --us-dir data/local/us-verification-20261112-v1 \
  --output-dir data/local/outputs/20261114 \
  --gmail-credentials data/local/gmail-credentials.json \
  --send-gmail
```

也可單獨用 `gmail_delivery` 測試寄出已產出的報告：

```sh
.venv/bin/python -m daily_stock_report.notifications.gmail_delivery \
  --credentials-file data/local/gmail-credentials.json \
  --subject "台美股每日篩選驗證日報 (2026-11-13 / 2026-11-12) · 局部樣本驗證" \
  --body-file data/local/outputs/20261114/daily-report-body.txt \
  --attachment data/local/outputs/20261114/daily-screening-tw-2026-11-13-us-2026-11-12.xlsx \
  --receipt data/local/outputs/20261114/delivery-receipt.json
```

> [!IMPORTANT]
> 每次寄信都會驗證憑證權限為 `0600`（非 symlink）且 `scope` 嚴格等於 `gmail.send`；若授權範圍被擴大或檔權限過寬會直接拒絕執行。若將來想改回專用小號的 SMTP 應用程式密碼，請參考 [Gmail SMTP 設定指南](gmail-smtp-setup.md)。
