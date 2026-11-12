# API操作

本機啟動並以既有網頁登入後，同一瀏覽器開啟`http://127.0.0.1:8765/api/v1/strategies/`，可取得v1 JSON。未登入curl `http://127.0.0.1:8765/api/v1/session/`回JSON401，不重導HTML。

六端點／欄位／分頁見contracts/read-api.md。API沿用同源session，session只回自己的id／username與CSRF token；不回外部憑證。page固定25，非ASCII正整數400、超頁404。report依固定run驗證，不重算。

`uv run --locked pytest tests/test_member_read_api.py`；`sh scripts/check.sh`；demo HTTP `scripts/smoke_web.py --port 8765`。沒有寫入API、CORS／bearer token、原生登入或Android安裝版。
