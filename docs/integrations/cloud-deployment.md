# 雲端部署指引（免依賴 Mac・24 小時手機看盤 ＋ CI/CD 自動部署 ＋ 每日極速更新）

本架構將「每日盤後極速抓取＋運算」與「24 小時 HTTPS 登入看盤網站」整合成一個不依賴個人 Mac 的雲端執行單元（`Dockerfile` + `Caddy` 反向代理 + `cloud_entrypoint.py` + `settings.private_cloud`）。

## 1. 資源實測基準與推薦平台

依本機實盤快取實測：
- 台股基底快取（`source`＋`prices`＋`supplement`＋`events`＋`extras`）：約 `137 MB`
- 美股原始快取（`US-<date>`＋`US-ETF`）：約 `519 MB`
- Web Bundle SQLite（`daily-web-bundle.sqlite3`）：約 `354–371 MB`（已啟用 `prune_old_run_bundles: true` 與 `prune_old_daily_sources: true`：建置前先清光舊 `runs/*/daily-web-bundle.sqlite3` 與殘留 `.tmp`、建置後即便 `held_*` 亦僅保留最新 1 份候選 SQLite，並於成功發布後保留最近 7 份 `runs/*/` `.xlsx` 目錄與每類最近 2 份 `daily-sources/` 目錄，保護現役來源、`metadata-source.json` 與種子目錄，讓 5 GB Volume 穩定控制在 ~2.8–3.1 GB 內）
- 整體基底資料＋系統空間：**約 1.0–1.1 GB**，建議配置 **2 GB RAM ＋ 5–10 GB 持久磁碟（Persistent Volume）**。

> [!WARNING]
> **Railway 方案門檻（Trial vs Hobby）**
> Railway 新帳號試用期（Trial）通常限制單容器記憶體（約 512 MB）與 Volume 上限（約 500 MB），而本專案台美股全市場 14,900+ 檔每日計算＋SQLite 約需 **1.1 GB 磁碟**與 **1.5–2 GB RAM**；正式常駐務必使用 **Railway Hobby（USD \$5/月起，支援 5 GB+ Volume 與 2 GB+ RAM）** 或同等規格亞洲 VPS。

兩種最推薦部署目標：
1. **Railway（最省事 PaaS・Hobby 約 USD \$5/月起 ＋ `/data` Volume ＋ GitHub CI/CD）**
   - 選擇 **Southeast Asia (Singapore)** 區域，掛載 `/data` Persistent Volume（建議 `5120 MB` / 5 GB），直接使用專案根目錄 [`Dockerfile`](../../Dockerfile) 部署，自動取得 `https://<app>.up.railway.app` 網址。
   - **CI/CD 串接**：GitHub Actions（[checks.yml](../../.github/workflows/checks.yml)）已配置每次 `push` 到 `main` 自動執行全套測試＋HTTP smoke；在 Railway 服務設定連接 `randychen1013/daily-stock-report`（`main` 分支）並開啟 **Wait for CI**，即可達成「本機改好 → `git push` → CI 全過 → 自動部署上線」零手動流程。
2. **亞洲雲端 VPS（東京／新加坡 Linode / DigitalOcean / Vultr，2 GB RAM 約 USD \$10–12/月）**
   - 若台灣證交所（`www.twse.com.tw`）／櫃買中心（`www.tpex.org.tw`）對雲端機房 IP 擋連線或限流，可改以具備固定亞洲 IP 的 VPS 安裝 Docker 跑同一份映像檔，並切換 `CLOUD_PUBLIC_DOMAIN` 使用 `Caddyfile.vps` 自動簽發 Let's Encrypt HTTPS 憑證。

> [!IMPORTANT]
> **授權邊界提醒（`settings.private_cloud` vs `settings.production`）**
> 本專案免費行情來源（Fugle Basic／Massive Basic／FinMind 免費版）僅限**個人研究自用**。
> - `daily_stock_report.webapp.settings.production` 強制維持預設 `demo` 口徑，不對外公開未授權免費行情。
> - 雲端私人自用時使用 `daily_stock_report.webapp.settings.private_cloud`：所有頁面仍強制會員帳密登入（`LoginRequiredMiddleware` + 5 次失敗鎖定），且必須顯式設定 `STOCK_REPORT_PRIVATE_OWNER_USE=1`、`STOCK_REPORT_SOURCE=verification-daily`、`DJANGO_SECRET_KEY`（>= 50 字元）、明確 `DJANGO_ALLOWED_HOSTS` 與 `DJANGO_CSRF_TRUSTED_ORIGINS`。若未來要對不特定陌生公眾開放，必須先換成具備再散布權之商業行情授權。

## 2. 環境變數（Railway 會自動補齊大部分）

容器入口 [cloud_entrypoint.py](../../scripts/cloud_entrypoint.py) 已內建自動對應：
- 未手動指定 `DJANGO_SECRET_KEY` 時，自動於 `/data/local/web/django-secret` 永久生成並保留 64 字元以上隨機金鑰（`0600`）。
- 未手動指定 `APP_BUILD_REF` 時，自動採用 `RAILWAY_GIT_COMMIT_SHA`（或預設 `0000000`）。
- 自動將 `RAILWAY_PUBLIC_DOMAIN`（含對應 `https://` 至 CSRF origins）與 `healthcheck.railway.app`、`127.0.0.1`、`localhost` 納入允許網域。

