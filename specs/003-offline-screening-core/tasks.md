# Tasks: 離線篩選核心

**Input**: 本目錄 spec／plan／research／data-model／contracts。
**Tests**: 使用者要求行為測試與 TDD／BDD；計算及驗證先 red，再 green。
**Organization**: 本檔只交付 003 開發增量，非 002 全功能或完整日用產品。

## Phase 1: Setup

- [x] T001 建立 Python 3.14.10 環境，先保留原 .venv；建立 pyproject.toml、.python-version、uv.lock，確認 .gitignore 排除本機執行環境。

## Phase 2: Foundational

- [x] T002 在 src/daily_stock_report/models.py 定義不可變快照／報告與公開錯誤，src/daily_stock_report/__init__.py 套件入口；tests/conftest.py 建獨立固定快照 fixture，價格僅十進位字串、門檻整數1–99或null、未知鍵拒絕。

## Phase 3: User Story 1 — 部分期間 RS

**Goal**: 同市場共同排名與完整性驗證。
**Independent Test**: 固定四歷史層級與故障快照，無外部服務。

- [x] T003 [P] [US1] 在 tests/test_snapshot.py 先寫 parser 拒絕型別／未知鍵／重複／時區截止／價格／參照測試並確認失敗（FR-001/004/007）。
- [x] T004 [P] [US1] 在 tests/test_rs.py 先寫 H 邊界、歸一化精確值、12位半入、同分／N<2、來源截短與缺日測試並確認失敗（FR-002/003）。
- [x] T005 [US1] 在 src/daily_stock_report/snapshot.py 實作 load_snapshot／parse_snapshot，依 contracts/core-api.md 嚴格驗證、唯讀建模與結構化錯誤。
- [x] T006 [US1] 在 src/daily_stock_report/rs.py 實作 score_security／rank_scores，精確 Fraction 與12位半入，不縮母體、不捨入權重。

## Phase 4: User Story 2 — 條件與解釋

**Goal**: 獨立條件狀態、AND 與市場完整性 gate。
**Independent Test**: RS 線前高邊界、均線不足／相等、門檻、跨市場及來源失敗。

- [x] T007 [US2] 在 tests/test_conditions.py 先寫 RS門檻、SMA嚴格排序、RS線兩模式及不足／關閉條件的測試，確認失敗（FR-005）。
- [x] T008 [US2] 在 src/daily_stock_report/conditions.py 實作 evaluate_conditions 及必要日期檢查，不補值或變更窗口。
- [x] T009 [US2] 在 tests/test_screen.py 先寫缺整股／缺基準阻擋、AND狀態、篩選不改排名、跨市場獨立及穩定輸出的測試，確認失敗（FR-003/008）。
- [x] T010 [US2] 在 src/daily_stock_report/screen.py 實作 screen／report_to_dict，資料完整前不排名，不完整市場 ratings／matches 為null，保留診斷。

## Phase 5: User Story 3 — 套件與命令

**Goal**: 一條命令可跑台美示例，套件 API 可獨立使用。
**Independent Test**: demo／dump／screen roundtrip、退出碼與 wheel 乾淨安裝。

- [x] T011 [US3] 在 tests/test_cli.py 先寫示例、快照輸出／讀回、完整／不完整／錯誤退出碼與兩次一致測試，確認失敗（FR-006/007/008/009）。
- [x] T012 [US3] 在 src/daily_stock_report/demo.py、src/daily_stock_report/cli.py 實作虛構快照及薄 CLI；src/daily_stock_report/__init__.py 匯出公開 API，pyproject.toml 設 stock-report 入口。
- [x] T013 [US3] 在 scripts/check.sh 建 locked sync／pytest／build 檢查，README.md 記 API、命令、資料契約、價格口徑、示例限制及未完成項（FR-010）。

## Phase 6: Validation & Cross-Cutting

- [x] T014 依 specs/003-offline-screening-core/quickstart.md 執行全測試、CLI故障與可重現性、uv build；乾淨暫存環境安裝 wheel 並比對示例（SC-001–004）。
- [x] T015 更新 docs/requirements-summary.md、docs/project-intake.md、docs/development-tools.md 與本檔完成紀錄，記實際環境、驗證與剩餘產品工作；檢查 diff、提交並合併 main。

## Dependencies & Execution Order

T001 → T002 → US1（T003/T004可平行，完成 red 後 T005/T006）→ US2 → US3 → T014/T015。
US1 低階計分可獨立驗證，US2 條件可單獨驗證；最終協調器串接兩者。CLI 依賴核心完成。

## Parallel Examples

- US1：不同代理分別寫 test_snapshot.py 與 test_rs.py；共用 fixture 完成後才啟動。
- US2：條件測試可由獨立代理編寫，screen 測試須等完整性契約確立；不得同改同檔。
- US3：README 可在 CLI 介面固定後獨立草擬；整合測試及 build 依賴程式。

## Implementation Strategy

先交付 US1 的確定性計分，再完成條件／CLI。每階段跑相關測試，最後一次完整交付檢查。
不得把未確認的低點參數、資料商、帳號、手機／通知或部署當已完成；完整要求保留。

## 完成驗證

15項任務已完成，187項測試、locked檢查、sdist/wheel與乾淨環境CLI比對通過；詳見validation.md。合併須在本次文件檢查及提交成功後進行；實際分支／提交以Git紀錄核對。完整產品未完成。
