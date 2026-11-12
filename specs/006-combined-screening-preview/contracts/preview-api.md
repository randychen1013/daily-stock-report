# Preview API

`preview(snapshot:Snapshot,*,swing_rules:Mapping[str,SwingRule]|None=None,lows:Mapping[str,Mapping[str,tuple[LowBar,...]]]|None=None)->dict`

只接受已解析Snapshot；swing_rules每市場至多一規則；未知市場、非法mapping／規則拋SwingConfigurationError。未啟用市場不需要Low；啟用但缺Low由核心記source_incomplete。
結果包含base_report及low_comparisons，保留原排名／條件原因；最終market列swing_enabled、status、matched_symbols、unresolved_symbols、securities。逐股base_matches、swing_matches、matches；關閉低點時swing_matches=null並以base_matches為最終結果。
全為JSON-ready，輸入不被修改；無來源連線或策略寫入。preview_version=1，rule_versions分RS與swing規則。錯誤與當前核心相同。
