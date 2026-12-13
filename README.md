# Daily Stock Report

台股（上市／上櫃／創新板／興櫃／ETF）與美股（複委託可交易範圍）每日收盤資料同步、相對強度（PR／RS 線）與技術指標計算、`.xlsx` 驗證活頁簿輸出，以及登入保護的響應式看盤與族群統計網站（Django + SQLite bundle）。

## 核心規格與運作指引

- 現行需求摘要：[docs/requirements-summary.md](docs/requirements-summary.md)
- 主力網站與每日更新規格：[specs/026-daily-screener-website/spec.md](specs/026-daily-screener-website/spec.md)
- 全市場驗證計算規格：[specs/025-full-market-verification/spec.md](specs/025-full-market-verification/spec.md)
- 本機看盤網站操作：[docs/integrations/daily-screener-web.md](docs/integrations/daily-screener-web.md)
- 股票 MCP 使用者指南與十個提問範例：[docs/integrations/stock-mcp-user-guide.md](docs/integrations/stock-mcp-user-guide.md)
- 雲端部署（Railway / VPS）：[docs/integrations/cloud-deployment.md](docs/integrations/cloud-deployment.md)
- 本機 Mac 每日自動化：[docs/integrations/daily-automation-mac.md](docs/integrations/daily-automation-mac.md)
- 最新交接狀態：[docs/development-handoff.md](docs/development-handoff.md)

## 常用指令

環境固定為 Python 3.14（`uv` 鎖檔）與 `.node-version` 指定之 Node.js：

```sh
# 完整回歸測試、Django system/migration 檢查、前端檢查與套件建置
sh scripts/check.sh

# 隔離示範環境 HTTP 冒煙測試（不觸碰現有 DB）
smoke_state=$(mktemp -d)
STOCK_REPORT_STATE_DIR="$smoke_state" STOCK_REPORT_SMOKE_PORT=8766 sh scripts/check_web_http.sh

# 本機啟動快速看盤網站（http://127.0.0.1:8000/screener/）
sh scripts/run_screener_web.sh

# 每日收盤增量同步與原子更新網站快照（--no-send 僅更新網站、--no-refresh 離線重建）
sh scripts/run_daily_verification.sh --preflight
sh scripts/run_daily_verification.sh --no-send

# 建立本機／雲端會員帳號
.venv/bin/stock-report-web create_member <username>
```

## CI/CD 與部署

- `.github/workflows/checks.yml` 於 `push`（`main`）與 PR 自動執行 `scripts/check.sh` 與 `scripts/check_web_http.sh`。
- 雲端私人自用透過根目錄 `Dockerfile`（`gunicorn` + `Caddy` + `scripts/cloud_entrypoint.py` + `settings.private_cloud`）部署於 Railway（Wait for CI），未設 `STOCK_REPORT_PRIVATE_OWNER_USE=1` 之 `settings.production` 預設維持 `demo` 示範口徑。
- 所有原始行情快取、SQLite bundle、`.xlsx`、憑證與會員資料庫均保存在忽略的 `data/local/`，不進入 Git。
