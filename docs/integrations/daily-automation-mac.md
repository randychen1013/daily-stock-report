# 本機 Mac 每日自動化執行指引（`launchd` 與 5 分鐘限制說明）

## 1. 為什麼不受 Antigravity 5 分鐘限制影響？

在對話視窗執行命令時，代理工具本身設有指令等待／背景執行逾時機制；但當您直接在 Mac 終端機或透過 macOS **`launchd`**（系統排程）呼叫本專案原生 Python 入口 [`verification_runner.py`](../../src/daily_stock_report/verification_runner.py) 時，程序直接在本機 Mac 運行，**完全沒有任何 5 分鐘上限**，也不依賴 Antigravity 視窗保持開啟。

---

## 2. 上線前必跑的單指令檢查與寄信

先完成 [Gmail API OAuth 2.0 設定指南](gmail-oauth-setup.md) 產生 `0600` 的 `data/local/gmail-credentials.json`，再執行前置檢查（不抓網、不寄信）：

```sh
sh scripts/run_daily_verification.sh --preflight
```

回傳 `"status": "ready"` 且 `"auth_mode": "gmail_api_oauth2"` 後，執行一次完整產出與寄信：

```sh
sh scripts/run_daily_verification.sh
```

若只要離線重算報告與 `.xlsx`、不寄信：

```sh
sh scripts/run_daily_verification.sh --no-send
```

---

## 3. macOS `launchd` 定時排程範本

確認上面手動執行與收信成功後，若希望每日定時執行，可自行將下列範本存為 `~/Library/LaunchAgents/local.daily-stock-report.plist`（將 `/Users/randychen/randy_project/daily_stock_report` 核對為實際路徑，日誌路徑放在受保護之本機忽略目錄）：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>local.daily-stock-report</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/sh</string>
    <string>/Users/randychen/randy_project/daily_stock_report/scripts/run_daily_verification.sh</string>
  </array>
  <key>WorkingDirectory</key>
  <string>/Users/randychen/randy_project/daily_stock_report</string>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Hour</key>
    <integer>8</integer>
    <key>Minute</key>
    <integer>30</integer>
  </dict>
  <key>StandardOutPath</key>
  <string>/Users/randychen/randy_project/daily_stock_report/data/local/outputs/launchd.out.log</string>
  <key>StandardErrorPath</key>
  <string>/Users/randychen/randy_project/daily_stock_report/data/local/outputs/launchd.err.log</string>
</dict>
</plist>
```

啟用與停止：

```sh
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.daily-stock-report.plist
# 需要停用時
launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/local.daily-stock-report.plist
```

> [!NOTE]
> **目前自動化邊界說明**
> 1. Mac 若在排程時間處於休眠狀態，作業會延後至喚醒且連網時觸發；長期定時執行需確保插電與網路可用（或設定電源喚醒時段）。
> 2. `run_daily_verification.sh` 負責讀取本機既有驗證快取、計算雙 RS／前 5 強族群、匯出 `.xlsx` 並透過 OAuth 2.0 寄信。針對 **2026-11-13（台股）／2026-11-12（美股）之後每個新交易日的「增量抓價（Delta Sync）」**（例如美股 Massive Daily Market Summary 每日 1 次請求、台股當日全市場收盤抓取），目前尚未實作為獨立每日增量下載器，後續可另行加上，即可在不重抓 314 日歷史的情況下每日更新最新收盤價。
