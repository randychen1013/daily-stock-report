# Market data API

## fetch_sample(destination: Path, start: date, end: date, *, transport=None, now=None, sleep=None) -> dict

固定11筆請求，唯一網路模組。新目錄才可寫；保存原始回應及manifest.json；每次12.1秒，逾時30秒，20MiB上限，不重試。
測試可注入transport(url)->bytes、now()->aware datetime、sleep(seconds)。錯誤DataSourceError.code及安全訊息，不輸出上游本文或敏感路徑。部分失敗保留incomplete清單，不能匯入。

## build_research_snapshot(directory: Path, filters: dict | None = None) -> ResearchImport

純本機、不寫入、不連網。回傳.snapshot與.quality字典；manifest.json需完整11項且符合固定來源及請求，原始檔只准同目錄預期名稱，拒絕symlink、指紋／筆數／欄位／日期不符與異常JSON。
預設篩選沿用RS>80、均線啟用、RS線關閉；可傳完整filters物件設定RS線at_high／breakout。TW基準TAIEX、US基準QQQ；^GSPC也在快照但不參與股票排名。
無效格式或未知IPO觀測太短拋DataSourceError；合法價格缺漏不造假修補，交給screen的incomplete診斷。

## CLI

- `stock-report market-fetch DIRECTORY --start YYYY-MM-DD --end YYYY-MM-DD`：下載新目錄，stdout manifest。
- `stock-report market-import DIRECTORY [--quality] [--rs-threshold N] [--rs-operator {>,>=}] [--no-sma] [--rs-line {at_high,breakout}]`：stdout快照或品質摘要。
- `stock-report screen SNAPSHOT`：維持離線，研究快照輸出明示研究報告。

正常退出0；screen資料不完整1；設定／來源／匯入錯誤2並輸出stderr結構化錯誤。錯誤沒有原始上游內容或系統完整路徑。命令不寫通知或改使用者設定。
