# 雲端純唯讀 MCP Server 與 Hermes Agent 串接指南

本文件說明如何在正式站（Railway）啟用 **100% 純唯讀 MCP 端點（`POST /mcp/`）**，並從獨立雲端容器（或本機面試展示環境）使用 **Nous Research Hermes Agent** 安全連線，執行自然語言複合選股、動態題材追蹤（如低軌衛星、CPO）、自訂日 K 指標精算（如波動率收縮 VCP）與管線異常根因診斷（RCA）。

---

## 1. 架構與資安保證（方案甲：正式機 0 寫入）

- **預設關閉（Fail-Closed）**：未設定 `STOCK_REPORT_MCP_TOKEN`（或長度不足 32 字元）時，`/mcp/` 一律回傳 `404`。
- **三層物理唯讀隔離**：
  1. 僅暴露 8 個查詢工具（`get_pipeline_status`、`describe_screener_schema`、`get_top_sectors`、`resolve_stocks`、`get_stock_detail`、`screen_stocks`、`compare_relative_strength`、`get_stock_candles`），無任何寫入、Raw SQL 或外部抓價工具。
  2. 行情快照庫強制透過 `file:...?mode=ro` 唯讀開啟。
  3. 與網站會員資料庫 `web/db.sqlite3` 完全物理隔離，且拒絕純 Cookie 驗證（僅認 `Authorization: Bearer <TOKEN>` 常數時間比對）。
- **無狀態看盤交接（Stateless Deep Link）**：選股工具自動回傳帶條件與代碼清單的 `/screener/` 連結；點開即可檢視雙視窗 K 線並混用網站篩選器，且**不會覆蓋瀏覽器原有的篩選草稿**。

---

## 2. 正式站（Railway）啟用步驟

1. 在本機產生一把高強度金鑰（至少 32 字元）：
   ```sh
   python3 -c "import secrets; print(secrets.token_urlsafe(36))"
   ```
2. 在 Railway 股票網站 Service（`web`）新增以下環境變數（**切勿寫入 Git**）：
   - `STOCK_REPORT_MCP_TOKEN=<剛才產生的金鑰>`
   - `STOCK_REPORT_PUBLIC_BASE_URL=https://<你的Railway公開網域>`（選填；未填時會自動依 HTTPS 請求標頭推導公開網域）
3. 部署完成後可用 `curl` 快速驗證握手（請將 `<URL>` 與 `<TOKEN>` 替換為實際值）：
   ```sh
   curl -fsS -X POST "https://<你的Railway公開網域>/mcp/" \
     -H "Authorization: Bearer <TOKEN>" \
     -H "Content-Type: application/json; charset=utf-8" \
     -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
   ```

> **重要提醒**：因正式站啟用 `SECURE_SSL_REDIRECT = True` 與嚴格 `ALLOWED_HOSTS` 白名單，即便你的雲端 Hermes 部署在同一個 Railway Project 內，連線網址也請一律填寫**公開 HTTPS 網址**（`https://<你的Railway公開網域>/mcp/`），切勿填寫 `http://web.railway.internal:8080/mcp/` 以免遭 `400`/`301` 攔截。

---

## 3. 雲端部署 Hermes Agent（獨立容器）設定方式

1. **獨立容器與持久化磁碟**：
   - 請在**獨立的第二個 Railway Service 或獨立雲端 VPS** 部署官方映像 `nousresearch/hermes-agent:latest`（切勿塞入股票網站同一容器，避免爭搶記憶體或 `/data` 5GB 磁碟空間）。
   - 務必掛載獨立 Persistent Volume 至容器內的 **`/opt/data`**，確保設定、Telegram 綁定、記憶庫與自訂題材檔重啟不遺失。
2. **掛載遠端 MCP Server（`~/.hermes/config.yaml` 或 `/opt/data/config.yaml`）**：
   ```yaml
   mcp_servers:
     daily_stock:
       url: "https://<你的Railway公開網域>/mcp/"
       headers:
         Authorization: "Bearer <你的STOCK_REPORT_MCP_TOKEN>"
   ```
3. **安裝隨附的股票研究技能（`SKILL.md`）**：
   - 將本倉庫的 [SKILL.md](hermes-skill-daily-stock/SKILL.md) 複製至 Hermes 的 `~/.hermes/skills/daily-stock-research/SKILL.md`（容器內對應 `/opt/data/skills/daily-stock-research/SKILL.md`）。
   - 重啟 Hermes 後輸入 `/tools` 確認 `daily_stock` 旗下 8 個工具就緒，即可在 CLI 或透過 `hermes gateway setup` 綁定 Telegram 使用。

---

## 4. 雲端環境擷取財經 KOL 資訊之防封鎖建議

當 Hermes 運行於雲端機房 IP（Railway / AWS / VPS）時，直接以爬蟲抓取 YouTube 字幕可能遭遇反機器人封鎖，建議採以下零改碼組合：
1. **YouTube 頻道公開 RSS（機房 IP 不封鎖）**：訂閱頻道公開 XML Feed（`https://www.youtube.com/feeds/videos.xml?channel_id=...`）取得最新集數標題與時間軸章節說明。
2. **內建搜尋與摘要抽取**：搭配 Hermes 內建 `web_search` / `web_extract`（Tavily / Brave / Firecrawl 免費額度）檢索當日節目重點整理與相關產業新聞。
3. **選配輕量第三方字幕 API**：若需完整逐字稿，可在 Hermes 環境配置免費層字幕服務，擷取後一律透過 `resolve_stocks` 與 `screen_stocks` 進行確定性量化查核。

---

## 5. 本機離線／面試合成資料一鍵 Demo（免 API Key、免網路）

在面試現場或公開作品集環境中，無須連接正式站或準備行情金鑰，可直接以內建合成快照啟動 `stdio` MCP Server：

```yaml
# ~/.hermes/config.yaml（本機合成資料展示模式）
mcp_servers:
  daily_stock_demo:
    command: "/絕對路徑/.venv/bin/python"
    args: ["-m", "daily_stock_report.mcp_server", "--demo"]
```

此標準 MCP 與 `SKILL.md` 介面同時相容於 Hermes Agent 與 OpenClaw 等支援 Model Context Protocol 之代理平台。
