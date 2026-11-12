# 私人LINE API操作

以現有網站session登入後，先GET `/api/v1/session/`取得CSRF token；所有寫入需同源cookie、JSON及X-CSRFToken。新端點和DTO見[API契約](contracts/api.md)。

流程：POST `/api/v1/line/requests/`傳`{"kind":"user"}`，只在201回應取到完整message；本人把指令送給官方帳號。GET回傳的intent UUID路徑查看狀態，claimed後POST confirm，JSON只傳目前密碼；group在個人完成後用相同流程。GET connections只取本人遮蔽資料，revoke需現行密碼。不要將password放在URL、命令列、日誌或共享設定。

這些端點沿用018的持久密碼限制、過期／證據重查及撤銷規則；不以JSON owner或raw LINE IDs做授權。未配置建立回409 line_not_configured，既有連結仍可查詢／撤銷。GET 25筆分頁，匿名401，跨owner403，錯JSON400／415／413；缺CSRF403。共享選股API仍能讀成員已確認設定，私人連結API只給本人。

```sh
uv run --locked pytest tests/test_line_api.py tests/test_member_read_api.py tests/test_member_write_api.py
sh scripts/check.sh
```

read_json_object位於webapp.api_input，輸入Django request與exact keys，回dict或ApiInputError；bounded strict UTF8，所有caller共用。paginate位於api_common，request／有序集合／serializer→(data,error_response)，維持013頁面schema。新API不跨模組呼叫私有helper。

仍無App專用登入／CORS／bearer token／原生Android分發，不能把同源session API當App已完成；未配置真實LINE／HTTPS或通知投遞。LINE管理網頁仍在[019](../019-line-management-web/quickstart.md)。
