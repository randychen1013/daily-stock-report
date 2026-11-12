# 政策API

assess_delivery(result,expected_as_of={TW:date,US:date},now=aware_datetime,environment=staging|production) -> Readiness(data_ready,reason_codes)。輸入錯誤PolicyError；result必須先經run digest與報表一致性驗證。本API只判資料時效／完整性，不批准投遞。

retry_plan(channel=gmail|line|notion,phase=response|not_sent|unknown,http_status=None,receipt_id=None,retry_key=None,first_attempt_at=aware,now=aware,attempt=int,retry_after=None,error_code=None) -> RetryPlan(action,reason,retry_at=None)。response需status100..599；非response不能含status；receipt只對成功或LINE409代表接受。retry_key是原首次請求已使用的UUID，不可臨時新增。retry_after是原始HTTP標頭，接受秒數或HTTP date；非法標頭退回有限退避。

not_sent必須由transport確定沒有發出寫入。unknown或寫入5xx無法證明成功／失敗，Gmail／Notion需verify；LINE可用同key有限重試。429（與Notion529）認定未接受而遵守delay；LINE409只有原key及有效receipt才能accepted。401／403／多數4xx stop。7天以上等待、5次上限不再自動重試。此函式不執行任何動作。

error_code僅接受None／rate_limited／public_api_request_blocked；Notion blocked429停止修正，不自動重試。不得傳上游body或任意錯誤內容。

assess_delivery也共用validate_result_provenance再查內外來源矛盾；仍不能取代保存digest與帳號／目的地驗證。
