# 全量驗證欄位計算

```python
from daily_stock_report import load_snapshot
from daily_stock_report.verification import build_verification_export, verification_to_dict

source = load_snapshot("your-validated-snapshot.json")
result = verification_to_dict(build_verification_export(source))
```

新模組不讀網路／env／DB、不寄信，輸入須經既有snapshot loader驗證。它保留全部合資格股票，不依PR門檻／MA／原100檔限制刪列；股票名稱／板別由資料來源另join，不能由代碼長度猜。

三個MA比較獨立，缺值為null；PR沿用各市場共池與部分期間模型。RS線檢查最近63日各自含當日的252日窗口，至少314市場日期可全部檢查。只要有效窗口有創高就true；63次完整全無才false；其餘null。latest_confirmed與checked_sessions揭露只能確認到哪裡，不補0或縮year窗口。

scope永遠是declared_snapshot_universe，且保留is_demo／price_basis／cutoff。成功算出列並不能認證全市場來源；實際寄送仍需當期母體、價格口徑及授權核對。未就緒不得用研究7股寄成全市場。

```sh
uv run --locked pytest tests/test_verification.py
sh scripts/check.sh
```

真正Gmail附件／發送仍待資料帳號與全市場驗收，詳tasks T006/T007。使用者已確認本人Gmail與TAIEX／QQQ，私有地址不在Git。允許評估付費但沒有授權購買。

## 美股真實原始資料續傳

Fugle／Massive免費帳號已接通，不重問收件人、基準或帳號。金鑰只放忽略的本機私有檔，不能填在命令列：

```sh
.venv/bin/python -u -m daily_stock_report.market_data.us_verification_fetch \
  --as-of 2026-11-12 \
  --destination data/local/us-verification-20261112-v1 \
  --key-file data/local/market-data-credentials/keys.json
```

相同命令可續傳，執行前先看manifest與現有程序，避免同一工作重啟；程序鎖亦會拒絕並行寫入。三交易所XNAS／XNYS／XASE完整分頁與314日來源分檔，每檔內含原始bytes（base64）、SHA256、請求身分與取得時間。約5次/分鐘，限速等待可能超過一小時；這是本機程序，不保證Mac睡眠或重啟後自動執行。raw_acquisition_complete仍保留full_market_verified=false；上市日、改名映射、缺日與股票分類完成前不能寄送。

此日曆有界2025-08-01至2026-12-31，假日依[NYSE現行日曆](https://www.nyse.com/trade/hours-calendars)及[ICE公布的2025／2026表](https://ir.theice.com/press/news-details/2024/NYSE-Group-Announces-2025-2026-and-2027-Holiday-and-Early-Closings-Calendar/default.aspx)核對；非通用長期日曆服務。提早收盤日仍包含，11/11銀行假日不排除。

## 台股兩個獨立續傳工作

先確認目前程序／鎖與manifest，勿重複啟動。兩個工作用不同供應商，不共享金鑰或突破單一來源速率：

```sh
.venv/bin/python -u -m daily_stock_report.market_data.tw_verification_fetch \
  --plan data/local/tw-verification-source-20261113-v1/plan.json \
  --destination data/local/tw-prices-20261113-v1 --mode prices \
  --key-file data/local/market-data-credentials/keys.json
.venv/bin/python -u -m daily_stock_report.market_data.tw_verification_fetch \
  --plan data/local/tw-verification-source-20261113-v1/plan.json \
  --destination data/local/tw-dividends-20261113-v1 --mode dividends
```

實際plan有1986候選、335市場日期（2025-07-01至2026-11-13，314窗口始2025-07-30）、含TIB31檔及5個富果預設母體缺席者，沒有刪掉。價格共3914段，1.1秒以上；股利1986個匿名請求，12.5秒以上，理論約6.9小時，另需重試與驗收，不保證完成時間。原始股價與事件分開保存，尚未重建股本調整或產生正式PR；無需為了更快擅自付費。source層404仍是待核對缺漏，不是確定上市歷史不足。

## 可篩選附件工具（目前只驗合成資料）

scripts/verification-workbook/render.mjs以verification_to_dict JSON及可選公司／交易所metadata輸出兩張Excel Table，原生autoFilter、凍結前2欄／前6列，所有股票列保留。以Codex load_workspace_dependencies提供的Node與@oai/artifact-tool執行；node_modules本機symlink被忽略，不是應用依賴，不能在一般CI假設已安裝。model.mjs的7個純JS測試已加入一般check.sh。

renderer只呈現已算快照，不以浮點顯示值重算exact MA旗標；保留測試／declared scope／未知與來源價格口徑。測試JSON與XLSX僅在data/local/verification-workbook-test，不是本次真實清單，不寄送。資料方案與下一步見[設定指引](../../docs/integrations/verification-data-setup.md)。
# 離線來源稽核

完整美股raw可生成所有候選的schema4試算；metadata尚未完整時會保留unknown與阻擋PR，不可寄成全市場已驗。下列入口不讀key／寫檔；`result['metadata']`可供workbook，`result['quality']`保存來源與待核原因。不要在stdout印完整payload／來源。

```python
from daily_stock_report.market_data.us_verification_snapshot import load_us_verification_snapshot
from daily_stock_report.verification import build_verification_export, verification_to_dict

result = load_us_verification_snapshot("data/local/us-verification-20261112-v1")
export = verification_to_dict(build_verification_export(result["snapshot"]))
```

美股raw已完成314日。Overview目前正在同root續傳，先確認現有session／lock，不要重複啟動；失敗可沿用下列命令。--max-new 2是有界checkpoint，移除後續傳同一queue；只保存rawmetadata，沒有改名接價／排名認證。

```sh
.venv/bin/python -u -m daily_stock_report.market_data.us_metadata_fetch \
  --destination data/local/us-verification-20261112-v1 \
  --key-file data/local/market-data-credentials/keys.json --wait-for-raw
```

轉板補史plan已私存在`data/local/tw-verification-source-20261113-v1/history-supplement-plan.json`；先確認沒有同一queue在執行，才用以下命令。它等待原price collector釋放鎖且狀態完整，不與同帳號價格下載併發。原worker失敗則queue也安全結束，先按原CLI續傳primary，再重啟此命令。

```sh
.venv/bin/python -u -m daily_stock_report.market_data.tw_history_supplement \
  --primary-plan data/local/tw-verification-source-20261113-v1/plan.json \
  --primary-directory data/local/tw-prices-20261113-v1 \
  --plan data/local/tw-verification-source-20261113-v1/history-supplement-plan.json \
  --destination data/local/tw-history-supplement-20261113-v1 \
  --key-file data/local/market-data-credentials/keys.json
```

```python
from daily_stock_report.market_data.us_verification_adapter import load_us_source_plan
from daily_stock_report.market_data.tw_source_audit import load_tw_source_audit

us = load_us_source_plan("data/local/us-verification-20261112-v1")
tw = load_tw_source_audit(
    "data/local/tw-verification-source-20261113-v1/plan.json",
    "data/local/tw-prices-20261113-v1",
    "data/local/tw-dividends-20261113-v1",
)
```

這兩個入口不讀key、不取網路或寫檔，可稽核正在更新的atomic cache；每次結果僅代表讀到的資料。full_market_verified固定false，還有IPO／轉板、缺日／停牌及事件比例待對帳，不直接當寄送許可。不要直接印完整來源或任何憑證檔；如需保存結果，以acquisition_io.save_private_json寫入ignored data/local並只輸出計數。
