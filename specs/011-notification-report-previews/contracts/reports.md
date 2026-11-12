# 報表API

build_report(*,run_id,name,revision,run_day,build_ref,result) -> frozen Report(subject,text)。輸入固定保存metadata及JSON，壞資料ReportError。text含subject並以newline結束，無秘密或目的地。

gmail_preview(report) -> {raw:base64url(MIME)}，Subject安全編碼、純文字body、無From／To。line_batches(report) -> tuple[tuple[message dict]]，無to，每message不超5000 UTF16units、batch最多5。notion_batches(report) -> tuple[tuple[paragraph block dict]]，無parent，每richtext不超2000保守units、每batch最多100且JSON包裝children小於500000bytes。

GET /runs/{uuid}/notifications/：登入active member，唯讀三種格式及共同報表，未知404、損壞409、非GET405；其他成員同權唯讀，不接受sender／recipient／token／target參數。未登入登入redirect。無download／send端點。

`notifications.report.validate_result_provenance(result)`共用檢查內外來源metadata、canonical行情日與原始row集合；矛盾或缺原RS來源拒絕，matched的rs／periods必填（rs可為真實null）。此驗證不能證明供應商內容真實或授權。
