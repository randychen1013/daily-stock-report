# 跨 Agent 詳細對話紀錄（Multi-Agent Conversation Log）

> 所有在本專案協作的 AI Agent（Codex、Antigravity 等）依 [AGENTS.md](../AGENTS.md) 規範，皆須於本檔**最上方**持續記錄實質對話內容、需求討論、技術評估、使用者拍板與操作結論（最新階段置頂，嚴禁寫入密碼、API key、token、個人帳號憑證或敏感私密欄位）。
> 系統狀態與實測數據看板請見 [development-handoff.md](development-handoff.md)。

---

## 2026-11-15 ～ 2026-11-16（Asia/Taipei）｜Agent：`Antigravity`

- **主題**：看盤網站使用疑難排除 → 台股全興櫃＋ETF 與美股元大複委託全資產混排 PR → 跨 Agent 交接與對話紀錄機制建立
- **相關提交（`main`）**：`8b69f61`（docs/specs）、`723e214`（feat/tests）、`c2b7aaf`（relay handoff 機制）、本次對話紀錄與規範補齊 commit

### 1. 看盤網站帳號與操作諮詢（前段問答）
- **使用者提問歷程**：
  1. `我忘記密碼怎麼辦`
  2. `我建立看盤網站的使用者密碼`
  3. `登入太過頻繁 無法登入`
  4. `要怎麼啟動網頁？`
  5. `目前這個可以部署在網路上，然後讓我在公司用手機看嗎？`
- **備註（紀錄完整性說明）**：上述 1–5 題發生於本次對話上下文壓縮前，本檔不憑記憶補填當時未留存於現有工具輸出之具體指令字串；相關帳號密碼皆屬機敏資訊，嚴禁寫入文件或 Git。第 5 題延伸之公司手機遠端存取／外部部署需求列為後續待辦。

### 2. 台微體（`7924`）缺漏查核（唯讀調查）
- **使用者提問**：`為什麼沒有台微體 7924 幫我確認就好不要動程式`
- **關鍵查核結論**：
  - `tpex_esb_companies.json` 收錄 373 檔現役興櫃公司（含 `7924`，上市日 `2026-06-26`；而舊版 `stock-info.json` 含已轉板／下市舊興櫃共 573 筆，故應以 `tpex_esb_companies.json` 為現役興櫃名單權威）。
  - `7924` 在 `2026-06-26` 至基準日間共 95 個台股交易日，Fugle 快取實得 94 根日 K（獨缺 `2026-10-19` 停牌／無成交日）。依專案嚴格不造假原則，缺日保留 `None`，故先前僅做瀏覽補充且 `eff_pr` 為 `None`。

### 3. 全納排擴充與「混入 PR 分母」評估與拍板
- **使用者提問與拍板**：
  - `如果要包含興櫃 會要改很多嗎 美股也要類似的 只要元大投資先生複委托能買到我就要鈉入 幫我評估`
  - `全部都要 而且要混入分母`
  - `幫我選` → 採納方案 B（先於沙盒內完成實作、TDD 與單元／整合測試，再請求授權補抓外部資料與 Git commit）。
