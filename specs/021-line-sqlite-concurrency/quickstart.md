# 真實SQLite競爭回歸

```sh
uv run --locked python scripts/check_line_concurrency.py
uv run --locked pytest tests/test_line_concurrency.py
sh scripts/check.sh
```

CLI必須以獨立process執行，內部用test settings與全新temporary SQLite file，不讀runtimeDB、不發網路請求；pytest wrapper另過濾runtime設定。成功stdout只含aggregate JSON，print前已清理DB目錄。任何timeout／不變量失敗非零，不能只查看stdout status。

三種情境各五次：同intent正確密碼、第一次錯密碼、已有四次失敗再錯。兩個thread各自DB connection，真實password check後barrier強制讀取相同guard／proof；驗單一連結與identity、持久counter1／5及lock、receipt保留。普通check.sh／既有CI pytest會自動納入，沒有額外服務或依賴。

使用DELETE journal、2秒DB timeout、10秒barrier／20秒join、pytest child90秒。這是SQLite thread安全回歸，test MD5 hasher不表示production密碼成本、PG／WAL／多process／負載已驗證。正式部署仍需目標環境驗證。
