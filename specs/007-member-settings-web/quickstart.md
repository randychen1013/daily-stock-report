# 成員網頁：本機操作

```sh
uv sync --locked
uv run --locked stock-report-web migrate --noinput
uv run --locked stock-report-web create_member your-handle
uv run --locked stock-report-web runserver 127.0.0.1:8765 --noreload
```

create_member以私密提示輸入兩次密碼，至少12字元並通過框架驗證；不要將密碼放進命令列。登入入口http://127.0.0.1:8765/login/。
開發資料在忽略的data/local/web-development/；key及本機測試帳密為私密檔案，不進Git。不提供公開註冊或admin；成員自助修改密碼，操作員可用Django changepassword命令處理本機帳號。

現有本機測試帳號資料在`data/local/web-development/local-test-accounts.json`；這是本輪建立的示範帳號，不是使用者正式密碼。不要貼到聊天或提交Git。

- 登入後查看成員設定，或建立自己的設定。
- 預設RS>80、SMA啟用，低點關閉；開啟低點後必須明示日期、左右根數及容許交易日。
- 產生預覽後按確認才保存。草稿15分鐘、單次使用；資料未定只保存參數，不假裝已完成股票清單。
- 他人已確認設定與預覽可讀；他人草稿、編輯及確認一律拒絕。
- 關閉低點時忽略未使用的草稿欄位；不是偷偷選新參數。

```sh
uv run --locked python scripts/smoke_web.py --port 8765
uv run --locked stock-report-web purge_expired_previews
sh scripts/check.sh
```

smoke只接受本機port、讀私密本機測試帳號，要求頁面明示本機開發／合成資料，新增具唯一名稱的測試設定；不修改使用者既有設定。purge只清過期未確認草稿，已確認歷史保留。

預設合成資料。若僅作本人本機研究，可設STOCK_REPORT_SOURCE=finmind-local及STOCK_REPORT_SAMPLE_DIR；須自行選資料內基準（TAIEX／QQQ等），不能把示範代號當真實資料代號。部署設定拒絕此未確認授權來源。

正式／測試部署設定使用webapp.settings.production，必填DJANGO_SECRET_KEY、DJANGO_ALLOWED_HOSTS、DJANGO_DB_PATH絕對路徑、DJANGO_STATIC_ROOT絕對路徑、DJANGO_ENVIRONMENT=staging或production、APP_BUILD_REF。HTTPS、安全Cookie及版本追溯已配置；沒有選定hosting或啟動正式環境，SQLite正式營運及備份／多實例仍需專門驗證。