服務層建議顯式設定的環境變數：

```sh
DJANGO_SETTINGS_MODULE=daily_stock_report.webapp.settings.private_cloud
DJANGO_ENVIRONMENT=production
DJANGO_BEHIND_TLS_PROXY=1
STOCK_REPORT_PRIVATE_OWNER_USE=1
STOCK_REPORT_SOURCE=verification-daily
CLOUD_DATA_DIR=/data
```

選用（**切勿長期存放或填入日常密碼！** 最推薦改由 Mac 執行 `railway ssh` 跑互動式 `python -m daily_stock_report.webapp.manage create_member <username>` 建帳號；若暫時使用下列兩項變數初始化，請只填**一次性隨機暫時密碼**，首次登入後立即至 `/password/change/` 改密並從 Railway Variables 刪除這兩個變數）：

```sh
CLOUD_BOOTSTRAP_USERNAME=randy
CLOUD_BOOTSTRAP_PASSWORD=<僅限一次性暫時強密碼；建好帳號改密後立即刪除>
```

## 3. 上線資料搬移（只需一次，免重抓歷史基底）

因 `data/local/`（約 1.0 GB 原始快取＋私密 API `keys.json`）不進入 Git，首次建好 `/data` Volume 後，透過 Railway CLI SSH／Volume 工具一次複製本機資料進 `/data/local/`（不含過期佔空間的 `outputs/runs/*` 歷史快照即可，可大幅縮小傳輸量至 ~1.0 GB）：
- `tw-verification-source-20261113-v1/`
- `tw-prices-20261113-v1/`
- `tw-history-supplement-20261113-v1/`
- `tw-official-events-20261114/`
- `tw-extras-20261113-v1/`
- `us-etf-metadata/`
- `daily-sources/`（含最新 `US-<date>`、`US-ETF-<date>`、`TW-EXTRAS-<date>` 與 `TW-<date>-fast/`，不需要重複搬動體積較大的 `TW-<date>` 全量資料夾）
- `market-data-credentials/keys.json`（權限 `0600`）
- `outputs/daily-web-bundle.sqlite3`

容器啟動時會自動清理或重對齊來自本機的跨路徑設定，並於 `Asia/Taipei` 每日 `09:30`、`15:30`、`17:30` 自動以 `delivery_mode: "web_only"`（`prune_old_run_bundles: true`、`prune_old_daily_sources: true`）增量抓價並原子切換新版 SQLite（`09:30` 全年涵蓋美股冬／夏令 `20:15 America/New_York` EOD 門檻；來源未變時自動回傳 `unchanged_retained` 跳過無謂重建），同時提供免登入健康檢查 `/healthz/`（只回傳 `{"status": "ok"}`）、`Caddy` `encode zstd gzip` ＋ `/static/*` `no-cache` 驗證與 `SIGTERM`/`SIGINT` 優雅停機。

### 搬移與日常營運注意事項

1. **檔案權限與 ownership**：解壓搬移至 `/data/local/` 時須使用容器執行身分（如 `tar --no-same-owner`）並維持目錄 `0700`、檔案 `0600`、禁止 symlink；切勿遞迴改動 `/data/local/web/` 會員資料庫。開機與排程前會自動在 `.daily.lock` 下執行 `--prepare-cloud-inputs` 與只讀 `--preflight`。
2. **US 歷史明細與跨日按需刷新**：美股每日增量更新以 `metadata-source.json` 沿用基準日 `details-*.json` 並搭配 `us-etf-metadata`，同時針對跨日發生交易所／CIK／FIGI 異動或新上市缺明細之個股自動單獨刷新 `/v3/reference/tickers/{symbol}?date={as_of}` 寫入 `US-<as_of>/metadata-overrides.json`（不削弱同日身分衝突防護）；搬移時須完整帶入既有目錄，切勿刪除原始快取。
3. **日誌查詢、回退摘要與拆股重抓**：Railway 日誌以 **`@schema:cloud-scheduler-v1`** 篩選排程結果（若觸發 `held_history_regression` 會一併記錄安全 `regression_summary`；非基準同代碼法人改制重掛牌在已驗證 `new_listed_on > old_listed_on`、每市場 `<= 5` 檔且新掛牌日後無缺棒時自動放行），詳細執行狀態存於 `/data/local/outputs/daily-update-status.json`。美股若遇新增拆併股事件會重抓 314 日還原價（受 Massive 免費 12.5 秒節流影響可能超過 1 小時），更新完成前會保留既有已發布網站。
4. **本機 Mac 與 Railway 每日同步**：Railway 為唯一排程抓取外部免費 API 的節點，本機 Mac 透過 [daily-automation-mac.md](daily-automation-mac.md) 中的 `railway_sync`＋`launchd` 排程（`10:00`／`16:00`／`18:00`／`20:30` 台北時間）增量同步原始快取並離線重建相同 `snapshot_id` 之 SQLite 與 `.xlsx`，避免雙邊共搶免費 API 速率且維持資料完全一致。
