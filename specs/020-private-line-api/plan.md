# 020計畫

api_input.py公開read_json_object(request,keys)，自015 api_write_views._body等價抽取bounded UTF8 strict JSON，所有locals敏感標記；api_common公開paginate(request,query,serialize)取代api_views._page。新api_line_views.py串接017/018/019 public service與固定DTO serializer（line_api_serializers.py）。無跨模組私有helper引用。

新增7 route，member_get／member_methods既有session與CSRF，private object先owner getter再read JSON。密碼exact str非空<=1024，不echo，服務持久計數；decorators sensitive variables／post parameters。list用本人DTO集合，created_at/id降序，沿用25筆頁面；初期量小，仍需未來大量歷史DB層分頁優化，不能稱負載驗證。

代理test新API；既有106讀取／112寫入與90 HTML及167核心回歸。另既有代理read-only review。最後check/build、本機HTTP disabled API與既有smoke、文件／Git。沒有新migration或UI改動。
