# Daily Screener & Chart Web App (本機快速看盤＋三層族群分類＋強勢族群統計)

本功能將每日驗證管線匯出的還原日K線、成交量與 20 日均量、`SMA 50 / 150 / 200`、技術指標（`RSI 14`、`MACD (12,26,9)`、`ATR 14`、量比、估計成交金額、市值、近 N 日漲幅與突破）、RS 線（與指數或自選基準比較）及三層族群結構（大類／中類／小類）打包成唯讀 SQLite 快照 (`daily-web-bundle.sqlite3`)，並透過本機 Web 介面 `/screener/` 與 `/sectors/` 提供電腦與手機響應式看盤。

## 1. 先產生每日快照與 Web Bundle

每日自動更新或手動執行管線時，會同步在最新快照目錄與 `data/local/outputs/daily-web-bundle.sqlite3` 原子發佈最新 Web Bundle：

```sh
# 增量同步最新交易日收盤並更新本機網站（不寄信）
sh scripts/run_daily_verification.sh --no-send

# 若當日已完成同步，僅離線重算並更新本機網站
sh scripts/run_daily_verification.sh --no-refresh --no-send
```

- 除上市、上櫃與創新板普通股外，管線亦會一併匯入台股上市櫃 ETF、全部現役台股興櫃標的（`tpex_esb_companies`，含重組後於 `2026-06-26` 上興櫃之 `7924 TLC-KY`，原已下櫃之 `4152` 台微體於 `2021-10-08` 終止上櫃），以及元大投資先生複委託可買之五大交易所美股標的（`CS`/`ADRC`/`OS`/`ETF`/`ETV`/`ETS`/`ETN`/`FUND`/`SP`/`PFD`，排除 `>2x` 正向與 `>1x` 反向槓桿商品），與 `IX0001` 加權指數之開高低收與成交量。所有納排標的（除 `IX0001` 基準外）均**混入該市場主 PR 排名分母與族群強勢分數**，並同步提供**純個股 PR（對照）**。

## 2. 啟動本機快速看盤網站

```sh
sh scripts/run_screener_web.sh
```

- 啟動後開啟瀏覽器進入：
  - 看盤篩選器：`http://127.0.0.1:8000/screener/`
  - 強勢族群統計：`http://127.0.0.1:8000/sectors/`
- 若是首次使用本機網站資料庫，腳本會自動建立一位本地成員帳號，並將隨機密碼寫入僅限本機讀取 (`0600`) 的：
  `data/local/web-development/local-login.txt`
- 如需手動建立其他帳號或修改密碼，可使用既有指令：
  `.venv/bin/stock-report-web create_member <username>`

## 3. 快速看盤與篩選操作說明

- **切換市場與標的類型**：右上角切換「台股 TW」與「美股 US」，清單上方可依實際納排商品類型篩選（普通股／ETF／基金與其他／興櫃等）。
- **三層族群結構（大類／中類／小類）與統計頁（`/sectors/`）**：支援大／中／小三級聯動篩選與強勢族群統計，點選任一族群可跳回 `/screener/` 套用篩選。
- **上下獨立對照圖與單圖模式**：支援雙視窗／單視窗、常態／對數刻度、`SMA 50/150/200`、成交量＋20MA 與 RS 線比較，並可鎖定下方基準與切換標籤密度。
- **進階篩選、儲存組合與自選清單**：篩選抽屜支援全部技術與趨勢模板條件（欄位清單以 [screener.mjs](../../src/daily_stock_report/webapp/static/webapp/screener.mjs) 為準）、兩日大盤相對 RS 比較（`/screener/rs-compare/`）與低點比對（`/screener/lows/`）；支援跨市場儲存組合（`ScreenerPreset`）與個人自選清單（`/watchlists/`）。
- **手機響應式模式**：手機寬度下提供上方常駐摘要列、底部單手切換列與觸控捲頁隔離。

## 4. 遠端安全連線方式（人在外面用 iPhone / iPad 看）

開發版 Web App 基於安全規範僅允許本機 loopback 連線（`127.0.0.1`），不直接對外開放公網。若你不在 Mac 旁邊，可透過以下任一加密通道安全存取：

1. **SSH Port Forward**（筆電／手機 SSH App）：
   ```sh
   ssh -L 8000:127.0.0.1:8000 <mac-user>@<mac-tailscale-or-lan-host>
   ```
   然後在手機／筆電瀏覽器開 `http://127.0.0.1:8000/screener/`。
2. **Tailscale Serve（僅限你本人 Tailnet）**：
   先在 Mac 執行 `sh scripts/run_screener_web.sh`，再視需要以 `tailscale serve --bg 8000` 只將存取權暴露給自己的 Tailscale 帳號裝置。
