# 006驗證證據

2026-11-12，Python3.14.10；無新資料下載、外部寫入或設定保存。

- 純組合模組21項測試先red再green，涵蓋AND／關閉／市場gate／個股未知／IPO資格／原排名不變／研究警語／非法參數及輸入不變。
- `sh scripts/check.sh`通過：**365項測試**、locked sync、sdist及wheel。既有344項全部保留。
- 乾淨虛擬環境安裝wheel，從專案外確認載入site-packages；以實際來源執行preview API，兩組結果與開發版逐位元相同。
- 真實來源ID一致，匯入前後manifest雜湊不變；原始資料同004，沒有換批或重抓資料。

## 實際組合研究

RS預設>80、SMA啟用，US明示QQQ2026-07-29／11-05、left2／right2。TW低點未啟用。

| 參數 | TW | US | 整體 |
| --- | --- | --- | --- |
| radius2 | 原RS／SMA結果保持完整 | 研究交集完整，3股樣本1股符合 | complete |
| radius3 | 原結果仍完整 | 低點窗口等待，最終清單null，原RS診斷保留 | incomplete |

每組各跑兩次完全相同。結果只留忽略的`data/local/research-output-20261111/preview-radius-2.json`及`preview-radius-3.json`。
SHA256依序：`77b526aa031cdf63503b485525075b5e589694f654de2ccbed3a6fcf9dd88e45`、`f757241d08059d281e978954288a0305c01a1f07734f9b7f9d0b03df81879b8a`。
這是研究樣本交集，不是全市場清單或投資建議；正式價格調整、授權及其他產品需求未完成。

## 設計核對

主代理核對preview.py及21項測試與契約，發現spec邊界描述「不同截止」超出LowBar可驗證能力，已改成「截止後才可取得」；來源一致仍是呼叫者責任。本增量沒有聲稱跑EGM完整協定或另一次獨立審查。
