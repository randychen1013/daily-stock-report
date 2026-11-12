# Notion每日頁面計畫 v1

`notion_daily_page_plan(report) -> dict`；report必須由build_report產生，包含不可變introduction與sections。manual Report(subject,text)仍供舊文字格式使用，但缺結構者不能產生頁面計畫，ReportError。build_report的text與結構欄位必須能精確互相重建，不解析文字猜股票。

回傳{plan_version:"1",page:{properties:{title:{type:"title",title:[rich_text]}},children:[paragraph]},page_append_batches:[{children:[paragraph]}],tables:[table_plan]}。

table_plan:{market:"TW"|"US",heading:str,create:{children:[heading_2,table]},created_table_result_index:1,append_batches:[{children:[table_row]}]}。table固定四欄「股票代號」「RS評分」「採用期間（交易日）」「篩選狀態」，has_column_header=true／has_row_header=false。create內table.children是header＋最多99資料列，其餘每批最多100列。不截斷；所有richtext／array／JSON byte守Notion限制（包含ASCII轉義放大）。

完整結果包含所有matched與unresolved股票，狀態分開；沒有完整RS期間時RS可為—但不能說已歸一化。incomplete市場只放明確未定狀態，不能冒充0；complete且無股票才放已確認0檔。unavailable只有來源／未就緒metadata，不造表格清單。

page無parent、token或遠端id；僅準備內容，不創建真正頁面。未來transport須先經owner／connection／資料policy，綁定母頁，create page後使用回傳page id；依序append各table.create，驗證回傳results[1]為table並取得id，再以該id追加append_batches。不能假設create-page回傳children ids，未知寫入不盲重送。

HTML通知預覽的Notion區顯示每日頁面標題、來源說明與完整表格，與Gmail／LINE使用同一報表結構；沒有新發送端點與目的地輸入。
