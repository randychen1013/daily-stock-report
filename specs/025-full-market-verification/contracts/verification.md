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

## 原始證據稽核與觀測窗口

market_data.us_metadata_fetch提供requests_for(plan)、validate_payload(payload,request)、collect(destination,plan,key,max_new=None,...)。完整raw source plan／hash／identity固定後，對全部候選按無報價→缺價→其餘排序，只取官方Overview，symbol percent-encode、檔名SHA256。與原USjob共用同root .lock／rate.json，原identity／manifest不改；metadata另有自己的identity／manifest，404保留私有unknown proof且可續傳。類型矛盾保留原始證據、list_date可未知，不能當下載錯誤直接刪股。--wait-for-raw持原鎖後由實際cache重建plan再執行，建議正式用此入口；--plan僅核對傳入self-hash與原job identity，不重建raw內容。metadata_acquisition_complete仍full_market_verified=false，不處理改名接價或投遞。

acquisition_io.read_cached_response(path,expected_url,validator)->(payload,provenance)為離線唯讀入口，核對私有檔案、原始base64／SHA256、預期URL與有時區retrieved_at，不讀key／網路或寫檔。provenance固定request_url／sha256／retrieved_at；caller另驗provider payload與來源範圍。

market_data.us_verification_adapter提供CachedSource(payload,provenance)、build_us_source_plan(identity,ticker_types,reference_pages,daily_payloads)、load_us_source_plan(destination)。保留CS／ADRC普通股候選與其他類型排除理由，核對三交易所、分頁鏈、跨頁唯一、型別字典。分開未取得交易日、已取得日個別缺價／零價；needs_gap_review僅表示後者，不宣稱上市日已驗。listed_on保持None，首次報價不能當IPO。CS可能含REIT而不另分標。輸出source_evidence與plan_sha256、full_market_verified=false；完整原始資料仍不等於完整排名可寄。

market_data.tw_source_audit提供build_tw_source_audit(plan,price_payloads,dividend_payloads,absent_prices=())、load_tw_source_audit(plan_path,prices_directory,dividends_directory)。保留每一候選／原掛牌日；分辨pending、404、零價、應有交易日缺價，原價不補值。股利依真正cash／stock ex-date過濾，record-date可以晚於as-of；stock_distribution_amount仍是來源金額，不除以假設面額10。重疊事件保留並標示unresolved。reference_changes只比相鄰有效市場日的前收與close-change，不當成精確factor；沒有差異也不證明完整股務資料。掛牌日期標示source_venue_admission_not_verified_ipo，轉板不得直接當新股。loader驗collection identity與來源指紋，始終capital_actions_unverified／full_market_verified=false。

snapshot schema3（OBSERVED_SCHEMA）沿用schema2的history_start欄位，但價格必須為split-adjusted-price-v1。可保留真正早於所截日曆的上市日，或未知上市日；這兩種情況需明示至少253個市場日期的觀測下限，不能捏造IPO。缺bars仍交給既有source_incomplete／整池PR阻擋，不放寬品質要求；已驗的近期真正IPO仍採部分期間。schema1／2行為不變，screen輸出保留3的history_start與下限標記。此parser不認證全市場或授權；既有notification parser仍拒絕3，025獨立附件不走該舊入口。

## 精確股本調整計算器

台股轉板補史module market_data.tw_history_supplement：build_supplement_plan(v1plan)->獨立v2plan或None（沒有近期掛牌候選）。保留真實source listed_on不改，另加history_query_from=calendar0與parent_plan_sha256；v2僅price，所有近期掛牌候選均選入、每段最多300日。requests_for既有v1行為不變，新v2從calendar0查，不能由query start推IPO。

collect_after_primary(destination,supplement_plan,primary_plan,primary_directory,key,*,collector=collect,sleep=...,wait=True)於原始鎖等待、核對私有身分／完整狀態／精確plan衍生，保留1.1秒跨job間隔，再持有原鎖執行獨立補史collector。原job失敗或未完整即停止，不發新請求；不同目錄、指紋與自己的lock／cache保留續傳。此依序工作只協調這組primary／supplement，不宣稱帳號全域排程器或跨休眠自動復原。CLI使用相同public API，只印安全metadata。補史完成後還需合併重疊bar、IPO／轉板核對，不能直接沿用原raw audit對上市日的下界限制。

market_data.capital_adjustment.Action(symbol,effective_date,kind,old_shares=1,new_shares=1) immutable；份額只接受正int／Fraction，factor=old/new。kind限split／reverse_split／par_value_change／stock_dividend／ordinary_cash_dividend；現金股利必須1:1且不調整。apply_adjustments(raw,actions,as_of)->新date→Fraction mapping，僅對effective_date之前bars乘精確factor，保留缺口、不改輸入、未來事件不套。重複同(symbol,date,kind,ratio)只套一次；同日不同股本類型或衝突ratio拒絕，須上游先核對。不同來源對同一面額變更須先正規化同kind。禁止從roundedreference、現行面額或股利金額猜股份比例；現金減資、現增權利、分割減資尚未定義，直接拒絕。calculator不認證事件完整性與來源正確性。
