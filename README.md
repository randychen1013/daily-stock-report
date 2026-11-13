# Daily Stock Report

台股與美股選股專案。已有**離線計算核心**、**真實行情研究匯入**及**成員設定網頁**，驗證主 RS、RS 線與均線條件。
目前可下載小批量真實資料、離線重跑；完整日用產品仍在開發，示例不是投資推薦。

## 開始使用

需要 uv；專案固定 Python 3.14.10。

```sh
uv sync --locked
uv run --locked stock-report demo
uv run --locked stock-report demo --snapshot > /tmp/stock-report-demo.json
uv run --locked stock-report screen /tmp/stock-report-demo.json
sh scripts/check.sh
```

`demo` 用固定虛構日曆及價格，TW／US 各四股及一個指數。四股 RS 預期為 1、33、66、99。
`demo --snapshot` 可查看完整輸入；`screen` 只讀指定本機 JSON，不下載、不修改資料、不發通知。
正常完成含零結果 exit 0，資料不完整 exit 1，格式／設定錯誤 exit 2。報告 stdout、錯誤 stderr。

## 成員設定網頁

```sh
uv sync --locked
uv run --locked stock-report-web migrate --noinput
uv run --locked stock-report-web create_member your-handle
uv run --locked stock-report-web runserver 127.0.0.1:8765 --noreload
```

開啟 http://127.0.0.1:8765/ 。可登入、修改密碼、建立／預覽／確認保存設定，並唯讀查看其他成員的已保存設定與結果。
預覽15分鐘、單次確認、舊版本不能覆寫新版；後端同時檢查本人權限，沒有管理員例外。設定名稱與參數由畫面輸入，低點參數不自動預設。
本機預設合成資料，頁面明示環境／版本；正式行情、公開部署與手機App仍待交付。
本輪的本機測試帳號存在忽略的`data/local/web-development/local-test-accounts.json`，請勿提交或貼出密碼。
[完整操作](specs/007-member-settings-web/quickstart.md)與[權限／HTTP驗證](specs/007-member-settings-web/validation.md)。

## 會員API

登入後可用`/api/v1/`讀取自己的身份、共享已確認設定、股票清單、執行歷史與固定報表；沿用session，未登入JSON401，列表每頁25筆。
共享讀取API沒有私人draft或帳號email／password／外部憑證。另有owner-only預覽／確認與更新API，需session＋CSRF；沒有新增原生App登入。
[端點與操作](specs/013-member-read-api/quickstart.md)、[驗證](specs/013-member-read-api/validation.md)。

設定寫入依「私人預覽→確認保存」與版本檢查，朋友不能修改；UTF8 JSON限64KiB、未知欄位／重複keys／非有限數拒絕。
[寫入操作與schema](specs/015-member-write-api/quickstart.md)、[驗證](specs/015-member-write-api/validation.md)。session亦回傳環境／版本metadata供前端核對。

## 更新清單與歷史

已確認設定可按「更新我的股票清單」，結果綁定該版設定；所有會員可唯讀歷史，只有本人能更新。
同日相同結果沿用紀錄，改版後保留舊結果，資料未就緒不冒充零檔。執行日與行情日期分開。
`uv run --locked stock-report-web run_saved_strategies`提供一次批次入口，未安裝排程，也不下載行情或發通知。
[操作與契約](specs/010-saved-screening-runs/quickstart.md)、[驗證](specs/010-saved-screening-runs/validation.md)。

## 三通知報表預覽

從執行紀錄進入「預覽 Gmail／LINE／Notion 報表」，三者使用同一份保存結果與行情日期；長清單完整分段，未就緒不冒充零檔。
已產生無收件人的MIME、LINE文字與Notion每日頁面／完整股票表格計畫，**尚未投遞**；帳號連結、母頁／接收目標與排程另接。
[純模組與操作](specs/011-notification-report-previews/quickstart.md)、[驗證](specs/011-notification-report-previews/validation.md)。

Notion格式依確認需求為每日新頁面內含完整股票表格，長清單不截斷；[格式與驗證](specs/014-notion-daily-page-plan/quickstart.md)。LINE第一版私訊與群組都要，實際連結仍待完成。

投遞前資料檢查與安全重試為獨立純API：核對TW／US各自預期行情日，正式阻擋demo／research；不確定寫入須核對，不能直接重送。[政策與邊界](specs/012-delivery-readiness-policy/quickstart.md)。目前未接worker或真實投遞。

