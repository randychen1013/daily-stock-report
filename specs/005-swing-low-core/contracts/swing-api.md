# 005 API

`compare_swing_lows(market:Market,lows:Mapping[str,tuple[LowBar,...]],benchmark:str,first:date,second:date,*,left:int,right:int,radius:int)->dict`

left/right1–20、radius0–20，bool拒絕；參數全部明示。日期first<second並在同Market，benchmark在該市場universe。回傳JSON-ready的日期字串、精確low分子／分母。
回傳market/as_of/benchmark/first/second/parameters、rule_version、benchmark_state、benchmark_reason_codes、benchmark_pivots、status、matched_symbols、securities。
逐股symbol/state/reason_codes/first_pivot/second_pivot/matches，符號排序；ETF/index及benchmark排除。
已確認IPO導致完整個股比較窗不可得時，該股state=excluded、reason_codes=[insufficient_listing_history]、matches=false；不阻擋市場、不改RS。日曆左側不足仍屬未定，未知IPO觀測起點不觸發此排除。
不完整狀態：insufficient_history、pending_confirmation、source_incomplete；完整拒絕：not_swing_low、benchmark_not_lower、no_swing_low、overlapping_pivots或個股後低點沒有較高。
格式錯誤拋SwingConfigurationError.code及安全訊息，來源適配錯誤沿用DataSourceError。

`build_research_low_input(directory,market)->ResearchLowInput`：先驗004的完整固定樣本，取min／Low及實際取得時間，無網路。研究母體及未知IPO限制沿用004。

`stock-report swing-research DIRECTORY --market TW|US --benchmark SYMBOL --first YYYY-MM-DD --second YYYY-MM-DD --left N --right N --radius N`

stdout研究包裝（mode／scope／price_basis／source_snapshot_id／research_warnings）與核心結果。complete退出0、incomplete退出1、格式／來源／設定錯誤stderr結構化JSON退出2；參數解析錯誤沿用argparse退出2。

目前rule_version=strict-swing-v2；v1曾將已知IPO不足也當市場未定，v2改為該股比較資格排除。舊報告保持原版本，不覆寫。
