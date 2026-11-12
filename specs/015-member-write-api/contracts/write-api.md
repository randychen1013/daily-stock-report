# 會員寫入API v1

沿用session＋CSRF。POST需Content-Type application/json（UTF8）與X-CSRFToken；token從已登入GET /api/v1/session/取得。無CSRF JSON403 csrf_failed；不新增登入／signup／CORS或長效token。

| 路徑／name | 輸入 | 成功 |
| --- | --- | --- |
| POST /api/v1/strategy-previews/ api-preview-create | 精確{name,config} | 201 {preview:...}，不立即建Strategy |
| POST /api/v1/strategies/{id}/previews/ api-strategy-preview | 精確{name,config,expected_revision:int} | 201 {preview:...}，owner限定 |
| GET /api/v1/previews/{id}/ api-preview | 無body | 200 {preview:...}，只限草稿owner |
| POST /api/v1/previews/{id}/confirm/ api-preview-confirm | 精確{} | 200 {strategy:...}，單次確認／版本檢查 |
| POST /api/v1/strategies/{id}/run/ api-strategy-run | 精確{expected_revision:int} | 新201／重用200 {run:summary,created:bool} |

preview:{id,strategy_id:null|uuid,expected_revision,name,config,config_digest,result,expires_at,consumed_at}。所有response含api_version:"1"，error:{code,...}；SettingsValidationError為400 invalid_settings且issues:[{code,path}]，不回輸入值。ServiceConflict409使用既有code（stale_revision／expired／already_confirmed等）；403 permission_denied、404 not_found、405 method_not_allowed、400 invalid_request、415 unsupported_media_type、413 payload_too_large、401 authentication_required。

JSON拒絕空body（confirm也需{}）、root非object、所有層重複keys、非有限數、非法UTF8／孤立surrogate與超過64KiB；各端點只接受明列keys，不接受owner_id／source／evaluator／目的地。expected_revision只接受正int（非bool），輸入錯400；已過期有效版次409。名稱1..80個非空字元，不允許控制字元或孤立surrogate；HTML名稱仍作文字轉義，不能注入。

權限／有效target在運算前檢查，計算後由既有service重查active owner與版本。不因staff／superuser越權；草稿只owner讀取，其他已確認設定及清單維持會員唯讀。讀取原六API內容相容；session可增加app:{environment,version,build_ref,source_label}供測試版本識別，不能當部署驗收。

本輪只提供同源API，不代表原生App登入／安裝或外部通知完成。所有POST無外部投遞；run仍只用目前已配置來源。

CSRF中介層可能早於view認證拒絕POST：匿名且缺token可先回403 csrf_failed；GET匿名仍401，有合法CSRF但無session的POST則401。所有情況都不進入計算／寫入。
