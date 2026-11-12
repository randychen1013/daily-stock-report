# Private LINE API v1

全部/api/v1/沿用session＋fresh active member＋現有JSON errors／CSRF；GET匿名401，private POST缺csrf可能先403 csrf_failed。禁止owner／target／actor／bot／verified／secret／evaluator bodykeys。ServiceConflict409、不echo message。

- GET /api/v1/line/connections/ name api-line-connections：standard pagination {page,count,page_size:25,total_pages,has_next,has_previous,results:[Connection]}，created_at/id降序，只本人，含active/revoked。page規則沿用013（重複／非ASCII／非正整數400 invalid_page，越界404）。
- GET /api/v1/line/connections/<str:connection_id>/ name api-line-connection：{connection:Connection}，owner-only。
- POST /api/v1/line/requests/ name api-line-request-create：exact {kind:user|group}201 {ticket:{id,kind,message,expires_at}}。message只回一次，不另回code；無配置409 line_not_configured。
- GET /api/v1/line/requests/<str:intent_id>/ name api-line-request：{intent:Intent}，owner-only。
- POST 同上/cancel/ name api-line-request-cancel：exact {}200 {intent:Intent}。
- POST 同上/confirm/ name api-line-request-confirm：exact {password:str非空<=1024}200 {connection:Connection}。
- POST /api/v1/line/connections/<str:connection_id>/revoke/ name api-line-connection-revoke：同password schema200 {connection:Connection}。

Connection={id,kind,state,target_suffix,created_at,revoked_at}；Intent={id,kind,state,expires_at,claimed_at,target_suffix}。UUID字串、日期aware ISO8601、null保留；沒有raw target／actor／identity／bot／receipt／hash或owner帳號資訊，返回api_version:'1'。

POST bounded read_json_object最多65536bytes（若配置較低從低），UTF8 application/json，無法讀stream400 invalid_request、非JSON／非UTF8charset415 unsupported_media_type、body過長413 payload_too_large，其他非法400 invalid_request。所有層級duplicatekeys／NaN／Inf／overflow／escaped surrogate拒絕，root exactkeys。password錯型／空／過長400不進reauth；合法字串但密碼錯由018記數。owner getter先於body parsing，不能把驗權推到eval／密碼操作後。

public helper read_json_object與paginate維持015／013行為，新serializer不用model.__dict__。其他端點與public callback沒有新增豁免或權限變化。
