# 離線篩選核心：技術研究與決策

日期：2026-11-12。範圍為可獨立執行的合成資料驗證增量；不代表真實台美股或完整日用版本已交付。

## 1. Python 執行環境

- **Decision**：選 Python 3.14.10；本輪 uv 已實際成功安裝至忽略的 .local-python/，不再留未選定的 fallback。專案環境亦固定該版本並驗證。
- **Rationale**：官方目前仍將 3.14 列為 bugfix 維護；3.14.10 是該系列最新補丁，3.15.2 亦已正式發布。本增量不需要 3.15 才有的功能，沿用已具備的 3.14 路線較直接。這是專案選擇，並非官方指定唯一推薦版本。[維護狀態](https://www.python.org/getit/)、[3.14.10 發行說明](https://www.python.org/downloads/release/python-31410/)
- **Alternatives**：既有專案 `.venv` 為 3.9.6，不能當作本次現代化環境已完成；建立新環境前保留其可恢復狀態。已知外部 3.14.7 可供本機驗證，但不能稱為最新補丁；不因追新版而預設改用 3.15。
- 實作紀錄須區分專案環境、Spec Kit 工具環境及系統 Python。執行檔、虛擬環境、快取與產出目錄維持忽略，不提交憑證或本機狀態。

## 2. 套件、鎖定與 CLI

- **Decision**：沿用 uv 0.13.7，以 `pyproject.toml`、實際版本的 `.python-version` 及 `uv.lock` 管理環境；採 `uv_build` 建置後端及 `src/daily_stock_report/` 結構。Distribution 名稱為 `daily-stock-report`，薄 CLI 入口為 `stock-report`。
- **Rationale**：uv 官方支援 `src/`、建置後端及 `[project.scripts]`；當前官方範例使用 `uv_build>=0.13.7,<0.14`。`src/` 有助於測到已安裝套件，而非意外依賴工作目錄匯入。[uv 建立專案](https://docs.astral.sh/uv/concepts/projects/init/)、[PyPA 結構說明](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/)
- **Alternatives**：不採只有零散腳本、靠工作目錄匯入的結構；現階段不為每個功能建立獨立發行套件。先以清楚的內部模組與公開 API 建立維護邊界，CLI 不承載計算規則。
- 驗證採 `uv sync --locked` 與 `uv run --locked ...`，鎖檔過期即報錯；`--frozen` 會跳過鎖檔新鮮度檢查，不能當成相同保證。`uv.lock` 應提交；安裝及下載若需網路權限，由實作步驟處理。[uv 鎖定與同步](https://docs.astral.sh/uv/concepts/projects/sync/)
- 若日後需要多個獨立 distribution，再評估 uv workspace；各 member 自有 `pyproject.toml`、共享一份 lockfile。這不是本增量的前置需求。[uv workspace](https://docs.astral.sh/uv/concepts/projects/workspaces/)

## 3. 確定性計算與資料契約

- **Decision**：核心僅用標準函式庫的 `Fraction`、`Decimal`、日期型別與 `dataclasses`；不加執行期第三方相依。輸入價格使用明確十進位值，拒絕非有限或非正數價格。
- **Rationale**：`Fraction` 支援有理數精確運算，可保留 2/3、1/3 等歸一化權重；從十進位字串或 `Decimal` 轉入，避免先經二進位 float。`Decimal` 提供明確捨入模式；排序分數遵循既有 12 位小數 `ROUND_HALF_UP` 語意，顯示捨入與排名分開。[Fraction](https://docs.python.org/3.14/library/fractions.html)、[Decimal](https://docs.python.org/3.14/library/decimal.html)
- **Alternatives**：不以預先捨入的 67%／33% 代替精確權重，也不因本輪資料量小而引入 pandas／NumPy 或外部資料 SDK。實際大量母體的效能需後續量測，不先宣稱已驗證。
- `dataclasses` 用於明確輸入、結果與狀態契約；驗證仍須自行執行，型別註記不能當作執行期輸入檢查。[官方資料類別說明](https://docs.python.org/3.14/library/dataclasses.html)
- 日曆由呼叫者注入，合成範例明確標示非真實交易所日曆。上市歷史與窗口資格按日曆決定，再檢查價格；不按刪除缺日後的列數推斷資格。
- 快照與價格的可取得時間不得晚於指定截止；拒絕不符合截止的輸入，避免未來資料影響過去排名。正式行情供應商、交易所日曆、商品分類及價格調整來源尚未選定。

## 4. 測試方式

- **Decision**：pytest 為開發相依；目前官方最新為 9.2.0，要求 Python ≥3.10 並列明支援 3.14／3.15。實際解析版本由 lockfile 記錄。[維護者套件資訊](https://pypi.org/project/pytest/9.2.0/)
- **Rationale**：計算、驗證及已定介面採 TDD：先以獨立預期值建立失敗案例，再實作。BDD 使用 Given／When／Then 行為案例與一般 pytest 測試對應，無須新增 BDD 框架。測試須涵蓋短歷史歸一化、共池與同分排名、錯誤資料、截止、RS 線及均線邊界。
- **Alternatives**：不以覆蓋率數字代替行為驗收，不寫只重述內部實作的測試；現階段不加 pytest-bdd 或依賴外部服務的測試框架。
- 套件安裝後執行單元／契約／CLI 行為測試，另驗證 wheel 可安裝與入口可執行，避免只測工作樹匯入。[pytest 整合實務](https://docs.pytest.org/en/stable/explanation/goodpractices.html)

## 5. 本增量交付與後續環境

- **Decision**：提供本機可重複執行的品質檢查腳本，涵蓋鎖檔、測試、建置及必要的 CLI 冒煙驗證；結果須對應實際 Git 版本與執行環境。
- **Rationale**：目前未設定遠端、CI 平台或雲端主機；先建立同一組可由後續 CI 呼叫的檢查，能支援憲章的測試門檻，又不虛報已有部署環境。
- **Alternatives**：本輪不選正式網頁／手機框架、部署商、遠端 CI 或資料服務，不建立假的雲端測試／生產環境。CI/CD、手機試用、帳號、正式日報與三管道仍保留為後續交付要求。
- 所有範例與測試使用明確標示的合成資料，不取得真實帳號、不傳送 Gmail／Notion／LINE，也不把此工具當作投資績效或真實全市場完整性驗證。
