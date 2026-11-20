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

## 3. 本機 Mac 與 Railway 每日同步（推薦・避免共搶免費 API 限速）

當 Railway 雲端已啟用每日 `09:30`、`15:30`、`17:30` 排程時，**切勿在 Mac 同時啟用直接抓外部 API 的排程**（會與 Railway 共搶 Fugle／Massive 免費速率並造成雙邊 `snapshot_id` 漂移）。改用內建 [`railway_sync.py`](../../src/daily_stock_report/railway_sync.py) 從 Railway 增量同步原始來源並在 Mac 離線重建相同 `snapshot_id` 之 SQLite 與 `.xlsx`（使用一次性短效 SSH 金鑰且於 `finally` 自動撤銷，絕不觸動會員 DB 與憑證）：

```sh
# 手動執行一次 Railway → Mac 同步
.venv/bin/python -m daily_stock_report.railway_sync --project-id <project-id> --service-id <service-id> --environment-id <env-id>

# 產生並啟用 Mac 每日同步排程（台北時間 10:00、16:00、18:00、20:30）
.venv/bin/python -m daily_stock_report.daily_schedule \
  --kind sync \
  --project-id <project-id> \
  --service-id <service-id> \
  --environment-id <env-id> \
  --output ~/Library/LaunchAgents/local.daily-stock-report.sync.plist \
  --project-dir <repo-path>
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.daily-stock-report.sync.plist
```

---

## 4. macOS `launchd` 獨立抓價／本機 Web 排程（僅在未啟用雲端排程時使用獨立抓價）

可使用內建排程產生器 [`daily_schedule.py`](../../src/daily_stock_report/daily_schedule.py) 產生 `0600` 權限之 LaunchAgent 設定檔（預設於 `Asia/Taipei` 時區每日 `09:30`、`15:30`、`17:30` 觸發，全年涵蓋美股冬／夏令收盤後與台股收盤後更新，且 `RunAtLoad=False`）：

```sh
.venv/bin/python -m daily_stock_report.daily_schedule \
  --output ~/Library/LaunchAgents/local.daily-stock-report.plist \
  --project-dir <repo-path>
```

確認 `--preflight` 回傳 `ready` 且手動執行成功後，即可載入排程：

```sh
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.daily-stock-report.plist
# 需要停用時
launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/local.daily-stock-report.plist
```

若同時希望看盤網站維持背景常駐，也可產生本機 loopback Web 服務排程檔：

```sh
.venv/bin/python -m daily_stock_report.daily_schedule \
  --kind web \
  --port 8000 \
  --output ~/Library/LaunchAgents/local.daily-stock-report.web.plist \
  --project-dir <repo-path>
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.daily-stock-report.web.plist
```

> [!NOTE]
> 1. Mac 若在排程時間處於休眠狀態，作業會延後至喚醒且連網時觸發。
> 2. 每次執行會原子切換 `data/local/outputs/daily-web-bundle.sqlite3`，並將總狀態寫入 `data/local/outputs/daily-update-status.json`、各通道去重回執寫入 `data/local/daily-update-state/<channel>-<sha256>.json`（通道狀態依實作包含 `provider_accepted` / `already_accepted` / `not_configured` / `disabled` / `missing_credentials` / `invalid_credentials` / `invalid_credentials_or_receipt` / `delivery_unknown`）。
