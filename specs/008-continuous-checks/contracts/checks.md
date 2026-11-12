# 檢查命令

`sh scripts/check.sh`：locked sync、全部pytest、Django check／migration drift、build，set -eu任何失敗即停止。
`STOCK_REPORT_STATE_DIR=<新空目錄> STOCK_REPORT_SMOKE_PORT=8766 sh scripts/check_web_http.sh`：先確認埠未用，再準備私密demo帳號、啟動及實際HTTP煙霧、退出trap關閉本次子程序。不接收遠端host或任意URL。
prepare_web_smoke.py拒絕既有／非空／symlink狀態、非development或非demo來源，exit2；不支援正式帳號建立。
GitHub workflow只定義無部署的quality job，觸發PR／main push／手動；contents:read、10分鐘timeout、固定action SHA。遠端未執行，權限與hosting不代填。
