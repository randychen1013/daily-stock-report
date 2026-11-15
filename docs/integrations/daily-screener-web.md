# Daily Screener & Chart Web App (本機快速看盤＋細粒度族群分類)

本功能將每日驗證管線匯出的還原日K線、SMA50／150／200、PR 與細粒度族群統計打包成唯讀 SQLite 快照 (`daily-web-bundle.sqlite3`)，並透過本機 Web 介面 `/screener/` 提供快速切股與族群過濾看盤。

## 1. 先產生每日快照與 Web Bundle

每日自動更新或手動執行管線時，會一併在輸出目錄（例如 `data/local/outputs/20261114/`）寫入 `daily-web-bundle.sqlite3`：

```sh
sh scripts/run_daily_verification.sh --no-send
```

## 2. 啟動本機快速看盤網站

```sh
sh scripts/run_screener_web.sh
```

- 啟動後開啟瀏覽器進入：`http://127.0.0.1:8000/screener/`
- 若是首次使用本機網站資料庫，腳本會自動建立一位本地成員帳號，並將隨機密碼寫入僅限本機讀取 (`0600`) 的：
  `data/local/web-development/local-login.txt`
- 如需手動建立其他帳號或修改密碼，可使用既有指令：
  `.venv/bin/stock-report-web create_member <username>`

## 3. 快速看盤操作說明

- **切換市場**：右上角切換「台股 TW」與「美股 US」。
- **細粒度族群分類**：點選上方族群膠囊（例如「記憶體」、「散熱與熱管理」、「功率半導體與類比／電源IC」等）或使用下拉選單，可立即聚焦該族群成分股。
- **篩選與搜尋**：快速切換「強勢精選 / RS創高 / 均線多頭 / 全部」，支援代碼、公司名稱、族群名稱即時搜尋與 PR 排序。
- **鍵盤快速瀏覽**：非輸入框焦點時，按 `↑` / `↓` 或 `K` / `J` 鍵即可上下切換個股；滑鼠拖曳平移、滾輪縮放，右上「TradingView 備查 ↗」可外連單檔複查。
- **走勢與均線疊加**：上方主圖為股本事件還原日K（紅漲綠跌），可開關橘線 `SMA50`、藍線 `SMA150`、紫線 `SMA200`；下方副圖同步顯示 `RS Line (個股 ÷ 大盤)` 與大盤基準走勢。

## 4. 遠端安全連線方式（人在外面用 iPhone / iPad 看）

開發版 Web App 基於安全規範僅允許本機 loopback 連線（`127.0.0.1`），不直接對外開放公網。若你不在 Mac 旁邊，可透過以下任一加密通道安全存取：

1. **SSH Port Forward**（筆電／手機 SSH App）：
   ```sh
   ssh -L 8000:127.0.0.1:8000 <mac-user>@<mac-tailscale-or-lan-host>
   ```
   然後在手機／筆電瀏覽器開 `http://127.0.0.1:8000/screener/`。
2. **Tailscale Serve（僅限你本人 Tailnet）**：
   先在 Mac 執行 `sh scripts/run_screener_web.sh`，再視需要以 `tailscale serve --bg 8000` 只將存取權暴露給自己的 Tailscale 帳號裝置。
