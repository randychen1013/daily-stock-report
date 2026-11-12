# EGM readiness 檢視

日期2026-11-12。一名無歷史上下文的Goldfish代理，依EGM implementation_readiness角色做**單次實作準備檢視**；不是完整五階段協定或review-loop，沒有宣稱多輪零缺失。
實際閱讀角色：`/Users/randychen/.codex/plugins/cache/egm/egm/0.1.1/agents/implementation_readiness.md`；未另讀EGM標準模板。輸入含spec、plan、research、data-model、contracts、quickstart、專案constitution及相關核心程式。

## Finding

- **Major**：US日曆若僅採QQQ，QQQ漏最新一日而股票有資料時，匯入器可能整份拒絕或把as_of往前移；與只阻擋受影響市場不一致。
- **修正**：研究US日曆改為固定五份US回應日期聯集；缺失QQQ價格仍保持缺失，交由核心gate阻擋US排名，TW獨立完成。共同漏日依然無法獨立驗證，保留警語。
- **驗證**：`test_missing_qqq_final_row_blocks_only_us_market_instead_of_redefining_calendar`情境已加入tests/test_market_import.py；QQQ最後列刪除後US blocked_incomplete、TW complete。相關測試及全回歸通過。

其餘未報Blocker／Major；這不等於正式價格、授權或全市場已驗證。