LINE接收邊界另有純驗證API：原bytes驗簽後才解析私訊／群組綁定命令，事件不可變且不輸出敏感repr。
[驗證與後續綁定邊界](specs/016-line-webhook-verification/quickstart.md)。callback尚未公開部署、未驗真實LINE綁定，驗簽成功不代表同意收件。

私有綁定核心已加入一次性碼雜湊／過期／限流、本人查詢與取消、待確認候選及持久事件去重；群組需核對已驗個人身份。
[服務與邊界](specs/017-private-line-link-intents/quickstart.md)。另有[本人密碼確認／撤銷服務](specs/018-line-confirmation-core/quickstart.md)，含持久失敗限制及撤銷群組連帶處理；[私有管理網頁與callback端點](specs/019-line-management-web/quickstart.md)已提供，尚未公開部署；[LINE帳號準備](docs/integrations/line-setup.md)可於之後依步驟完成。
私人[LINE v1 API](specs/020-private-line-api/quickstart.md)可用同源session＋CSRF操作相同流程，只回本人遮蔽資訊；尚無App專用登入或原生App。
[失效事件純解析](specs/022-line-lifecycle-verification/quickstart.md)已驗證封鎖與離群證據，尚未接入callback或資料庫撤銷。

## 上下同步K線

登入後從「同步圖表」或股票連結進入：上方標的、下方自選基準，共用市場日期及水平視窗。
拖曳、滾輪／按鈕及鍵盤可操作；缺日保留空位，上市前區間不假造價格。來源／截止及示範／研究標示可見。
[操作與驗證限制](specs/009-synchronized-candles/quickstart.md)：目前通過狀態模型、HTTP及套件驗證，Work瀏覽器控制停用，尚無視覺驗收。
完整開發檢查另需`.node-version`的Node24.22.3，本機已安裝在忽略的`.local-tools/`；後端與瀏覽器使用者不需Node伺服器，沒有npm依賴或外部圖表CDN。

## 真實行情研究

```sh
uv run --locked stock-report market-fetch data/local/finmind-sample --start 2025-01-01 --end 2026-11-11
uv run --locked stock-report market-import data/local/finmind-sample > /tmp/stock-report-real.json
uv run --locked stock-report market-import data/local/finmind-sample --quality
uv run --locked stock-report screen /tmp/stock-report-real.json
```

下載約兩分鐘加網路延遲，固定11請求、無金鑰、不覆寫既有目錄。後續匯入與篩選不連網。
來源為FinMind：TW四股及TAIEX、US三股與QQQ／S&P500，另取台股交易日曆。原始回應、取得時間及SHA256留在忽略的`data/local/`。
這是**本機非商業研究樣本**，RS僅在樣本內排名，價格調整口徑未核實，不是全市場正式選股；商用／分享授權仍需確認。
研究格式schema2與既有schema1隔離；每份研究報告明示口徑、日曆及取得時間限制。IPO未知時保留null，觀測期至少253個交易日才可採完整公式；不把下載首日當上市日。
零價保留診斷、不補值，必要區間缺漏仍阻擋受影響市場。

```python
from daily_stock_report.market_data import fetch_sample, build_research_snapshot

imported = build_research_snapshot("data/local/finmind-sample")
snapshot_dict = imported.snapshot
quality = imported.quality
```

介面與驗證證據見[行情API](specs/004-market-data-pilot/contracts/market-data-api.md)及[實際驗證](specs/004-market-data-pilot/validation.md)。

## 自選低點研究

```sh
uv run --locked stock-report swing-research data/local/finmind-pilot-20261111 --market US --benchmark QQQ --first 2026-07-29 --second 2026-11-05 --left 2 --right 2 --radius 3
```

來源目錄請換成你的已下載資料。兩日期、左右確認根數及容許範圍全部必填，沒有自動套用策略預設。
使用日最低價，個股在各基準日期前後的市場交易日窗口取嚴格低點；固定依最低價、最近、較早選點。
上例的截至11月11日資料尚不足以完成radius3窗口，退出1並回報等待確認；不把未定當零結果。明示radius2則可完成研究比較。
純計算API為`daily_stock_report.swings.compare_swing_lows`；來源API為`market_data.build_research_low_input`。
[規則與介面](specs/005-swing-low-core/contracts/swing-api.md)、[驗證證據](specs/005-swing-low-core/validation.md)。設定保存及圖表已有本機入口；正式全市場服務與App仍待開發。
已確認IPO太晚的股票可排除低點比較，仍留在可計算的部分期間RS排名；來源漏價及未知IPO截短不能冒充這種排除。

