# 格式來源與邊界

2026-11-12核對官方文件：

- [Gmail sending](https://developers.google.com/workspace/gmail/api/guides/sending)：MIME經base64url放raw；本輪無收件人／授權／send呼叫。
- [LINE Messaging API Markdown](https://developers.line.biz/en/reference/messaging-api/index.html.md)：text長度與push的message上限；本輪只產生無to的message batches。
- [Notion request limits](https://developers.notion.com/reference/request-limits)：richtext2000、陣列100、整體500KB；分段與byte cap。本輪blocks不是每日表格／database目的地實作。

採標準庫無新增依賴，不需要SDK。HTTP錯誤／quota／重試規則屬實際投遞階段，這輪無網路，不宣稱已驗證第三方接受。