- **確認定案的口徑與規則**：
  1. **台股（`TW`）**：納入全部現役興櫃（`tpex_esb_companies.json`，373 檔）＋ 台股上市櫃 ETF（364 檔），排除 `IX0001` 加權指數；全部納入主 PR 排名分母與族群強勢計算。
  2. **美股（`US`）**：涵蓋元大投資先生複委託 5 大交易所（`XNAS`、`XNYS`、`XASE`、`ARCX`、`BATS`）可買類型 `CS`、`ADRC`、`OS`、`ETF`、`ETV`、`ETS`、`ETN`、`FUND`、`SP`、`PFD`；排除 `WARRANT`、`UNIT`、`RIGHT` 與美股 OTC；並依法規排除非專業投資人受限之 **>2 倍正向槓桿**與 **>1 倍反向** ETF/ETN/ETV（保留 `QLD`/`UVXY`/`TSL` 等 `<=2x` 正向、`SH`/`PSQ`/`AAPD` 等 `<=1x` 反向，以及超短債 ETF `DLUX`/`FUSD`/`DUSB`/`AMUN`/`ZMUN` 等，避免誤擋 `Ultrashort` 債券基金名）。
  3. **雙 PR 並列設計**：主 PR（`pr`/`sample_pr`/`eff_pr`、`strong_match`、族群強弱、`daily-summary.json`、`.xlsx` 主 PR 欄與看盤清單）皆採用**全納排混排分母**；同時額外計算並保留 **`純個股 PR（對照）`**（`equity_pr`/`equity_sample_pr`/`equity_eff_pr`，僅計 `common_stock`/`adr`/`reit`/`stock`）於 `.xlsx` 末欄、SQLite bundle 與網頁篩選器／詳情對照顯示。
- **實作、實盤補抓與驗證結果**：
  - 已更新規格（`8b69f61`）與實作（`723e214`）。
  - 已補抓美股 `ARCX`（3 頁）與 `BATS`（2 頁）metadata（共載入 6,518 檔美股非個股／特殊商品）與台股剩餘 372 檔興櫃 Fugle K 線（共 737 檔目標、1,476 / 1,476 次請求 `complete`）。
  - 重建 `2026-11-13` 實盤 bundle（366.1 MB）與 `.xlsx`：台股 `2,723` 檔（混排樣本 PR `2,094`、純股 `1,580`、興櫃 `373` 檔中 `209` 檔可算 PR、`7924` 因缺日仍為 `None`）；美股 `12,197` 檔（混排樣本 PR `10,182`、純股 `4,711`，確認排除 `TQQQ`/`SQQQ`/`BNKU`/`HYGD`/`NVDS`/`PST`/`QID` 等）。
  - 驗證結果：`.venv/bin/pytest -q` **2,351 passed**；`.local-tools/node-v24.22.3/bin/node --test tests/chart_model.test.mjs` **18 passed**；`scripts/smoke_web.py` 因沙盒無法綁定本地 TCP port 未完成實機 HTTP 啟動驗證。

### 4. 跨 Agent 接力交接與對話留存機制建立
- **使用者需求歷程**：
  - `我接下來要交接給codex 怎麼做？ 你在專案資料夾寫一個備忘嗎 還是有其他建議？`
  - `另外這個專案需要多個agent接力開發 我覺得你做完一個階段都要讓另外一個agent知道 該怎麼做`
  - `好 建立這套機制 然後想辦法讓codex知道 我不要再對話匡跟他說`
  - `然後你在規範裡面寫 我們的對話紀錄都要記錄上去 這樣我用codex antigravity都能詳細記錄對話`
- **確立作法與落地結果**：
  - 在 [AGENTS.md](../AGENTS.md) 最上方訂立 `Multi-agent relay handoff` 強制條款（Antigravity 與 Codex 開工皆會自動讀取）：開工前先檢視 `git status`、`git log -n 5`、置頂看板 [development-handoff.md](development-handoff.md) 及本檔 `docs/conversation-log.md` 最新段落；收尾前必更新並 commit，讓使用者切換 Agent 時不需在對話框轉述前情。
  - 並明確說明技術邊界：此機制讓 Codex 在你開始新任務時自動掌握全部前情，而不需在對話框重複說明；但 Antigravity 不會、也不能直接私自往已開啟的 Codex 桌面視窗寫入聊天內容。
- **待續事項**：
  1. 本機實機啟動看盤網站＆跑 `scripts/smoke_web.py`／瀏覽器手機版操作驗收。
  2. 公司用手機瀏覽之外網安全部署規劃。
  3. 評估是否需進一步追查 `blocked_incomplete` 缺日／停牌／台股股務調整以解鎖正式全市場 PR，或維持現狀寄發／發布日報。