## 多條件組合預覽

`daily_stock_report.preview.preview`先保留原市場RS排名，再與可選低點規則交集；原RS／均線及低點原因都保留。
各市場獨立處理；資料未定時清單為null，個股條件未定另列`unresolved_symbols`。關閉低點不需要Low資料。
此組合核心是Python套件API，由成員設定網頁呼叫；沒有獨立預覽CLI。[操作範例](specs/006-combined-screening-preview/quickstart.md)及[真實驗證](specs/006-combined-screening-preview/validation.md)。

## 計算與 API

主 RS 使用從當日回看的 63／126／189／252 交易日累積報酬，原權重 40／20／20／20。
上市歷史不足時，只取已具備的完整窗口，按原權重比例歸一化後，與同市場其他股票一起排名。
最短窗口需要 64 個日收盤價。供應商漏資料不能當成新股或自動縮短公式。
排序分數以 12 位半入，百分位映射到 1–99；原始加權報酬不是 RS 評分。

RS 線為股票／同市場基準，252 個交易日比值可選觸及前高或嚴格突破。
均線條件為 `close > SMA50 > SMA150 > SMA200`；不足／不符合／關閉分開呈現。
正式schema1採拆股等股本事件調整的價格報酬，現金股利不再投入；快照宣告口徑，核心不驗證供應商調整因子。
研究schema2使用`provider-close-unverified-v1`，不能宣稱符合上述正式價格口徑。

```python
from daily_stock_report import load_snapshot, screen, report_to_dict

report = screen(load_snapshot("/tmp/stock-report-demo.json"))
result = report_to_dict(report)
```

模組責任、輸入格式、版本、時間與錯誤契約見
[core-api.md](specs/003-offline-screening-core/contracts/core-api.md) 及
[data-model.md](specs/003-offline-screening-core/data-model.md)。
報告包含母體／日曆／規則版本、逐股期間／權重／狀態與 `matched_symbols`。
只驗證宣告快照，並不證明真實交易日曆或全市場完整性。缺必要來源資料時，該市場評分與符合清單被阻擋，另一市場可獨立完成。

## 自動檢查流程

`.github/workflows/checks.yml`已定義固定工具版本與最小讀取權限的CI；遠端尚未設定，因此未在GitHub執行。
本機可跑相同完整檢查及獨立HTTP煙霧流程：

```sh
sh scripts/check.sh
smoke_state=$(mktemp -d)
STOCK_REPORT_STATE_DIR="$smoke_state" STOCK_REPORT_SMOKE_PORT=8766 sh scripts/check_web_http.sh
```

煙霧只接受新空示範目錄，拒絕覆寫既有DB或使用部署／研究來源；完成自動停止8766測試server，不影響一般8765網頁。
[驗證與遠端未完成狀態](specs/008-continuous-checks/validation.md)。這尚不是完整CD或公開部署。

## 測試與後續

`scripts/check.sh` 執行鎖檔同步、行為測試與套件建置，包含[真實SQLite競爭回歸](specs/021-line-sqlite-concurrency/quickstart.md)（隔離暫存DB）。計算與輸入驗證採 TDD，驗收案例涵蓋正常、拒絕與資料不足。
既有 Python 3.9 環境保留於忽略的 `.venv-python39-backup-20261112/`；新的 `.venv/` 用 3.14.10。

尚待完成：正式行情調整／完整母體與授權、正式每日行情更新／排程與三通知、完整帳號生命週期、Android、圖表視覺／手機驗收、遠端 CI/CD 與正式環境。
完整需求見 [需求摘要](docs/requirements-summary.md)，開發原則見 [constitution](.specify/memory/constitution.md)。

## 全市場驗證欄位準備

[025驗證API](specs/025-full-market-verification/quickstart.md)提供三個獨立MA比較、既有PR及近63日曾創252日RS線高點；保留所有宣告股票及未知狀態，不套100檔限制。Fugle／Massive免費API已接通，美股314日可續傳取得工具已驗；完整母體／價格口徑及真實Gmail附件仍待驗收，不能把研究7股或原始下載進度當成全市場清單。
