# 025技術計畫

新增獨立verification.py純計算，不改現有strategy_config／SMA整體condition／當日RS線／設定資料庫。採immutable DTO，Market／Snapshot須由既有loader驗證；重用公開score_security與rank_scores（不得跨模組引用私有_screen_market）。所有eligible common_stock/reit/adr照既定母體保留，etf/index排除於股票列；名稱／板別等provider metadata由後續來源join，不猜測。

moving_average_columns每條MA各自驗含當日完整窗口，exact Fraction算值與strict比較，缺歷史或bar回None及獨立reason。不對照浮點顯示值，不依賴原filter.sma_enabled。

rs_line_history掃最近63個市場anchors；每個anchor需當天及前251日的個股／benchmark完整有效值。已知IPO／觀測起點早於window才可算，不能縮year窗口。至少一個valid突破=>True；63個完整全無突破=>False；其他None。最近可確認date只取valid突破最大日。checked_sessions／window_complete另揭露未可判斷區間。314市場日期可完整掃63×252；不是252日報酬253個close的規則，兩者勿混。

PR一次先以全部eligible score建立市場池，任一應有required price漏掉，該市場所有PR blocked_incomplete；不足歷史仍保留無PR，不把缺漏當新股。MA／RS線額外較長窗口缺漏不偷偷改PR窗口或母體。不同市場獨立。

build_verification_export(snapshot)回root來源／is_demo／price_basis／cutoff／固定declared_snapshot_universe scope及兩市場表，永不自行標all_market。verification_to_dict顯式序列化（numbers／bool／None、日期ISO、periods及exact weights），用作未來Excel來源，不把JSON成功當全市場或已寄信。

本單位完成條件：先RED新tests、實作／邊界／舊回歸／build、文檔／Git。完整XLSX與寄送只在真實來源、母體／價格口徑對帳完成後做；不交付假資料附件。暫缺來源不影響純計算實作。沒有新provider dependencies／訂閱／購買／送信。

## 附件工具準備子單位

最近quota primary43%used／weekly82%used，足夠有界renderer準備與驗證，未動reset。Spreadsheets技能與bundledartifact-tool API已讀，使用loader提供Node/libs；scripts/verification-workbook內node_modules只是忽略的本機symlink，不是app依賴。render.mjs從純export JSON生成兩個filterable Excel Table，標示demo／declared scope，僅測試檔不寄送。model.mjs負責typed values／null與中文欄位、安全literalstrings、唯一symbol與count核對，不重算PR／MA（來源是已算快照）。用Node tests驗model，artifact-tool export/render並以ZIP XML驗table autoFilter／freeze／rowcount。受完整來源未齊影響，實際user全量附件與Gmail仍未交付，不勾T006/T007。

## 真實來源接通與美股續傳子單位

本人提供的臨時key已私存，未入Git；6個Fugle／Massive免費讀取均200。新增market_data/us_verification_fetch.py，固定官方HTTPS、header認證、拒絕HTTP重新導向、白名單分頁來源並正規回Massive域名、每次12.5秒以上、有限重試與不可隱藏的失敗。按日與交易所分頁分檔，resume必須核對請求身分及SHA256；單一程序鎖、私有檔案、沒有金鑰／上游錯誤體輸出。原始取得不代表普通股分類、上市日、改名映射或價格／PR已可驗收。

交易日僅支援2025-08-01至2026-12-31的已查核NYSE假日表，保留提早收盤日為交易日；本次截止2026-11-12取最後314日。此有界日曆不宣稱通用交易日服務。public helpers us_sessions／next_ticker_url／validate_daily／validate_tickers先RED，再實作與回歸；下載原始資料放忽略目錄，完整報告仍受T006其餘驗證與T007限制。開始本單位額度primary15%used／weekly90%used，預估足夠完成有界下載工具、測試、Git與啟動續傳；較長限速等待不當成資料已取得。
