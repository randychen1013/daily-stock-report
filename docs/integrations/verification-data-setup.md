# 本人全市場驗證的資料方案

查核2026-11-13；使用者已確認TAIEX／QQQ及本人Gmail。本人已提供Fugle／Massive臨時key並私存，6個免費API讀取均200；上市櫃原始清單、個股／加權指數及含QQQ的美股單日資料已實取。尚未完成全市場歷史與價格口徑驗收，也未寄送；未購買任何方案。

**已確認的成本原則：免費優先，免費無法滿足才評估付費。**先核對免費來源的完整性、正確性與可用授權；只有具體需求缺口無法補足時，才提出付費替代、費用及訂閱條件，購買前取得本人同意。免費方案需要註冊或等待下載，不等於免費來源不存在；也不以不完整資料換取零費用。

## 依最新要求優先評估持續免費來源

使用者後續要求「找其他免費的，例如 Yahoo Finance」。現採富果 Fugle Basic（台股）＋Massive Basic（美股），FinMind 免費為台股備援；不預設限時試用或付費。[完整免費比較、Yahoo 限制與價格調整核對](free-market-data-comparison.md)。富果及 Massive 免費會員／API key已接通；富果還原價的現金股利處理仍須核對，不承諾連線成功即代表正確全量報告。

後續實測已接通上述兩家免費API，不再等待帳號申請。美股可續傳取得工具已驗，按三交易所完整分頁及314交易日下載；台股另取得創新板清單、官方公司母體、335日加權指數與獨立交易日，仍須分類與停牌／事件對帳。一般還原價與原定不含現金股利調整的選擇已另行說明，尚未收到改變價格口徑的答覆，不默認更改。

## 先前提出的零費用試用候選（保留比較）

| 市場／供應商 | 費用與門檻 | 可做什麼 | 尚須核對 |
| --- | --- | --- | --- |
| 台股FinLab VIP試用 | 首次登入7天，不需信用卡 | 批次台股歷史、上市櫃membership | 對照官方母體、股類、更新日與調整口徑 |
| 美股Massive Stocks Basic | 免費帳號／API key，5次/分鐘 | Daily Market Summary按日期批次、兩年歷史 | 全股票母體、QQQ／拆股價格、缺價／停牌 |

[FinLab方案](https://finlab.finance/pricing)、[FinLab登入與下載說明](https://studio.finlab.finance/docs/getting-started)、[Massive整市場日資料](https://massive.com/docs/rest/stocks/aggregates/daily-market-summary)、[Massive方案](https://massive.com/pricing?product=stocks)。美股約315個歷史交易日的價量約315請求，另需母體分頁／日曆核對／重試；免費速率下預估約1小時以上，不保證固定交付時間。台灣／美國最新完成交易日不同，需各自標明。

FinLab公開美股測試範圍不能直接當本案全美股；美股完整來源仍用Massive等可核對母體的方案，不把S&P500／Nasdaq100成分股冒充全部。

## 若需要付費

| 方案 | 目前價格 | 本次用途評估 |
| --- | --- | --- |
| FinMind Backer | NT$699／單月，1600次/小時，單次付款不自動續扣 | 可以評估台股date-wide批次；有別於免費逐股300/h，但還原價語意仍須驗 |
| FinLab VIP | NT$888／月，最低12月，合計NT$10656；試用期優惠749／月，最低NT$8988 | 本次一次驗證先用7天試用即可核對，不直接購長約 |

[FinMind官方方案](https://finmind.github.io/Pricing/)與[FinLab官方方案](https://finlab.finance/pricing)。這些是當日查核價格，不是已下單；價格與可用權限仍以實際結帳／帳號為準。

## 價格口徑必須先解決

本案002原工程定義是股本事件（拆／併股、股票股利等）調整的價格，現金股利不再投入。FinMind TaiwanStockPriceAdj含除權息等；FinLab還原價也含除息，且不等同精準的現金股利再投資。不能未核對就與使用者已選的TAIEX價格指數混用。付費本身不能保證指標口徑已正確。

試取先驗公司／板別母體、代表性拆股／減資／除息事件與指數／QQQ序列。若決定改含股息口徑並改台股報酬指數，必須另外明示給使用者，不能偷偷替代已選的加權價格指數。這是尚需資料驗證的實際依賴，不能以『有Adj_Close欄』略過。

## 下一步操作

1. Fugle／Massive免費帳號已由本人完成並提供可用key；不再要求重複申請。FinLab試用只保留為替代選項，不需先付款。
2. 完成後只需告知帳號已就緒，不要貼密碼／API key到聊天。iPhone與Mac同Apple帳號可用[私人iCloud暫存檔步驟](market-data-keys-iphone.md)，只回報檔案位置，匯入後刪除暫存；不將秘密放Git或命令列歷史。
3. 先小量取樣／母體對帳，核對調整口徑。權限／來源完整可確認後，才啟動可恢復全量下載。
4. 真實全量股票與欄位、資料不足原因及附件篩選結構核對完成後，依已授權的本人地址寄送Gmail，記錄provider回應；不再要求例行寄送許可。

本次個人驗證與未來5–10人共享／商用來源授權分開。[FinLab條款](https://finlab.finance/terms)、[Massive條款](https://massive.com/legal/market-data-terms-of-service)、[FinMind授權](https://finmind.github.io/Disclaimer/)需按實際用途核對；未購買或聲稱已取得商用權。
