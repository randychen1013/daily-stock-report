# TrendSpider：第二輪需求覆蓋查核

日期：2026-11-12。官方文件與公開範例查核；沒有登入、註冊、購買或設定任何私人掃描／通知。結論範圍是本專案需求，不外推成平台不適合所有使用者。

## 新找到的可用能力

- **手機確實有掃描功能。** 官方 2021-11-18 更新列出從 iOS／Android 執行 scanner、查看條件、重新整理、使用共享 scanner。這修正「companion 只是看圖」的可能誤解；原文未證明手機能完整編寫本案自訂指標或修改兩個歷史日期。[官方手機掃描更新](https://trendspider.com/blog/software-update-scanning-automated-t-a-more-on-mobile-app/)
- **有排程結果的分享與 API 路徑證據。** 官方 2024-05-09 文章描述每天寄結果，也提供瀏覽頁、embed 及 API 連結；所以不能說它沒有任何結果匯出路線。[排程與 API 公告](https://trendspider.com/blog/automate-your-discovery-time-with-scheduled-scanning/)
- 從上述官方文章開啟的公開範例，確實呈現掃描名稱、股票清單、執行日期及 JSON 端點。顯示日期為 2026-10-30，不據此證明目前每日作業仍準時執行。工具可讀該 JSON URL 的 `application/json` 類型，但本輪沒有檢查完整 payload 或對使用者帳號做端到端驗證。[官方連出的公開範例](https://charts.trendspider.com/scheduled_scans/view/sub-fdfc24c43d4975b86c0c4d210f57a8)
- **已有可指定人員的 scanner 分享。** 官方文件列出特定 Email 成員分享及來源更新跟隨；不能把它描述為毫無多人共享能力。是否完整滿足所有使用者互讀設定與每日歷史清單、私人目的地及修改權限，仍待實際權限驗收。[Scanner 分享與排程](https://help.trendspider.com/kb/scanner/market-scanner)

## 仍然影響直接採用的限制

| 本案門檻 | 查核與判斷 | 證據層級 |
| --- | --- | --- |
| 台股上市／上櫃與美股都能篩選 | 官方股票來源列美國市場，未確認台股原生母體；不將所有 OTC 誤解成台灣上櫃 | 官方描述＋台股未知 |
| 用自備台股資料補足 scanner | Custom Symbols 官方限制明列不能掃描自訂標的；有匯入資料功能不等於能把台股母體交給 scanner | 明確限制 |
| 用一般 API 取得匯入資料 | Custom Symbols API 可上傳／刪除，但文件說不能用它讀取該資料。這與排程結果 JSON 是不同介面，不概括成完全沒有 API | 明確限制 |
| 自選兩個歷史低點及個股偏移 | 自訂 JavaScript 指標可作開發基礎；未找到這套完整語意是可直接勾選的原生規則 | 需客製及驗證 |
| 每日所需資料完整後盡快交付 | 可設定掃描時間，官方說沒有符合標的也寄信；各市場行事曆、資料到齊及延遲仍需驗收；使用者已取消一小時硬性期限 | 部分原生 |
| Notion／Gmail／LINE 同份清單 | Email 原生；結果輸出入口提供整合可能，Notion／LINE 仍須外部程式及相應帳號授權 | 原生＋需客製 |

資料與限制來源：[市場資料來源](https://help.trendspider.com/kb/data-feeds/market-data-sources)、[Custom Symbols 與 API 限制](https://help.trendspider.com/kb/data-feeds/uploading-custom-data-to-trendspider)。自訂指標來源：[JavaScript 指標](https://help.trendspider.com/kb/indicators/custom-indicators-js-scripting)。

Custom Symbols 不能掃描，不表示平台任何自訂指標都不能引用外部數列；兩件事不同。但若要另建台股母體、映射與掃描服務，就已經是客製開發，不能算單靠訂閱直接覆蓋。

## 採用判斷

**不列為本案台美股完整產品的首選。** 它是較有力的美股篩選、分享及 Email 工具，已有輸出介面線索，部分需求可直接重用；但台股母體未證實，且匯入自訂標的不能進 scanner，足以使「買一套就完整涵蓋台美股」無法成立。

若使用者日後改為只驗證美股，它值得重新比較；若保留台股，不能用匯入功能替代缺少的台股掃描證據。即使搭配外部串接，仍需實作與驗證特殊規則、手機設定、三管道交付及成員資料邊界。
