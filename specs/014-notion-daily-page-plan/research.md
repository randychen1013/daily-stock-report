# Notion官方schema核對

2026-11-13：

- [create-page Markdown](https://developers.notion.com/reference/post-page.md)：在既有page下新增頁面，parent用page_id；父page頁面properties使用title。
- [block／table](https://developers.notion.com/reference/block)：table_width固定、has_column_header，table_row.cells為richtext arrays；初建至少一列且cells數等於width。
- [append block children](https://developers.notion.com/reference/patch-block-children)：每array100、兩層nested，回傳新增第一層blocks；可取得新table id。此時官方latest version為2026-03-11，但本輪不發送或儲存version header。
- [limits](https://developers.notion.com/reference/request-limits)：2000richtext、100array、1000blocks／500KB。保守以escaped JSON計數。

create-page HTML過大無法擷取，改讀官方Markdown成功；未用非官方來源補猜。沒有實際第三方請求驗收。
