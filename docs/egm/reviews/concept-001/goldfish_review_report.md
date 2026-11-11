# Goldfish Review Report

- **Author:** Codex（需求整理與審查彙整）
- **Date:** 2026-11-11
- **Mode:** BRAINSTORM；本輪審查概念與日用行為，未套用 feature-spec 或其他未提供的 document standard。
- **Target:** [working-hypothesis.md](../../working-hypothesis.md)，全文第 1–101 行。
- **閱讀基線：**本輪 reviewers 讀取審查前 `f9e8998` 的工作假設與需求摘要內容；root 確認七位完成後才更新審查狀態文字，工作假設提案正文與引用行號未變。

## Reviewer Status

| Reviewer | 本輪面向 | 狀態 | 原始結果 |
| --- | --- | --- | --- |
| egm-design | 資料、成本與故障範圍 | completed | [原始報告](egm-design.md) |
| egm-codebase-details | 營運可觀測與除錯 | completed | [原始報告](egm-codebase-details.md) |
| egm-zoom-out | 最小交付與日用意義 | completed | [原始報告](egm-zoom-out.md) |
| egm-comprehension | 預覽與操作可理解性 | completed | [原始報告](egm-comprehension.md) |
| egm-implementation-readiness | 版本相容與安全回復 | completed | [原始報告](egm-implementation-readiness.md) |
| egm-structural | 長期耦合與維護 | completed | [原始報告](egm-structural.md) |
| egm-inventive-catalyst | 行為分解與矛盾處理 | completed | [原始報告](egm-inventive-catalyst.md) |

七位均實際完成並回傳 persona、target 與指定 reading list 的完整閱讀回條，沒有失敗、重試或 not run lens。依全團隊四個 slot 限制，最多同時執行兩位 reviewers；最後依空位派送 inventive-catalyst。

所有 reviewers 皆以 `fork_turns: "none"` 獨立派送，未取得主對話、記憶或其他 reviewer 結論；宿主是否完全排除 AGENTS.md 指令未經獨立測試。root 另以 native agent 狀態核對實際完成。

## Scope, Evidence and Normalization

審查只完成概念閱讀；程式、測試、行情、外部研究、費率與容量驗證均未執行。codebase-details／zoom-out 另唯讀檢視檔案清單，未檢視 `temp.ipynb`，故不能聲稱已完整盤點可重用程式。

七位均完整閱讀以下五份專案文件，基底為 `/Users/randychen/randy_project/daily_stock_report/`：

- `docs/egm/working-hypothesis.md`
- `docs/requirements-summary.md`
- `docs/natural-language-examples.md`
- `.specify/memory/constitution.md`
- `初步專案想法.md`

各 reviewer 實際 persona 路徑均列於其原始報告，來自已確認的 `/Users/randychen/.codex/plugins/cache/egm/egm/0.1.1/agents/`，不是專案內同名檔案。彙整者另完整閱讀 `agents/synthesizer.md`、`docs/codex.md`、`docs/harnesses.md`、`skills/egm-brainstorm/SKILL.md`、五份專案文件及七份原始結果；並核對七個 persona 的實際路徑與 frontmatter。

**確認狀態校正：**部分原始報告將「啟用後每日執行」簡寫為已確認。已確認的是整體產品每日輸出與自然語言先預覽供確認；草稿保存／啟用細節仍是提案，不能推論每個歷史 NL 查詢都應每日啟用。原始文字保留，以下採校正後範圍。

重複發現按「同一產品決策或失敗模式」合併，不依提及人數投票決定需求。既已列為未決的事項，評估其具體阻擋階段，不重新宣告為概念文件缺陷。

去重後共 **4 組阻擋特定產品實作的決策、5 組 Major、0 組 Nit**。這些沒有阻擋起草 Spec Kit 規格；固定資料的核心驗證可先規劃。它們不表示完整日用實作已就緒，也不是否決既有市場、平台或管道。

## Prioritized Findings

### D1. 每日兩低點的選定、更新及條件組合 — Severity: Blocker（限相關日用規則）

