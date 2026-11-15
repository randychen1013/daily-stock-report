# Gmail SMTP Delivery Setup

> [!TIP]
> **建議優先採用 OAuth 2.0（`gmail.send` 最小權限）**：對主力個人 Google 帳號，建議改用 [Gmail API OAuth 2.0 設定指南](gmail-oauth-setup.md)，僅授權「代為寄信」而不開放整個信箱讀寫。本頁保留給使用「隔離發信小號」或傳統 SMTP App Password 的情境。

本專案的寄信模組（[`gmail_delivery.py`](../../src/daily_stock_report/notifications/gmail_delivery.py)）亦支援透過 Google **App Password（應用程式密碼）** 進行 TLS SMTP 寄送每日摘要信與 `.xlsx` 驗證活頁簿附件，不需要將秘密寫入 Git，也不用人工複製 `.xlsx`。

## 1. 建立 Gmail 應用程式密碼

1. 登入您的 Google 帳戶，開啟 **安全性（Security）** → 確認已啟用 **兩步驟驗證（2-Step Verification）**。
2. 前往 **應用程式密碼（App passwords）**（或搜尋 `App passwords`），輸入應用程式名稱（例如 `daily_stock_report`）後產生 16 碼密碼。

## 2. 建立受保護的私人設定檔（`0600`）

將以下 JSON 寫入 `data/local/gmail-credentials.json`（已被 `.gitignore` 排除，切勿提交到 Git），並設定僅擁有者可讀寫的權限：

```sh
umask 077
cat <<'EOF' > data/local/gmail-credentials.json
{
  "smtp_host": "smtp.gmail.com",
  "smtp_port": 465,
  "use_starttls": false,
  "sender_email": "your.account@gmail.com",
  "recipient_email": "your.account@gmail.com",
  "app_password": "xxxx xxxx xxxx xxxx"
}
EOF
chmod 600 data/local/gmail-credentials.json
```

> [!IMPORTANT]
> 程式會強制驗證設定檔為實體檔案、非 symlink 且權限不含 group/other 存取位元（`0600`）；權限過寬或包含換行／header 控制字元都會直接拒絕寄出。

## 3. 寄送每日驗證報告與稽核回執

```sh
.venv/bin/python -m daily_stock_report.notifications.gmail_delivery \
  --credentials-file data/local/gmail-credentials.json \
  --subject "每日台美股篩選驗證報告 2026-11-13" \
  --body-file data/local/daily-report-body.txt \
  --attachment data/local/daily-verification-20261113.xlsx \
  --receipt data/local/delivery-receipt.json
```

執行成功後會在 `data/local/delivery-receipt.json`（同樣 `0600` 權限）寫入附件 SHA-256 指紋、投遞時間與 `provider_accepted` 狀態；依據規格 FR-010，`provider_accepted` 代表 SMTP 伺服器已受理，不等同於收件匣已讀取。
