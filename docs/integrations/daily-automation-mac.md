# 本機 Mac 每日自動化執行指引（`launchd`、增量收盤同步與多管道寄送）

## 1. 為什麼不受 Antigravity 5 分鐘限制影響？

在對話視窗執行命令時，代理工具本身設有指令等待／背景執行逾時機制；但當您直接在 Mac 終端機或透過 macOS **`launchd`**（系統排程）呼叫本專案原生指令 [`scripts/run_daily_verification.sh`](../../scripts/run_daily_verification.sh)（底層入口為 [`daily_update.py`](../../src/daily_stock_report/daily_update.py)）時，程序直接在本機 Mac 運行，**完全沒有任何 5 分鐘上限**，也不依賴 Antigravity 視窗保持開啟。

---

## 2. 上線前必跑的單指令檢查與更新

先依需求設定**至少一個最方便的通知通道**（未啟用且未填寫路徑的其餘通道將保持 `not_configured`，不會阻斷已選通道或網站更新）：
- **Telegram Bot（最推薦・約 1 分鐘設定、免費無則數限制，含文字摘要＋`.xlsx` 附件）**：依 [Telegram Bot 設定指南](telegram-setup.md) 執行一鍵設定產生 `0600` 的 `data/local/telegram-delivery-credentials.json`
- **Gmail 每日報告（支援文字摘要與 `.xlsx` 附件）**：依 [Gmail App Password 設定](gmail-smtp-setup.md) 或 [Gmail API OAuth 2.0 設定指南](gmail-oauth-setup.md) 產生 `0600` 的 `data/local/gmail-credentials.json`
- **LINE Messaging API（選用）**：於 `data/local/line-delivery-credentials.json` 提供 `channel_access_token` 與 `targets`
- **Notion 每日頁面（選用）**：於 `data/local/notion-delivery-credentials.json` 提供 `integration_token` 與 `parent_page_id`

執行前置檢查（不抓網、不寄信）：

```sh
sh scripts/run_daily_verification.sh --preflight
```

執行一次完整增量收盤同步、原子網站發佈（更新 `data/local/outputs/daily-web-bundle.sqlite3`）與已設定通道投遞：

```sh
sh scripts/run_daily_verification.sh
```

若只要增量抓價並更新本機網站與 `.xlsx`、不發送任何外部通知：

```sh
sh scripts/run_daily_verification.sh --no-send
```

若已在當日完成抓價，只想離線重算指標、階層族群與網站快照（不抓網、不寄信）：

```sh
sh scripts/run_daily_verification.sh --no-refresh --no-send
```

---

## 3. macOS `launchd` 定時排程產生與啟用

可使用內建排程產生器 [`daily_schedule.py`](../../src/daily_stock_report/daily_schedule.py) 產生 `0600` 權限之 LaunchAgent 設定檔（預設於 `Asia/Taipei` 時區每日 `08:30`、`15:30`、`17:30` 觸發，涵蓋美股收盤後與台股收盤後更新，且 `RunAtLoad=False`）：

```sh
.venv/bin/python -m daily_stock_report.daily_schedule \
  --output ~/Library/LaunchAgents/local.daily-stock-report.plist \
  --project-dir /Users/randychen/randy_project/daily_stock_report
```

確認任一通知通道（推薦 `data/local/telegram-delivery-credentials.json` 或 `data/local/gmail-credentials.json`）已設定且 `--preflight` 回傳 `ready`、手動執行成功後，即可載入排程：

```sh
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.daily-stock-report.plist
# 需要停用時
launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/local.daily-stock-report.plist
```

若同時希望看盤網站維持背景常駐（每次排程更新完 `daily-web-bundle.sqlite3` 後免重啟即自動讀取新版資料），也可產生本機 loopback Web 服務排程檔：

```sh
.venv/bin/python -m daily_stock_report.daily_schedule \
  --kind web \
  --port 8000 \
  --output ~/Library/LaunchAgents/local.daily-stock-report.web.plist \
  --project-dir /Users/randychen/randy_project/daily_stock_report
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.daily-stock-report.web.plist
```

> [!NOTE]
> **自動化與增量更新機制說明**
> 1. Mac 若在排程時間處於休眠狀態，作業會延後至喚醒且連網時觸發；長期定時執行需確保插電與網路可用（或設定電源喚醒時段）。
> 2. [`daily_sync.py`](../../src/daily_stock_report/market_data/daily_sync.py) 具備台股（Fugle 不可變歷史基底＋證交所／櫃買／興櫃三張官方盤後總表 `tw_daily_dir` 疊加與選擇性 Fugle 補漏，並保留除權息全區間還原調整）與美股（Massive Grouped Daily + Splits＋同日 `us_etf_dir` 快取重用）**極速增量收盤同步（Delta Sync）**：日常僅以數個 HTTP 請求補齊最新完成交易日，若偵測到尚未快取的除權息／拆併股或跨日停機補洞，則僅對受影響區間重算還原價；若設定或同層存在 `tw_extras_dir` / `us_etf_dir`，亦會一併同步台股 ETF／興櫃（如 `7924`）／加權指數量價（`IX0001`）與美股 ETF 中繼資料。
> 3. [`daily_update.py`](../../src/daily_stock_report/daily_update.py) 採用原子發佈：先於新快照目錄驗證完整 SQLite Web Bundle 與 `.xlsx`，再以 `os.replace` 原子切換 `data/local/outputs/daily-web-bundle.sqlite3`，並將每次執行與各通道投遞狀態（`sent` / `already_sent` / `skipped_unconfigured` / `failed`）寫入 `data/local/daily-update-state/state.json`。
