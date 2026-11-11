Spec Kit 與 Elephant Goldfish Model 導入研究
===========================================

安裝狀態更新（2026-11-11）：已完成 Spec Kit 1.4.0 的安裝與本專案 Codex 初始化，以及 EGM 0.1.1 的安裝與啟用。詳細版本與驗證結果見[開發工具安裝紀錄](development-tools.md)。以下保留原始安裝前研究；自訂審查標準與功能流程仍待專案需求確定後建立。

查證日期：2026-11-11（Asia/Taipei）。適用情境：本機 macOS、Python 專案、使用 Codex 輔助開發。本文記錄研究與建議，尚未執行安裝或初始化；兩套工具的聯合流程尚未在此專案實測。

建議讓 Spec Kit 管理需求、設計計畫和任務，讓 Elephant Goldfish Model（EGM）提供獨立上下文的設計審查。兩套工具各自都有設計流程，因此需要先約定文件分工。以下組合是依官方擴充能力提出的整合方案，並非兩個上游共同發布的整合產品。

| 工具 | 官方用途 | 本專案建議採用的部分 |
| --- | --- | --- |
| GitHub Spec Kit | 以規格推進規劃、任務、實作和差距檢查 | 核心 SDD 流程與 `specs/` 文件 |
| Google EGM | 以 Elephant 整理上下文，用 Goldfish 新上下文代理審查設計 | `egm-review-loop` 與自訂審查標準 |

