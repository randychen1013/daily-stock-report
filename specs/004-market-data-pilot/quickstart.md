# 真實資料研究：操作

```sh
uv sync --locked
uv run --locked stock-report market-fetch data/local/finmind-sample --start 2025-01-01 --end 2026-11-11
uv run --locked stock-report market-import data/local/finmind-sample > /tmp/stock-report-real-snapshot.json
uv run --locked stock-report market-import data/local/finmind-sample --quality > /tmp/stock-report-quality.json
uv run --locked stock-report screen /tmp/stock-report-real-snapshot.json > /tmp/stock-report-real-report.json
sh scripts/check.sh
```

下載約2分鐘加網路延遲，單次11請求；目錄存在時拒絕覆蓋，改用新目錄。後兩步可斷網重跑。不要把研究快照或原始價格提交Git。
研究樣本RS是台股4檔／美股3檔之間的百分位，不是全市場排名；價格調整與日曆尚待正式驗證。取得時間只證明這次何時取回，不能證明歷史當時已知。
^GSPC與QQQ保留為基準，預設美股RS線以QQQ比較。低點篩選未在此增量實作。