- **Reviewer Lens:** design、zoom-out、comprehension、implementation-readiness、structural、inventive-catalyst。
- **Affected Scope:** Target 第 34–36、44、68–74、83–87 行。
- **問題：**保存實際日期後交給每日排程，尚未定義固定哪些錨點、更新哪些資料。NL 歷史比較與每日追蹤可能是不同用途；它與均線／PR 等基本條件的交集或替代關係也未決。
- **風險：**反覆重算同一歷史快照，或未經確認自動更換日期；隱藏附加條件亦會改變清單。
- **建議：**先請使用者描述每日兩低點如何選定與更新，兼顧單次歷史查詢用途。規格分開規則定義、預覽快照及每次執行截止；預覽呈現完整條件組合，不默認滾動或全條件取交集。
- **阻擋：**相關規則保存、追蹤及每日驗收；不阻擋單次歷史計算、其他已定義條件或規格撰寫。這是使用者待決行為，不是 reviewer 已選定模式。

### D2. 低點確認參數與等待期間的日報行為 — Severity: Blocker（限 swing low 日用驗收）

- **Reviewer Lens:** zoom-out、comprehension、inventive-catalyst；design 補充跨市場限制。
- **Affected Scope:** Target 第 22–30、38–46、64、83–89、95、99 行。
- **問題：**左右各 2 根、±3 交易日與最低候選均未核准；該組同市場提案需等至 D 後第 5 個交易日收盤完成窗口，等待中的每日呈現尚未選定。
- **風險：**正常 pending 被當作零檔或故障；為準時交付而採未確認資料，或將舊清單看成今天的新結果。
- **建議：**以候選出現、低點確認、窗口完成的日期情境驗收。分開每日作業執行狀態與每條條件成熟狀態；每日仍照常執行，不能推論日報停發。等待時提供哪些內容仍待使用者決定。
- **阻擋：**該策略與其通知行為定案，不阻擋帳號、固定資料核心或規格起草；窗口重疊、平底與同價亦須在對應規格收斂。

### D3. 資料覆蓋、使用權與總預算 — Severity: Blocker（限正式行情與完整日用）

- **Reviewer Lens:** design、zoom-out。
- **Affected Scope:** Target 第 46、68、97–99 行。
- **問題：**台股上市／上櫃、美股、自選基準及各公式能否以一致且可使用的歷史資料完成，尚未驗證。人數少與輸出最多 100 檔，不能證明掃描資料或服務用量小。
- **建議：**正式整合前建立欄位、母體、歷史、價格調整、更新時限、共享／呈現用途、授權及預算的覆蓋表，再驗證代表資料；現在不替使用者選供應商或費率。
- **阻擋：**正式行情可交付承諾及完整日用驗收；固定資料的確定性核心、介面概念與 Spec 可先進行。

### D4. 各管道的授權者、接收者與部分完成行為 — Severity: Blocker（限實際外部輸出）

- **Reviewer Lens:** zoom-out、comprehension、structural；codebase-details 補充部分完成。
- **Affected Scope:** Target 第 6、55–56、72–74、93、97–99 行。
- **問題：**每人有條件且可互看，尚不等於各自授權外部帳號、訂閱朋友結果或群組接收全部清單。
- **建議：**用一份結果說清楚擁有者、誰啟用、誰授權哪個目的地、誰可停用，以及部分管道失敗時顯示與補送方式。啟用畫面顯示規則、市場與目的地；私人憑證與共享設定分開。
- **阻擋：**外部串接及跨使用者通知權限驗收；唯讀共享與獨立篩選可先做。Notion／Gmail／LINE 都保留，LINE 形式及 Notion 紀錄結構仍待確認。

### M1. 搜尋母體、可配對基準與交易日曆必須可見 — Severity: Major

- **Reviewer Lens:** design、comprehension。
- **Affected Scope:** Target 第 25、30、42、46、70–72、80–89 行。
- **問題：**「所屬市場交易日」與預覽的「覆蓋範圍」不足以明確表達股票母體及可用市場／基準組合。跨市場是否支援也尚未確認。
- **建議：**確認畫面明列市場、股票範圍、基準、實際配對日期與資料排除數。若支援跨市場，先定義中心日期映射、休市與共同可得截止；不能把 D＋5 直接套用全部組合。
- **階段：**完整篩選／預覽與跨市場配對前；不由審查者要求或取消任何跨市場組合。

