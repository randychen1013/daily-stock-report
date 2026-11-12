# Tasks: 持續自動檢查準備

**Tests**: 狀態準備TDD；可逆workflow／shell用解析、語法與實跑。

- [x] T001 資源、設計、來源與品質清單；確認remote及工具可用性。
- [x] T002 tests/test_ci_smoke_setup.py先red，在scripts/prepare_web_smoke.py實作新空目錄／private帳密／拒絕覆寫與非示範來源。
- [x] T003 .github/workflows/checks.yml固定SHA與最小權限、scripts/check_web_http.sh獨立伺服器與trap；smoke_web.py等待及版本驗證，dev讀build ref。
- [x] T004 解析YAML、sh -n、全檢查與獨立實際HTTP；確認煙霧伺服器關閉、原8765仍可用，記validation。
- [x] T005 更新README／接續索引，diff檢查與Git提交合併main；遠端與CD未完成狀態明示。
