# LINE綁定事件純API

`from daily_stock_report.integrations.line import LineBindingEvent, LineWebhookError, binding_message, verify_binding_events`。

binding_message(code) -> `綁定選股 {code}`，code精確32個ASCII[A-Za-z0-9_-]。verify_binding_events(body:bytes,signature:str,channel_secret=str,destination=str) -> tuple[LineBindingEvent]。keyword-only secret／destination；不讀env／clock／DB／網路。secret為16..512個可見ASCII字元，destination採官方bot user id U＋32小寫hex。body最大262144bytes／最多100events是本專案保守限制，不宣稱官方event批次上限。

先對原始bytes做HMAC-SHA256/base64及constant-time compare，簽章錯／缺／非ASCII一律invalid_signature，未通過前不解析JSON。簽章有效後才UTF8／object、所有層重複keys／NaN／overflow／surrogate拒絕invalid_payload。destination必須精確吻合；events為array，空array合法。設定錯not_configured，超body body_too_large，超event events_too_large，錯bot wrong_destination。

只選type=message、message.type=text、mode=active且text.strip()精確符合command的事件。普通文字、錯碼長度／字元、非文字、非message、standby、source.room都忽略（非完整LINE schema驗證器）；不處理離群／封鎖生命周期。候選命令的source必須user／group，userId(actor)必有，group也必有groupId(target)。actor／target／webhookEventId為opaque 1..128 ASCII[A-Za-z0-9_-]（不解析官方ULID時間，也不猜groupId內部格式）；user來源target=actor。

LineBindingEvent frozen fields：event_id、source_type(user|group)、target_id、actor_id、binding_code、timestamp_ms（非bool int64且>=0）、is_redelivery（deliveryContext.isRedelivery精確bool）。敏感target／actor／code不出現在repr。候選缺欄或壞型別invalid_event；group缺actor為missing_actor。binding mode缺失／非法invalid_event，standby忽略。

同batch同event_id且actor／target／code／timestamp／type相同去重，redelivery flag合併OR；有衝突conflicting_event，不部分回傳。跨request去重、nonce hash／expires、actor對會員、owner確認與connection啟用是後續service責任；驗簽不是帳號綁定或收件授權，不可直接啟用通知。

LineWebhookError只公開固定code，str/repr不回body／secret／signature；不提供HTTP endpoint或send功能。本輪僅以合成簽章測試，不對真實LINE發送。
