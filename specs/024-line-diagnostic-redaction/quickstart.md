# LINE診斷敏感資料遮蔽

```sh
uv run --locked pytest tests/test_line_diagnostics.py
sh scripts/check.sh
```

保護對象是DEBUG=False的Django ExceptionReporter服務frame locals，包括綁定指令、一次性碼、raw body、簽章及channel secret。所有locals使用框架mask，不僅password欄位。正常服務API／固定錯誤／DB回滾不變。

這項修正針對已重現的診斷資料，不代表之前已證實公開500 response或真實外洩。測試只有synthetic inputs與pytest DB；不要為了除錯把reporter原文／credentials貼出或寫入版本控制。production仍需DEBUG=False；開發模式僅限loopback，不能當公開部署設定。
