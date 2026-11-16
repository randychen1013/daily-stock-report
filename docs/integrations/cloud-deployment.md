# 雲端部署指引（免依賴 Mac・24 小時手機看盤 ＋ 每日極速更新）

本架構將「每日盤後極速抓取＋運算」與「24 小時 HTTPS 登入看盤網站」整合成一個不依賴個人 Mac 的雲端執行單元（`Dockerfile` + `Caddy` 反向代理 + `cloud_entrypoint.py` + `settings.private_cloud`）。

## 1. 資源實測基準與推薦平台

依本機實盤快取實測：
- 台股基底快取（`source`＋`prices`＋`supplement`＋`events`＋`extras`）：約 `137 MB`
- 美股原始快取（`US-<date>`＋`US-ETF`）：約 `519 MB`
- Web Bundle SQLite（`daily-web-bundle.sqlite3`）：約 `341 MB`
- 整體資料＋歷史日批＋系統空間：**約 1 GB**，建議配置 **2 GB RAM ＋ 5–10 GB 持久磁碟（Persistent Volume）**。

兩種最推薦部署目標：
1. **Railway（最省事 PaaS・Hobby 約 USD \$5/月起 ＋ Volume）**
   - 選擇 **Southeast Asia (Singapore)** 區域，掛載 `/data` Persistent Volume（建議 5 GB），直接使用專案根目錄 [`Dockerfile`](../../Dockerfile) 部署，自動取得 HTTPS 網址與零停機重啟，手機 Safari／Chrome 直接打開即用。
2. **亞洲雲端 VPS（東京／新加坡 Linode / DigitalOcean / Vultr，2 GB RAM 約 USD \$10–12/月）**
   - 若考量台灣證交所／櫃買中心端點對亞洲住宅或機房 IP 的連線穩定度，或希望擁有完全固定 IP 與自有網域，可在 Ubuntu 主機安裝 Docker 跑同一份映像檔，並以 Caddy 自動簽發免費 Let's Encrypt HTTPS 憑證。

> [!IMPORTANT]
> **授權邊界提醒（`settings.private_cloud` vs `settings.production`）**
> 本專案免費行情來源（Fugle Basic／Massive Basic／FinMind 免費版）僅限**個人研究自用**。
> - `daily_stock_report.webapp.settings.production` 強制維持預設 `demo` 口徑，不對外公開未授權免費行情。
> - 雲端私人自用時使用 `daily_stock_report.webapp.settings.private_cloud`：所有頁面仍強制會員帳密登入（`LoginRequiredMiddleware` + 5 次失敗鎖定），且必須顯式設定 `STOCK_REPORT_PRIVATE_OWNER_USE=1`、`STOCK_REPORT_SOURCE=verification-daily`、`DJANGO_SECRET_KEY`（>= 50 字元）、明確 `DJANGO_ALLOWED_HOSTS` 與 `DJANGO_CSRF_TRUSTED_ORIGINS`。若未來要對不特定陌生公眾開放，必須先換成具備再散布權之商業行情授權。

## 2. 必填環境變數

```sh
DJANGO_SETTINGS_MODULE=daily_stock_report.webapp.settings.private_cloud
DJANGO_ENVIRONMENT=production
DJANGO_BEHIND_TLS_PROXY=1
DJANGO_ALLOWED_HOSTS=your-app.up.railway.app
DJANGO_CSRF_TRUSTED_ORIGINS=https://your-app.up.railway.app
DJANGO_SECRET_KEY=<請產生 64 字元以上隨機高熵金鑰>
APP_BUILD_REF=<7到40碼git_commit_sha>
STOCK_REPORT_PRIVATE_OWNER_USE=1
STOCK_REPORT_SOURCE=verification-daily
CLOUD_DATA_DIR=/data
```

選用（若需容器啟動時自動補建第一位管理帳號，建完後即忽略）：

```sh
CLOUD_BOOTSTRAP_USERNAME=randy
CLOUD_BOOTSTRAP_PASSWORD=<至少12字元強密碼>
```

## 3. 上線資料搬移（只需一次，免重抓歷史基底）

將本機已驗證完成的 `data/local/` 基底複製進雲端 `/data/local/`，雲端啟動後即立刻擁有全歷史＋當日資料，不必重花數小時回補：
- `tw-verification-source-20261113-v1/`
- `tw-prices-20261113-v1/`
- `tw-history-supplement-20261113-v1/`
- `tw-official-events-20261114/`
- `tw-extras-20261113-v1/`
- `us-etf-metadata/`
- `daily-sources/`（含最新 `US-<date>` 與若有之 `TW-<date>/daily`）
- `market-data-credentials/keys.json`（權限 `0600`）
- `outputs/daily-web-bundle.sqlite3`

容器內建排程於 `Asia/Taipei` 每日 `08:30`、`15:30`、`17:30` 自動以 `delivery_mode: "web_only"`（免外部通知）增量抓價並原子切換新版 SQLite，同時提供免登入健康檢查 `/healthz/`（只回傳 `{"status": "ok"}`）。
