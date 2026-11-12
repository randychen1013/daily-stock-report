# 會員讀取API v1

所有路徑登入後唯讀GET，response為JSON並含api_version:"1"。預期錯誤為{api_version:"1",error:{code:...}}，401authentication_required、403permission_denied、404not_found、405method_not_allowed、400invalid_page、409report_unavailable。沿用Django session與private no-store，無CORS／公開token；全域CSRF仍適用非GET拒絕。

| 路徑／Django name | 成功內容 |
| --- | --- |
| /api/v1/session/ api-session | user:{id,username}、csrf_token；無email／password／sessionid |
| /api/v1/strategies/ api-strategies | page,count,page_size:25,total_pages,has_next,has_previous,results:[strategy] |
| /api/v1/strategies/{id}/ api-strategy | strategy、result_kind:run或confirmed_preview或none、run_id、result |
| /api/v1/strategies/{id}/runs/ api-strategy-runs | strategy_id與同樣分頁欄位，results:[run summary] |
| /api/v1/runs/{id}/ api-run | run summary與settings:{name,revision,config}、result |
| /api/v1/runs/{id}/report/ api-run-report | run_id、report_version:"1"、subject、text；固定保存來源、無重新計算或投遞 |

strategy:{id,name,owner:{id,username},revision,config,can_edit,updated_at}。can_edit只有owner為true，不代表本輪有寫入API。run summary:{id,strategy_id,status,execution_day,created_at,settings_revision,trigger,source_snapshot_id,build_ref,result_digest}。

所有有效成員可讀他人的已確認設定／結果；沒有私人preview API。strategy詳情固定同一revision與該版run或確認預覽，不混入別版。page只接受ASCII正整數，缺省1；空列表page1有效；超出頁數404。

id以str路由後由服務驗UUID，非法格式JSON404。session僅輸出登入者自己的身份與CSRF token。GET無DB寫入／新run（既有session／Axes管理不屬產品寫入）。外部來源／憑證、任意檔案、寄送或body程式不接受。API v1是同源前端基礎，跨平台原生App登入／分發與寫入另做。