來源：[Spec Kit](https://github.com/github/spec-kit)、[EGM](https://github.com/google/elephant-goldfish-model)。導入點在開發代理、CLI 和文件；這份方案不把它們列為 Python 應用程式的執行時依賴。

1. 先準備工具環境與可回復的專案基線

   Spec Kit 要求 Python 3.11+。建議使用 Python 3.14 執行開發工具，以 `uv tool install` 建立獨立工具環境。此安裝方式不會自動升級既有的專案 `.venv`。

   先前建立的 `.venv` 為 Python 3.9.6；本輪未更動它。先前的本機檢查另找到 `/Users/randychen/miniforge3/bin/python3.14`（3.14.7）。正式導入時應另行整理 Python 版本與專案環境，並採用 3.14 分支當時最新的修補版。

   [Spec Kit 安裝需求](https://github.github.io/spec-kit/installation.html)、[uv 工具隔離與 Python 選擇](https://docs.astral.sh/uv/guides/tools/)、[uv 安裝方式](https://docs.astral.sh/uv/getting-started/installation/)。

   初始化前，先用 Git commit 或備份建立基線，尤其要保留既有的 `.agents/`、`.codex/` 和 `AGENTS.md`。這是為了能檢查產生檔案的差異；Spec Kit 核心本身不強制使用 Git。`--force` 允許在非空目錄初始化，可能取代撞名的受管理檔案。

   [既有專案導入](https://github.github.io/spec-kit/how-to/existing-projects.html)。

2. 安裝 Spec Kit，再於專案根目錄初始化

   截至查證日，官方最新 release 為 v1.4.0。此版把核心模板、命令、腳本與工作流程隨 CLI 打包，以下固定來源 tag，也固定核心初始化資產；另外安裝的 catalog 元件與間接相依套件仍有各自的版本管理。

   ```bash
   # 前提：uv 與 Codex CLI 已可執行。
   uv tool install --python 3.14 specify-cli \
     --from git+https://github.com/github/spec-kit.git@v1.4.0

   specify version

   # 先完成備份或版本控制基線，再於專案根目錄執行。
   specify init --here --force --integration codex \
     --script sh --non-interactive \
     --integration-options="--events false"

   specify check
   specify integration status
   ```

   [v1.4.0 發布](https://github.com/github/spec-kit/releases/tag/v1.4.0)、[v1.4.0 核心資產打包設定](https://github.com/github/spec-kit/blob/v1.4.0/pyproject.toml)、[安裝文件](https://github.github.io/spec-kit/installation.html)。

   最新 Codex 整合使用 `--integration codex`，技能會放到 `.agents/skills/speckit-<command>/SKILL.md`。在 Codex 聊天中以 `$speckit-specify` 等名稱呼叫；它們不是 shell 命令。舊教學中的 `--ai codex` 或 `/prompts:speckit.specify` 不適合作為這個版本的導入依據。Codex 的事件設定路徑為 `.codex/config.toml`；上述方案透過 `--integration-options="--events false"` 明確停用 Spec Kit 事件處理，先驗證手動技能流程。`--events false` 不是 `init` 的頂層選項。

   [Spec Kit 的 Codex 整合](https://github.github.io/spec-kit/integrations/codex.html)、[Runtime Events 參數](https://github.github.io/spec-kit/integrations/cli.html#runtime-events)。

3. 安裝完整 EGM 外掛

   官方目前最新標籤為 v0.1.1，仍屬早期版本。發布說明保留了「確切 release ZIP 的原生端到端驗證尚未完成」的限制，因此先用一個功能驗證，比直接作為全面自動化關卡合適。[EGM 發布資訊](https://github.com/google/elephant-goldfish-model/releases)。

   Codex CLI 的官方命令如下，安裝後開啟新的對話／session：

   ```bash
   codex plugin marketplace add google/elephant-goldfish-model
   codex plugin add egm@egm
   codex plugin list --json
   ```

   桌面版可依 EGM 官方文件開啟其[公開外掛入口](https://chatgpt.com/plugins/plugins_6aeb90f47ec88191a3c107e01d3eb357)。本輪的外掛目錄搜尋未返回 EGM，故尚未確認此帳號能從目錄直接安裝；官方列出的 CLI 路徑可作為另一個導入選項。

   要安裝整包外掛，因為技能執行時會讀取 `agents/` 與 `resources/document_standards/`。單獨複製 `skills/` 不完整。在 Codex 內從技能選擇器選取對應的 EGM 技能；不要直接套用 Claude Code 的 `/egm:` 命名方式。

   [EGM Codex 文件](https://github.com/google/elephant-goldfish-model/blob/main/docs/codex.md)、[支援環境與完整套件需求](https://github.com/google/elephant-goldfish-model/blob/main/docs/harnesses.md)、[OpenAI 外掛使用方式](https://learn.chatgpt.com/docs/plugins)、[Codex 外掛命令](https://learn.chatgpt.com/docs/developer-commands)。

4. 約定規格與審查產物的分工

   建議導入後採用下列結構。這是目標配置，並非本輪已經建立的檔案：

   ```text
   .specify/
     memory/constitution.md       # 全專案共用原則
     templates/                   # Spec Kit 管理的模板
     scripts/                     # Spec Kit 管理的腳本
   .agents/skills/
     speckit-*/SKILL.md            # Spec Kit 的 Codex 技能
   specs/<feature>/
     spec.md                      # 需求與驗收條件
     plan.md                      # 技術設計與取捨
     tasks.md                     # 實作與驗證任務
   docs/egm/
     standards/speckit-spec.md     # 自訂需求審查標準
     standards/speckit-plan.md     # 自訂計畫審查標準
     reviews/<feature>/           # EGM 的審查報告
   AGENTS.md                      # 文件路徑與協作規則
   ```

   EGM 外掛本體由 Codex 管理，不需要放入應用程式原始碼。建議讓 `specs/<feature>/` 的文件承載正式需求與計畫，EGM 的報告只記錄發現、處置與決策，避免另外維護一份內容相同的正式規格。

   EGM 官方允許在使用者提示或 `AGENTS.md` 指定 `EGM artifact directory: <path>`。每次審查可指定 `docs/egm/reviews/<feature>/spec/` 或 `docs/egm/reviews/<feature>/plan/`，保留不同目標的報告，避免同名 `goldfish_review_report.md` 互相覆蓋。專案指示只放工作規則與路徑，設計理由應寫回對應規格或計畫。

   [EGM 的產物目錄與隔離界線](https://github.com/google/elephant-goldfish-model/blob/main/docs/codex.md)。

5. 以一個小功能試跑聯合流程

   先執行 `$speckit-constitution`，只記錄已經同意的專案原則。每個功能再依序執行下列步驟；尖括號內容需換成真實需求和生成的路徑。

   ```text
   $speckit-specify <描述使用者需求、範圍和可驗收結果>
   $speckit-clarify
   → 用 EGM 審查 spec.md，處理需求缺口
   $speckit-plan <指定 Python、資料來源、儲存與架構限制>
   → 用 EGM 審查 plan.md，處理技術風險
   $speckit-tasks
   $speckit-analyze
   $speckit-implement
   $speckit-converge
   ```

   依次執行並閱讀每步產物；`converge` 若發現缺口，新增任務後回到實作。日常的小修正可視變更範圍省略完整設計審查，大功能或架構改動再使用兩個 EGM 關卡。

   [Spec Kit 既有專案工作流程](https://github.github.io/spec-kit/how-to/existing-projects.html)、[EGM 工作方式與選擇性採用](https://github.com/google/elephant-goldfish-model/blob/main/docs/getting_started.md)。

6. 為 Spec Kit 文件調整 EGM 的審查標準

   建議使用 `egm-review-loop`。完整 `egm-review` 預設將需求與實作計畫視為同一份設計文件的不同區段；EGM 內建的 feature spec 標準也包含架構和替代方案。直接套用到分開的 Spec Kit 文件，可能產生不必要的補章或搬移內容要求。

   `egm-review-loop` 支援自訂標準路徑與明確的讀取清單，因此可保留 Spec Kit 的文件格式。先建立上面的兩份標準，建議內容如下：

   | 標準檔案 | 建議檢查內容 |
   | --- | --- |
   | `speckit-spec.md` | 使用者目標、範圍、需求是否可驗收、失敗和邊界情境、未決問題；技術選型留給 plan，不要求把架構塞進 spec |
   | `speckit-plan.md` | 每項需求是否有實作方向、介面和資料流、必要的替代方案與取捨、依賴、失敗處理、測試與部署方式是否與變更規模相稱；接受對 research、data model 和 contracts 等配套文件的引用，不要求重複抄入 plan |

   在 Codex 選取 `egm-review-loop` 後，可提供以下文字參數。這是技能輸入範例，不是終端機命令；自訂標準檔案必須先存在。

   ```text
   TargetFile: specs/<feature>/spec.md
   SemanticTarget: full file
   Reviewers: [design_critic, structural]
   Standards:
     design_critic: docs/egm/standards/speckit-spec.md
     structural: docs/egm/standards/speckit-spec.md
   GoldfishContext:
     - .specify/memory/constitution.md
   EGM artifact directory: docs/egm/reviews/<feature>/spec/
   ```

   審查計畫時換成：

   ```text
   TargetFile: specs/<feature>/plan.md
   SemanticTarget: full file
   Reviewers: [implementation_readiness, codebase_details]
   Standards:
     implementation_readiness: docs/egm/standards/speckit-plan.md
     codebase_details: docs/egm/standards/speckit-plan.md
   GoldfishContext:
     - .specify/memory/constitution.md
     - specs/<feature>/spec.md
     - <實際存在的 research、data model 或 contracts 文件>
     - <實際相關程式碼目錄或介面文件>
   EGM artifact directory: docs/egm/reviews/<feature>/plan/
   ```

   讀取清單只放這次審查需要且實際存在的材料。計畫審查發生在產生任務前；若要審查任務涵蓋率，可在 `$speckit-tasks` 後再跑一次，並把 `tasks.md` 加入清單。審查仍有設定確認和修正處置關卡；回報問題後由開發者決定採納、保留或調整。這些關卡是 EGM 現有流程的一部分。本文沒有修改上游技能。

   [Review Loop 的輸入與自訂路徑](https://github.com/google/elephant-goldfish-model/blob/main/skills/egm-review-loop/SKILL.md)、[完整 Review 流程](https://github.com/google/elephant-goldfish-model/blob/main/skills/egm-review/SKILL.md)、[內建 Feature Spec 標準](https://github.com/google/elephant-goldfish-model/blob/main/resources/document_standards/feature-spec-standard.md)。

7. 驗證整合是否真的可用，再擴大採用

   安裝成功與審查成功是兩回事。第一次試跑應確認：Codex 找得到兩套技能；Spec Kit 能產生一組需求、計畫和任務；EGM 能讀到 persona、自訂標準和目標文件，確實建立新的子代理，並等待每位審查者完成後產生報告。

   Goldfish 必須排除父對話歷史。官方 Codex adapter 對目前這類工具 schema 要求 `fork_turns: "none"`；沒有可建立新上下文的子代理能力時，該次 Goldfish 審查不能視為完成。這不等於作業系統或檔案隔離：專案指示、檔案系統或其他宿主設定仍可能被讀取，因此不能宣稱審查者完全沒有任何既有資訊。

   本次研究使用的 Codex session 有新上下文子代理能力，但尚未執行 EGM 的端到端驗證。多位代理與反覆審查會使用模型額度；審查報告仍須搭配實際測試和人的判斷。

   [EGM 的 Codex 驗證與已知界線](https://github.com/google/elephant-goldfish-model/blob/main/docs/codex.md)、[EGM 測試說明](https://github.com/google/elephant-goldfish-model/blob/main/TESTING.md)。

8. 維護方式與第一階段範圍

   第一階段建議只導入 Spec Kit 核心、完整 EGM 外掛、兩份審查標準，以及一個功能的手動流程。等產物分工穩定後，再決定是否加入自動事件、Spec Kit extension、EGM brainstorm／draft、既有程式碼 bootstrap 或 drift report。

   工具更新前先檢查發行說明。Spec Kit 的 CLI 更新與專案整合產物更新是不同步驟；既有專案優先走官方升級機制，不以重跑 `init --force` 當作例行升級。保留實際 CLI、外掛和整合產物版本，方便團隊重現。

   ```bash
   specify self check
   specify self upgrade --dry-run
   # 選定並核對目標版本後再執行 upgrade。
   specify integration upgrade codex
   ```

   [Spec Kit 升級文件](https://github.github.io/spec-kit/upgrade.html)。EGM 則透過所採用的外掛安裝管道維護版本；記錄 `codex plugin list --json` 回報的版本。安裝與更新可能涉及使用者層級設定，應與專案規格文件一併確認，但不把使用者快取納入版本控制。

本文實際新增的產物只有這份研究文件。Python 環境、應用程式碼、Codex 設定與兩套工具均尚未因本輪研究而變更。