### M2. 固定一次結果，逐管道投遞與重試 — Severity: Major

- **Reviewer Lens:** design、codebase-details、zoom-out、implementation-readiness、structural。
- **Affected Scope:** Target 第 44、72–74、97 行。
- **問題：**整份工作重跑可能重複寫 Notion、寄信或推播；重新計算又可能讓三管道收到不同名單。
- **建議：**一次執行產生穩定結果身分，保存所用規則及資料版本，各目的地獨立記錄投遞、去重與重試。部署重跑／回復後仍能辨認未完成項目；不需預選佇列或微服務。
- **階段：**實際通知整合，驗收部分成功、重複觸發、逾時與設定中途變更；此為落實已確認解耦原則的技術建議。

### M3. 規則語意與舊客戶端的相容政策 — Severity: Major

- **Reviewer Lens:** implementation-readiness、structural。
- **Affected Scope:** Target 第 6、44、68、70、72–74、97 行。
- **問題：**參數值不變時，公式、平底或選點規則改版也可能改變結果；舊 Android 可能看不懂新能力並提交不完整設定。
- **建議：**保存確定的運算語意版本；不相容更新採明示重新預覽／確認或其他已定義處理，不默改已啟用規則。舊端至少能讀人話摘要，後端拒絕有損覆寫，回復版本亦不得誤讀新規則。
- **階段：**第一份正式持久化設定及可分別更新的客戶端上線前；不要求概念文件立即產生完整 schema。

### M4. 從沒收到通知追到資料與規則的診斷鏈 — Severity: Major

- **Reviewer Lens:** codebase-details。
- **Affected Scope:** Target 第 38–46、59–74、93–97 行。
- **問題：**需要分辨漏跑、資料過期、正常零檔、條件 pending、計算失敗及投遞失敗；重新問模型不能還原昨天的結果。
- **建議：**以執行識別串連市場交易日、規則／能力／資料版本、資料覆蓋與最終狀態，提供有限且可行動的原因。原句與診斷保存範圍、期限及可讀者需明訂，不能因共享清單而共享全部診斷。
- **階段：**每日運作與沙盒開放前，依適用範圍落實；不預設大型監控平台或要求保存未獲授權資料。

### M5. 沙盒預覽應有可檢查的工作量邊界 — Severity: Major

- **Reviewer Lens:** design。
- **Affected Scope:** Target 第 53、64、68、70、74 行。
- **問題：**少量使用者反覆調參數仍可能重掃全母體；「檢查計算限制」尚未給出可驗收的限制行為。
- **建議：**後續技術計畫依量測訂輸入、歷史、條件複雜度、並行及個人用量限制；超限給清楚原因，重用相同行情與確定性計算，分開觀察模型、行情與運算用量。
- **階段：**互動預覽／沙盒開放前。沒有量測支持具體 QPS、token 或費用，本輪不提供數字承諾。

## Recommendations and Open Decisions

建議先確認 D1，再用示意日期確認 D2。PR 公式與排名母體、清單上限各市場或合計仍是既有未決定義，應在相應篩選規格收斂；沒有因本輪重複提及就升為已確認。

後續採 3–5 個獨立階段即可；[概念簡報](../../concepts_brief.md)提出四階段提案。固定資料工具是首個驗證增量；web／Android／台美股／三通知才涵蓋已確認的完整日用門檻，沙盒哪些能力須同時完成仍待使用者確認。

**最值得先問的單一問題：**「以這次 2026 年 7 月尾與 11 月的比較為例，你希望系統在日後每日篩選時如何選定及更新要比較的兩個大盤 swing low？」

審查成果可進入規格整理；仍須由使用者審閱簡報及確認相關產品行為。本輪沒有代替使用者核准提案，也沒有完成應用程式或真實行情驗證。
