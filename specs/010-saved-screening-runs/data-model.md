# 執行紀錄

ScreeningRun: UUID id，PROTECT revision FK，run_day（Asia/Taipei執行日），config_digest／result_digest，source_snapshot_id，build_ref，status（complete／incomplete／data_unavailable），trigger（manual／batch），result JSON，created_at。

唯一鍵(revision,run_day,result_digest)，created_at倒序、id排序，每頁25筆。輸入與結果深複製，JSON最大1MiB，禁止非有限數。完整／待確認結果需TW與US、preview_version 1、來源與設定digest；unavailable明示，不能造空清單。行情日存在result，不推導自run_day。尚無投遞紀錄。
