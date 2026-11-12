開發工具安裝紀錄
================

已於 2026-11-11（Asia/Taipei）完成工具安裝。後續已建立[現行原則 v1.2.0](../.specify/memory/constitution.md)、001／002 規格，以及 [003 計畫與任務](../specs/003-offline-screening-core/plan.md)。2026-11-12先完成離線核心187項測試，後續[真實行情研究增量](../README.md)累計271項測試；來源、匯入與研究格式採獨立模組。品質腳本、build及wheel乾淨安裝驗證見[004紀錄](../specs/004-market-data-pilot/validation.md)。

後續005低點核心與新股資格修正累計344項測試通過，規則strict-swing-v2；實際真實資料及乾淨wheel證據見[005驗證](../specs/005-swing-low-core/validation.md)。

006組合預覽套件累計365項測試及乾淨wheel真實來源API驗證通過，見[006紀錄](../specs/006-combined-screening-preview/validation.md)。

007加入Django5.2.19 LTS、Axes9.0.0及pytest-django4.14.0，鎖定uv.lock；累計498測試、Django／migration／build、乾淨wheel及本機HTTP通過，見[007紀錄](../specs/007-member-settings-web/validation.md)。

| 工具 | 版本 | 安裝位置／用途 |
| --- | --- | --- |
| uv | 0.13.7 | `~/.local/bin/uv`，管理獨立工具環境 |
| Spec Kit／Specify CLI | 1.4.0 | `~/.local/bin/specify`，以 Python 3.14.7 執行 |
| Elephant Goldfish Model | 0.1.1 | Codex 使用者外掛 `egm@egm` |
| 專案 Python | 3.14.10 | `.venv/`；uv 管理的本機 runtime 在忽略的 `.local-python/` |
| pytest | 9.2.0 | 專案 dev dependency，由 uv.lock 固定 |

Spec Kit 從官方 `github/spec-kit` 的 `v1.4.0` 安裝，對應 commit `0019fa14d12f45edabc2cc3176c9168a68bd0f97`。EGM 的官方 marketplace 來源固定在 `v0.1.1`。

Spec Kit 已在本專案完成 Codex 初始化：

- `.specify/`：模板、Bash 腳本、核心工作流程、整合資訊，以及現行 constitution v1.2.0。
- `.agents/skills/`：9 個 `speckit-*` 技能。
- Spec Kit 事件處理已停用，先使用手動技能流程。

EGM 已安裝並啟用，完整套件位於 `/Users/randychen/.codex/plugins/cache/egm/egm/0.1.1`，包含 7 個技能、10 個審查角色和 5 份標準。安裝快取由 Codex 管理，不需複製到專案。

開啟新的 Codex 對話，以此專案作為工作目錄，即可載入新技能。Spec Kit 技能在聊天中以 `$speckit-specify` 等名稱呼叫；EGM 從技能選擇器選取。需求確定後再執行建立規格或審查的技能。

uv 已將 `~/.local/bin` 加到 `~/.zshenv`。新終端機可直接使用以下指令；已開啟的終端機可重新開啟後再執行。

```bash
uv --version
specify version
specify integration status
codex plugin list --json
```

安裝驗證已完成：

- `specify integration status` 回報 `OK`，預設整合為 `codex`，遺失或被修改的受管理檔案皆為 0。
- `specify check` 找到 Codex CLI，回報 Specify CLI 可使用。
- Codex 外掛清單確認 `egm@egm` 為 `installed=true`、`enabled=true`，版本 `0.1.1`。
- 已確認 EGM 的技能、角色與標準檔案完整。

安裝當次只驗證工具。後續完成首輪七個 fresh-context Goldfish 概念視角，見[審查紀錄](egm/reviews/concept-001/goldfish_review_report.md)，以及003的[單次實作準備角色審閱](../specs/003-offline-screening-core/review.md)，未冒稱完整 review loop。現已實作離線核心，仍未驗證真實行情／App／外部通知。新 `.venv` 為 Python3.14.10，原3.9.6環境完整更名保留於忽略的 `.venv-python39-backup-20261112/`；Spec Kit CLI 仍使用自己的Python3.14.7工具環境。

初始化前的原始文件與 Notebook 備份保留在 `/tmp/daily-stock-report-before-spec-kit-amq2omzy/project-baseline.tar.gz`，未包含 `.venv`。此暫存備份不保證長期保留。

兩套工具的後續協作方案與審查提示範例見[導入研究](development-tooling-research.md)。

Git 協作已於 2026-11-11 建立基線：`main` 保存初始工具與需求文件，持續需求釐清使用 `docs/project-discovery`。使用者已授權由 coding agent 管理分支、提交、合併與回復，每次明顯進展均應提交。詳細規則見 [AGENTS.md](../AGENTS.md)。目前未設定遠端，提交僅保存在這台電腦；未設定作者身分時，自動化提交使用命令層級的 `Codex <codex@local.invalid>`，不修改全域 Git 身分。
