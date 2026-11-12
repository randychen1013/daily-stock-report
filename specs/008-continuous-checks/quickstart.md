# 自動檢查操作

```sh
sh scripts/check.sh
smoke_state=$(mktemp -d)
STOCK_REPORT_STATE_DIR="$smoke_state" STOCK_REPORT_SMOKE_PORT=8766 sh scripts/check_web_http.sh
```

目錄必須新空；目前一般開發頁使用8765，煙霧用8766避免干擾。準備與驗證只會建立合成測試資料，完成會關閉煙霧server；結果／憑證留該私密暫存目錄，不進Git。
未來獲授權設定GitHub遠端後，checks.yml可跑同一流程。現在沒有遠端執行紀錄或CD部署；不要把本機通過當成GitHub／Linux已跑過。建立／發布遠端、正式部署、branch protection及環境憑證須明確目的地，不能自行猜測。
