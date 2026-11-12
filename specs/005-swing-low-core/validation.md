# 005驗證證據

2026-11-12，Python3.14.10。沒有新增網路下載、購買、保存個人策略或對外通知。

## 自動驗證

`sh scripts/check.sh`通過：locked sync、**339項測試**、sdist／wheel建置。
271既有＋51純swing核心＋8來源Low適配＋9CLI。
核心／適配／CLI均先寫測試觀察未實作的red，再實作；覆蓋嚴格低點、低價持平、日期偏移、候選排序、重疊、上市界線、缺漏／確認與截止、格式錯誤、研究標示及完整／未定退出碼。
004共用normalize重構後，既有真實快照與接受的004產物逐位元一致，未改RS結果。
乾淨暫存虛擬環境安裝wheel，從專案外目錄確認使用site-packages；兩組真實低點命令結果與開發版逐位元一致，完整退出0／等待退出1均核對。
單次獨立readiness結果見review.md；無material finding，沒有宣稱完整EGM流程。

## 真實QQQ研究

來源沿用004的11份本機回應，截至2026-11-11；指紋與取得時間未變，Low與Close分開。
以明示left=2／right=2檢查2026年7月及11月，資料中7月29日與11月5日都是已確認的嚴格基準低點，第二低於第一。這只證明此研究口徑與參數下的基準前提，尚未核實正式企業事件調整。

| 研究請求 | 市場狀態 | 結果 |
| --- | --- | --- |
| 上述兩基準日，left2/right2/radius2 | complete，benchmark_state=pass | 3檔股票樣本中1檔符合；不是全市場清單或投資推薦 |
| 相同基準日及確認根數，radius3 | incomplete，benchmark_state=pass | 個股完整配對窗仍待確認，matched_symbols=null；不能將radius2結果沿用 |

各請求各執行兩次，輸出完全相同，原始結果留忽略目錄`data/local/research-output-20261111/`。
`Swing-radius-2`報告SHA256：`05835a8afc5d21951ba7548fc95472f3a5e236ac2da773d3732daa9955c59daf`。
`Swing-radius-3`報告SHA256：`3309a6aeac1ad5e60c00d58b3756b43fa86f2684bd77e90961b9a121348e5299`。

## 未完成產品工作

此為獨立研究核心，數值／選點設計尚非使用者核准的正式策略預設。沒有設定頁保存、RS與低點交集的正式日報、完整市場母體、正式行情調整／授權、帳號權限、網頁／Android同步圖表、Gmail／Notion／LINE或遠端CI/CD。原始低價及研究報告不提交Git。

## 後續資格修正：strict-swing-v2

全市場使用情境發現v1把已知IPO太晚也當市場未定，會讓一檔無比較資格的新股阻擋成熟股票。v2將該股標示excluded／insufficient_listing_history，其他股票仍可完成；未知IPO、來源缺漏、日曆左側不足、基準太年輕及待確認仍維持原gate。
純核心55項＋跨RS資格整合1項，累計**344項測試**通過；locked/build及新乾淨wheel完整／等待命令逐位元核對通過。
新整合案例明確驗證：64日新股仍採R63參與RS共同排名，僅被排除較早兩低點比較，成熟股正常符合。先觀察到red後修正。
舊v1產物保留；v2另存`swing-v2-radius-2.json`／`swing-v2-radius-3.json`，兩次重跑一致。
SHA256分別為`50e1b5001c4019b14368c101e8305fceaf8d372860ce5c513731cf8818043dd4`、`8adbdf62da4bfb8e5c3befab9d0784d1a66307d16194d426c4ef65a5c52aa914`。真實樣本結論仍為radius2完整、radius3待確認，未改參數或資料。
