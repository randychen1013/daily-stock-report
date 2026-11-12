# 會員JSON寫入

先用既有網頁登入同源session，再GET `/api/v1/session/`取得csrf_token與app環境／版本；POST都帶`Content-Type: application/json; charset=utf-8`、`X-CSRFToken`與session cookie。不要把token貼到日誌或共用文件。

新建`/api/v1/strategy-previews/`傳{name,config}→201取得preview.id；可owner GET `/api/v1/previews/{id}/`檢視。確認POST `/api/v1/previews/{id}/confirm/`，body必須`{}`，取得strategy id／revision。

修改POST `/api/v1/strategies/{id}/previews/`傳name/config/expected_revision，檢視再confirm；更新股票清單POST `/api/v1/strategies/{id}/run/`傳expected_revision。新run201、同日同結果200且created=false。錯誤看error.code，stale重新讀目前設定，勿自動拿舊資料覆寫。

精確schema與錯誤見contracts/write-api.md。JSON64KiB、UTF8、object、無duplicate／NaN／surrogate，拒絕未知key與控制字元名稱。HTTP狀態成功不代表行情當日完整／通知已發送，需看result.status。

`uv run --locked pytest tests/test_member_write_api.py`；完整`sh scripts/check.sh`；本機demo HTTP `scripts/smoke_web.py --port 8765`。這仍是同源API，不含原生App登入／安裝或外部通知。
