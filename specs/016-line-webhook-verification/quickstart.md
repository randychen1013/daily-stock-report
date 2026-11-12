# LINE純驗證API

從`daily_stock_report.integrations.line`匯入verify_binding_events、binding_message與LineWebhookError。呼叫者傳原始bytes／原x-line-signature與伺服器保存的channel_secret／bot destination；不得先重編碼或deserialize body。機密不放repo／錯誤／日誌。

binding_message接受32字ASCII URL-safe code，回精確中文指令；code應由後續私有intent安全隨機產生，格式有效不代表有足夠隨機性或已授權。verify回不可變候選事件tuple，普通聊天／standby／room忽略，batch相同事件去重、矛盾拒絕。

`uv run --locked pytest tests/test_line_webhook.py`；完整`sh scripts/check.sh`。LineWebhookError只看固定code。這裡不存資料、不讀env／clock、不公開route、不綁會員或發送。後續仍需nonce hash／expires、owner確認、個人身份／群組actor比對、持久replay／撤銷處理；不是直接啟用通知的API。
