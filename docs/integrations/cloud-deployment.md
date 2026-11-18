# 雲端部署指引（免依賴 Mac・24 小時手機看盤 ＋ CI/CD 自動部署 ＋ 每日極速更新）

本架構將「每日盤後極速抓取＋運算」與「24 小時 HTTPS 登入看盤網站」整合成一個不依賴個人 Mac 的雲端執行單元（`Dockerfile` + `Caddy` 反向代理 + `cloud_entrypoint.py` + `settings.private_cloud`）。

## 1. 資源實測基準與推薦平台

依本機實盤快取實測：
- 台股基底快取（`source`＋`prices`＋`supplement`＋`events`＋`extras`）：約 `137 MB`
- 美股原始快取（`US-<date>`＋`US-ETF`）：約 `519 MB`
- Web Bundle SQLite（`daily-web-bundle.sqlite3`）：約 `354 MB`（已啟用 `prune_old_run_bundles: true`，每日僅保留最新 1 份歷史 `runs/*/daily-web-bundle.sqlite3` 與所有 `.xlsx`／JSON，不再讓磁碟線性膨脹）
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

選用（**切勿長期存放或填入日常密碼！** 最推薦改由 Mac 執行 `railway ssh` 跑互動式 `python -m daily_stock_report.webapp.manage createsuperuser` 建帳號；若暫時使用下列兩項變數初始化，請只填**一次性隨機暫時密碼**，首次登入後立即至 `/password/change/` 改密並從 Railway Variables 刪除這兩個變數）：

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

容器啟動時會自動清理或重對齊來自本機的跨路徑設定，並於 `Asia/Taipei` 每日 `08:30`、`15:30`、`17:30` 自動以 `delivery_mode: "web_only"`（`prune_old_run_bundles: true`）增量抓價並原子切換新版 SQLite，同時提供免登入健康檢查 `/healthz/`（只回傳 `{"status": "ok"}`）。

### 搬移後必須驗證的 ownership 與來源依賴

`load_private()` 同時要求 regular file、無 symlink、私人權限及 **檔案 UID 等於實際執行 UID**。`0600` 本身不足以證明可讀；例如 Mac UID 501 的檔案原封搬到 UID 0 的容器，會立即遭拒。首次解壓應在容器執行身分下進行、不保留原機 owner（GNU tar 可用 `--no-same-owner`），保留目錄 `0700`／檔案 `0600`。既有磁碟修復須先排除執行中的 downloader、持有 daily lock、驗證精準路徑範圍及拒絕 symlink/hardlink，再只對專案匯入的憑證／來源樹對齊 runtime UID/GID；不可為了通過檢查而放寬 private loader，也不要遞迴修改包含會員 DB／Django secret 的整個 `/data/local/web`。

US `metadata-source.json` 的 `directory` 必須指向雲端已存在、`as_of` 相符的原始公司 metadata 來源。準備階段只會在雲端同名來源的 schema／日期相符時重定位 Mac 指標；缺少證據會以 `metadata_source_missing` 阻擋。若雲端缺原目錄，可從本機既有證據補上 `details-*.json`／absence、`tickers-*.json`、`identity.json`、`metadata-identity.json`、`metadata-manifest.json`、`ticker-types.json`，保留原始 bytes／日期／hash；程式不會自行重建缺失證據或重抓整批歷史行情。

修復範圍也須納入程式會隱式搜尋的 companion 目錄。`resolve_us_etf_metadata_dirs()` 會同時返回 explicit 目錄及 US 來源上一層／上兩層的 `us-etf-metadata`，不能只驗 config 列出的 `us_etf_dir`；建置會逐一讀它們的 ticker 清單。應核對 config 和 `current-sources.json` 兩組有效來源的全部 resolver 結果，以及 `metadata-source.json` 指標目標。

程式現在會在開機與每次排程前，先執行持 daily lock 的 `--prepare-cloud-inputs`，再執行只讀 `--preflight`；正式 updater 也會在下載前持鎖檢查。自動修復必須有與 state/sync/output 相符的 `cloud_import_root`，只涵蓋已知來源／憑證／實際 resolver companions；先完整驗證範圍，再以 no-follow fd 對齊 owner 與600/700。連結、特殊檔案、廣泛父根、會員資料或越界路徑一律拒絕；缺少權限回 `owner_repair_denied`，不放寬安全檢查。`--preflight` 本身不修檔、不下載，回固定 `issue_codes` 和資料角色；離線模式不驗 provider key，valid欄位為null。一般本機官方事件JSON/HTML維持既有公開regular-file讀取規則，cloud import才整樹收緊。

先前手動匯入修復額外核對 `_tw_base_prices_complete(...)` 的歷史基底完整性，與一般 preflight 的檔案／JSON／identity／locator檢查分開，後者不是完整原始行情 checksum 認證。更新成功仍須看到 `complete/finished/published_local` 與正確市場日期。若 acquisition 已成功而後續建置失敗，保留 current-sources 與新快取，用 `--no-refresh` 只重建／發布。已有工作持鎖時回 `skipped/already_running`、不覆寫該工作的status，也不另開下載。

Railway 日誌用 **`@schema:cloud-scheduler-v1`** 篩選：`waiting` 帶台北時間 `next_run`，`preparing/ready` 會記安全修復數量，`blocked/preflight_failed` 帶固定問題code／role（含 `tw_history_incomplete`），`starting/finished/skipped` 表示每次排程結果（含安全 `reason_code` 如 `provider_unavailable`、`provider_rejected`、`provider_invalid_payload` 與網站狀態 `held_history_regression`）。單輪同步設定、子程序或preflight失敗後會繼續等待下一時點；開機準備失敗不關掉舊網站。子程序stdout限256KiB、stderr不轉印；準備／preflight限90秒，真正行情更新沒有這個短timeout。一般執行詳細狀態仍存於 `outputs/daily-update-status.json`。

美股每日更新採 Massive Stocks Basic EOD 開放門檻（美東 `20:15 America/New_York` 之後才視為當日日K可抓，冬令時間 `08:30` 台北會先沿用已取得之前一交易日）；若目標日仍遭供應商拒絕或暫時不可用（含空白回應）且既有 `us_dir` 有效，會保留既有的部分不可變快取與原 `us_dir`／`us_etf_dir`、繼續執行台股更新並於下一排程重試，不再連帶阻擋台股。啟動與每次排程前的設定同步也會略過 `manifest.json` 標記為 `incomplete` 的 `US-*` 目錄，並將不完整的 `tw_extras_dir` 自動切換回通過 `tw_extras_history_complete` 檢查的既有完整歷史目錄；發布新 SQLite 前另執行歷史回退檢查（`held_history_regression`），防止漏載覆蓋既有 K 線歷史。

美股若發現新的拆併股事件，原更新器可能重新取得 314 日還原價，以維持歷史調整一致；免費 Massive client 的 12.5 秒節流使這種校對可超過一小時。這與沒有拆併股時的日常增量不同，不可為縮短執行時間跳過調整驗證。舊版原始證據與已發布網站在新結果完成前保留。
