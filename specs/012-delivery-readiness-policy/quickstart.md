# 純政策使用

從`daily_stock_report.notifications`匯入assess_delivery與retry_plan，參數見contracts/policy.md。先以既有run digest／report驗證結果，從可信市場日曆提供TW／US各自預期交易日，明確傳aware now與staging／production。不要以run_day、週一至五或固定一小時自行猜expected_as_of。

返回data_ready僅是必要資料條件，不批准寄送；來源授權／全市場母體、active owner、有效連結／收件同意與環境隔離仍必須通過。所有receipt只稱API接受，不稱手機／信箱已收到。unknown／verify要查收據／遠端狀態，不改key盲重送。

`uv run --locked pytest tests/test_delivery_policy.py`；完整`sh scripts/check.sh`。這輪沒有worker、queue、真正adapter／通知或排程，純函式沒有副作用。
