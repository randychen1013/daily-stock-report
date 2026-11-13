# US 歷史身分與缺價核對（研究／後續工作，不代表已驗收）

最新執行：314個交易日原始行情已全部取得，10頁reference仍保留8783金融商品／5672普通股與ADR候選。Overview worker完成51新測試，相關回歸326 passed，獨立review無High／Medium；原root lock與rate共用、兩筆真實checkpoint已通過payload驗證，現在使用同一queue續傳。以下早期「尚未probe」敘述僅屬研究起點，不是當前阻塞。歷史AllTickers／Events尚未實取，來源品質／改名與缺價仍未解決，不代表可寄信。

日期：2026-11-13。目標是免費優先、保留所有候選，不把缺價當 IPO，也不要求所有
metadata 完成後才開始可獨立進行的計算準備。下列是工作設計，實際 access／coverage
仍以有界 probe 與 cache 證據為準；尚未發出此文件所列的 provider API 請求。

## 官方文件確定的邊界

- Ticker Overview `/v3/reference/tickers/{ticker}?date=...` 包含 Basic；reference
  歷史窗口是 2 年。`list_date` 是當時交易的**證券**首次公開上市日，不是保證的公司
  IPO 日、目前代碼首次報價日或轉板日。轉交易所不改此日期；證券被替換可以改。
  官方例子 ASND 在 2026-04-17 是 ADRC／2015-01-28，在 ADS 換普通股後的
  2026-04-20 成為 CS／2026-04-20。欄位可缺。
  [官方 Ticker Overview](https://massive.com/docs/rest/stocks/tickers/ticker-overview)
- Ticker Events `/vX/reference/tickers/{id}/events` 也包含 Basic／2 年，仍屬
  experimental，只支援 `ticker_change`。可以使用 ticker 或 composite FIGI；
  使用 ticker 會找目前持有此代碼的實體。它不是完整股務、停牌或併購清單。
  [官方 Ticker Events](https://massive.com/docs/rest/stocks/corporate-actions/ticker-events)
- All Tickers 的 `date` 可查當時有效資料，Basic 也是 2 年。沒有可直接下載的完整
  security-master 檔案；share-class FIGI 比 CIK 更適合區分股別，但也可能變動或缺少。
  CIK 識別申報公司，GOOG／GOOGL 等不同股別可以共用，不能只靠它合併。
  舊日期的類型／交易所可能空白，先用這些欄位篩選會漏掉股票。
  [官方 security-master 說明](https://massive.com/knowledge-base/article/does-massive-have-a-downloadable-security-master)
- 改名前後行情保留原代碼，供應商不自動串接。單一 ticker-change 事件不能證明
  沒有公司重組；404 也不能證明證券從未存在。退市日不一定是最後成交日。
  [官方改名／併購說明](https://massive.com/knowledge-base/article/how-does-massive-handle-ticker-changes-and-acquisitions)
- 沒有合資格成交就沒有 aggregate bar。因此缺 bar 不能直接稱為 API 遺漏，亦不能
  直接稱為停牌。個股範圍查詢只能核對供應商是否也無 bar，並不獨立證明交易所停牌。
  [官方 Custom Bars](https://massive.com/docs/rest/stocks/aggregates/custom-bars)

## 分階段核對與時間預算

1. 原始 314 日期下載完成後，先用同一個 job `.lock` 與 `rate.json` 接續，不能另開
   同來源並行工作繞過限制。原始下載失敗／不完整就不啟動「已完整」metadata 工作。
2. 有界 probe 最多 2 次：第一個可驗歷史 All Tickers 的首頁（2025-08-15），第二個
   可驗 ASND 的 as-of Overview。只用固定 HTTPS domain＋Bearer header，不把 key
   放 URL。probe 的原始 bytes／hash／時間必須可續用，不能為全量階段重新抓。
3. 便宜的歷史交叉核對可查 2025-08-15 的 All Tickers 全分頁，不先加 type／exchange
   filter，以免轉板或空欄位造成假缺漏。估約 10–14 頁、12.5 秒間隔約 2–3 分鐘以上；
   實際頁數尚未驗。相同 ticker 卻 type／FIGI 不同，要核對；不同 ticker 卻相同
   share-class FIGI 只是舊代碼候選，不能直接接價。
4. 個股 Overview queue 可先查沒有正值報價者、其次有缺價／身分矛盾者，最後其餘。
   245 日期快照時 5,672 候選中有 1,118 檔有缺 bar、7 檔完全無正值；這不是最終數字。
   只抓 1,118 筆理論約 3.9 小時；全 5,672 筆約 19.7 小時，另加重試。
   全量 metadata 可以免費背景續傳；不是所有已有完整一年觀測的股票都必須等此
   queue 跑完才可做純計算。是否能寄送仍取決於身分／來源品質 gate，不能把缺漏藏起來。
5. Events 與歷史 Overview 只對矛盾／改名候選按需查，不對全部股票一律兩倍請求。
   IPO endpoint 可作交叉證據，但不是所有轉換、轉板、直接上市的完整清單，不能取代
   security identity 核對。免費足夠時不因等待而直接購買升級。

## 身分與歷史分類原則（後續 adapter contract）

| 證據 | 可保留的狀態／下一步 |
| --- | --- |
| 至少 253 個所需市場日期有完整有效觀測，無具體身分矛盾 | 可使用 schema 3 明示的觀測下界；`listed_on` 仍可未知，不冒稱 IPO 日 |
| 歷史與當期唯一非空 share-class FIGI、類型一致 | 兩端身分交叉證據；不聲稱已完整驗證期間內所有公司事件 |
| 同 ticker 的類型／FIGI 改變，或 list_date 晚於既有報價 | 身分待核對；舊證券報價不得未判斷就算入目前證券歷史 |
| 已確認當期證券 list_date 在窗口內 | 真實短歷史候選；只使用該證券合法有效期間，不能把更早同名代碼資料混入 |
| 目前 ticker 前段缺價，list_date 卻更早 | 可能改名、無成交或來源不足；查 events／歷史 reference，不把 first bar 當 IPO |
| 相同 CIK、不同股別 | 保持不同股票，不因公司相同而合併 |
| events 404、空事件、缺 list_date 或缺 FIGI | 未知，保留候選／原因，不刪除、不推論從未上市 |
| 所需日期仍有未解釋缺價 | 不補零、不 forward-fill、不縮短均線或一年 RS 線窗口；依原 PR 品質 gate 處理 |

若使用「兩端身分一致＋完整觀測」策略，須在品質紀錄明示其證據範圍，而不是宣稱
每個中間日期都有 security-master 快照。相反地，資料商目前 Overview 回傳有矛盾時，
不能只因 bar 連續就忽略。需要改名串接時，先確定事件區間、股別、同日重複與拆股
基準；名稱相似、CIK 相同或價格接近都不足以自動連接。

## 有界 metadata collector 介面

新增 collector 只保存 raw Overview，不在下載時改寫 listed_on／既有候選 plan：

- `requests_for(plan)`：驗完整 raw candidate-plan hash／as-of／唯一候選，回 deterministic
  priority queue；symbol 在 path 中完整 percent-encode，檔名用 symbol SHA256。
- `collect(destination, plan, key, max_new=...)`：使用原 US root 的 `.lock` 與 rate；
  metadata 有自己的 identity／manifest，原始 `identity.json`／`manifest.json` 不變。
- 200 回應須匹配 requested ticker；類型變化保留 raw 證據供後續核對，不能靜默換母體。
  `list_date` 可未知；有值則須為有效日期且不晚於 as-of。404 留下經驗證的未知證據。
- checkpoint 是新請求數，不是股票覆蓋數；既有 cache 必須先核對 URL／hash／私有權限。
  `metadata_acquisition_complete` 永遠仍是 `full_market_verified=false`，不能表示已寄送。
- `--wait-for-raw` 可先等待原 root lock，再讀取完整 candidate-plan；原 raw 工作若失敗，
  不得將其不完整 cache 標為 metadata 的完整來源。

此文件不是新增「所有股票先查完近 20 小時 metadata 才算得出 PR」的硬性產品需求。
它保留便宜交叉核對、必要的矛盾處理與後台完整化三種可獨立推進的工作。
