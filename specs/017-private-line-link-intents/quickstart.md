# 私有LINE intent核心

先執行`uv run --locked stock-report-web migrate --noinput`，加入三個私人模型。沒有新HTTP頁面或公開callback；單獨驗證：

```sh
uv run --locked pytest tests/test_line_link_intents.py tests/test_line_webhook.py tests/test_web_environments.py
sh scripts/check.sh
```

`daily_stock_report.webapp.line_services`提供create_line_link_intent、get_line_link_intent、cancel_line_link_intent、receive_line_binding_webhook；輸入／DTO／錯誤見[契約](contracts/line-intents.md)。在Django已啟動的server程式呼叫；建立與接收需server私有環境變數STOCK_REPORT_LINE_CHANNEL_SECRET及STOCK_REPORT_LINE_BOT_USER_ID，未配置即停用，pytest不讀這些環境值。

建立回傳的ticket只在第一次回傳含完整綁定命令；程式不得記錄ticket.code／message、body、簽章或私人IDs。DB只保留code hash；查詢僅回狀態與遮蔽後綴。收到簽章事件後只保存claimed，不能當通知訂閱／身份已驗。群組建立須既有同bot已驗個人身份，測試seed不是生產綁定流程。

取消／查詢不依賴channel是否仍啟用。15分鐘過期、同類新碼使舊未確認碼取消，每人最近60秒最多5次。receipt持久去重，不保存raw body。正式的本人密碼再次驗證／確認／撤銷、私有UI／HTTP與公開HTTPS callback需下個單位；目前不建立真實LINE帳號或發送。

尚無帳號者可先讀[設定指南](../../docs/integrations/line-setup.md)，不必現在提供密鑰。
