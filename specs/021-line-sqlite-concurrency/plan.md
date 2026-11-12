# 021計畫與CLI契約

scripts/check_line_concurrency.py主函式只在獨立Python process呼叫，直接載入test settings並settings.configure，拒絕已configured Django的錯誤組合（框架會報錯）。TemporaryDirectory用平台預設temp路徑，新的SQLite file與DELETE journal／2秒timeout，無外部連線。barrier最多10秒、每組threads總join20秒，pytest subprocess最多90秒，timeout／不變量失敗非零。

成功stdout單一JSON，status passed、case_runs15、all_invariants_passed true、sqlite_version/journal_mode/限制與三個代表aggregate，不得輸出username／password／private LINE ID／code／body／signature或temp路徑。DB與connections自動關閉／清理。保留原實驗方法，只改portable tmp、main guard及deadline。

tests/test_line_concurrency.py以sys.executable、repo cwd、過濾Django／Stock Report runtime env啟動，驗return0與summary，無pytest DB fixture或共享現有DB；scripts/check.sh既有pytest會自動納入CI。不新增workflow權限／network／依賴。全回歸與build即可，不重跑無變更HTTP。
