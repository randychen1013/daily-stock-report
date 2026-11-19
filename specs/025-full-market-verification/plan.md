# 025 技術計畫

以獨立純計算模組 `verification.py` 產出全市場驗證列（重用 `rs.py` 公開 `score_security` 與 `rank_scores`，採不可變 DTO 與精確 `Fraction` 運算）：

- `moving_average_columns` 各自獨立檢查 50/150/200 日完整視窗與嚴格大於比較，不對照顯示捨入值。
- `rs_line_history` 掃描近 63 個市場交易日之 252 日視窗（完整覆蓋需 314 日），保留存在性證據（任一有效創高即 `True`，全 63 日有效且無創高才 `False`，否則 `None`）。
- PR 採全納排商品混排為主分母（僅排除 `index`），並同步計算純個股對照 PR（`PURE_EQUITY_KINDS`）；任一有效標的缺必要價時阻擋正式全市場 PR，另以 `sample_rankings` 提供標記樣本 PR。
- `.xlsx` 活頁簿由 Python 原生 `workbook_xlsx.py`（`openpyxl`）直接輸出，搭配獨立安全投遞模組（Gmail／Telegram／可選通道）。
