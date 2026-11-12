# 清單執行介面

run_strategy(user,strategy_id,expected_revision=int,evaluator=None,trigger="manual") -> RunReceipt(run,created)。必須active owner與精確已確認版本。evaluator接受獨立設定dict回傳JSON，預設evaluate_settings；HTTP不傳入程式或來源路徑。

get_run(user,id)、list_runs(user,strategy_id)、latest_run(user,strategy_id)限active member唯讀。latest_run只查目前revision。非法／不存在UUID為404，權限403，版本／結果問題ServiceConflict，暫時DB競爭concurrent_update。

| HTTP | 路徑 | 行為 |
| --- | --- | --- |
| POST | /strategies/{uuid}/run/ | expected_revision＋CSRF，本人302至run；表單400、衝突409、他人403、GET405 |
| GET | /strategies/{uuid}/runs/?page= | active member，每頁25筆唯讀，Paginator安全處理頁碼 |
| GET | /runs/{uuid}/ | active member，保存的設定與結果 |

未登入經登入中介層，無run update/delete端點。CLI `stock-report-web run_saved_strategies`限受信任主機操作者；統計processed／created／reused／not_ready／conflicts，未就緒或衝突CommandError，沒有送出參數。
