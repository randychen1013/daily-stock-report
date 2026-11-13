# Verification calculation API v1

module daily_stock_report.verification，inputs為經parse_snapshot/load_snapshot驗證的Market／Snapshot，不讀env/network/DB。

- moving_average_columns(market,symbol)->MovingAverageColumns(sma50:Fraction|None,sma150,sma200,above_50_150:bool|None,above_50_200,above_150_200,reason_codes:tuple)。單項H>=n且最後n市場日期有bar才算；MA pair任一None=>None，tieFalse。reasons sorted：insufficient_sma{n}_history／missing_sma{n}_price。
- rs_line_history(market,symbol)->RsLineHistory(ever_new_high:bool|None,latest_confirmed_date:date|None,checked_sessions:int,requested_sessions:int,window_complete:bool,reason_codes:tuple)。requested固定63。每anchor窗口含該日252dates；必須已到個股與benchmark有效上市／觀測開始且兩者每個市場日期有close。strict > past251最大ratio。yes witness=>True evenotherunknown；全部63valid且無yes=>False；elseNone。latest只validwitness，checked只validanchors。reasons sorted：missing_benchmark／insufficient_rs_line_history／missing_rs_line_price，無原因emptytuple。
- build_verification_export(snapshot)->VerificationExport(snapshot_id,is_demo,schema_version,price_basis,cutoff,scope,markets)。scope always declared_snapshot_universe。markets sorted TW/US，每VerificationMarket(market,as_of,benchmark,universe_id,universe_version,ranking_status,stock_count,ranked_count,rows)。rows sorted symbol，全eligible common_stock/reit/adr不刪；etf/index只當benchmark不入rows／PR。每VerificationSecurity(symbol,close,moving_averages,score:ScoreResult,pr:int|None,ranking_status,rs_line)。reuseScoreResult forhistory／periods／weights／raw／reason。
- verification_to_dict(export)->plainJSON-ready dict。rootkeys以上metadata，cutoffISO；markets以上header／rows。row keys symbol,close,sma50,sma150,sma200,sma50_gt150,sma50_gt200,sma150_gt200,ma_reason_codes,pr,pr_status,score_status,history_sessions,short_history,pr_periods,pr_weights,pr_raw,rs_line_new_high_3m,rs_line_latest_confirmed_high_date,rs_line_checked_sessions,rs_line_requested_sessions,rs_line_window_complete,rs_line_reason_codes。價格與raw用finite float或None，flags bool/None，exactweights用[{period,numerator,denominator}]，日期ISO/None；short_history history<253。

ranking_status table：blocked_incomplete若任一eligible score source_incomplete，否則ranked若raw>=2個，否則insufficient_population。Row ranking_status：blocked市場全部blocked_incomplete；非computed依score_status；computed用table status。PR仍用rank_scores既有12位排序／midrank。filters不影響驗證全部欄位，尤其不依原門檻／100檔刪列。

不提供full_ready／send函式；scope／is_demo／pricebasis不能消失。純算出列不證明provider母體／歷史／調整或授權。基準None=>rs_history未知checked0，不影響PR／MA。mutation-free／frozen DTO。新資料列metadata由來源join，不在此造公司名稱／交易所。

ranked_count只算pr實際非None列數，blocked_incomplete／只有一個raw可算時均0，不是raw可算的scoreable數。

## 美股原始取得 API

module market_data.us_verification_fetch，與純計算模組分開。us_sessions(as_of:date,count:int=314)->tuple[date,...]，僅支援已核對2025-08-01至2026-12-31範圍，截止須為交易日，拒絕不足窗口；2026-11-12的314日始於2025-08-15。next_ticker_url(str|None)->str|None只接受官方Massive／舊Polygon HTTPS ticker分頁，回傳固定Massive域名且拒絕credential query、不明參數、userinfo／fragment／port／跨path。validate_daily(payload,session)->int核對envelope、調整旗標、唯一代碼、NY日期、非負有限close與QQQ；0只允許原始保存，不能因此稱可算價格。validate_tickers(payload)->int核對完整page的非空rows與唯一ticker；這不代表股票類型已分類。

acquire(destination,as_of,key,...)只保存公開行情／原始分類與來源指紋，key僅送可信域名header；resume不改寫不符身分或指紋的檔案。完成狀態名是raw_acquisition_complete，不是full_market_verified或Gmail已送。新增下載不改純計算及現有產品API。

共用IO移至market_data.acquisition_io：RawClient(destination,key,transport=None,sleep=...,clock=...,provider=...)、cache_response、load_private、save_private_json、strict_json。provider固定Massive／Fugle／匿名FinMind三者，origin／header／12.5或1.1秒速率綁定；FinMind拒絕任何key，避免錯送。ProviderHTTPError僅公開status_code，不帶上游URL／body／reason。caller負責私有目錄與job lock；原US aliases／cache格式與續傳相容，仍不得同時啟動多個同來源工作繞過帳號額度。

台股原始收集module market_data.tw_verification_fetch：requests_for(plan,mode)、validate_payload(payload,request,mode)、collect(destination,plan,mode,key,...max_new=None)。plan須通過自身SHA256、唯一代碼／日期與當期上市日檢查；mode prices只取Fugle adjusted=false，每段最多300日；mode dividends只取匿名FinMind TaiwanStockDividend，自2005-05-01完整record-date歷史、沒有end_date，真正除權息日留待轉換核對。prices的404保存為未驗價格的absence evidence、仍保留該候選股票；不得當新股或直接移出排名母體。raw_acquisition_complete永遠full_market_verified=false。max_new是新的cache請求數預算，可建立checkpoint後以相同命令無此預算續傳，不是整體完成。
