# Chart interfaces

`demo_candles(snapshot)`僅is_demo；`build_research_candle_input(directory,market)`驗證原始OHLC及provenance。
`load_chart_source()`只demo或DEBUG本機研究；`chart_payload(source,market,symbol=None,benchmark=None)`回傳最近1000 session的JSON-ready資料，沒有填價。
GET /charts/TW/或US/，query symbol／benchmark，僅選目前來源內標的；GET /charts/<market>/data/同選擇，可帶source_id檢查頁面載入時來源。
登入保護，讀取無策略寫入。未知選擇400、來源更新409、來源不可用503；匿名沿用登入中介層轉登入頁。價格字串，時區／截止沿用Snapshot，所有資料仍標示示範或研究範圍。
chart-model.mjs純alignSeries／makeViewport／pan／zoom／indexAt／visibleEntries，Node builtin test runner。chart.mjs只同源fetch，textContent讀值、兩pane同一frame，不執行任意程式。
