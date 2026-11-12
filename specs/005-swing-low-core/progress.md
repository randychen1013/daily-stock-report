# 005資源與接續紀錄

2026-11-12，起點main05e06d5。精確token／上下文／帳號額度未提供；重用004來源、不可變市場及已下載原始Low／min，不重建環境或重抓資料。
預估中等：A純計算與測試可委派；B主代理完成來源適配、薄CLI與真實資料驗證；C保留回歸／建置／文件／Git餘裕。僅實作可配置研究核心，不擴大到圖表、帳號或排程。
所有left／right／radius由呼叫者明示，先前2／2／±3不是已批准的預設；本階段不能讓研究參數自動保存為使用者設定。
若剩餘資源不足，先完成純核心可獨立API、測試及提交，留下適配狀態；不把未完成介面或App當完成。

## 完成與恢復

- 設計提交6a91541；純核心51項、來源Low8項及CLI9項先red後green，合計339項全回歸通過，locked/build及乾淨wheel完整／等待研究命令逐位元比對通過。
- 真實QQQ研究使用7月29日／11月5日，left2/right2明示配置；radius2完整、radius3等待，詳見validation.md。004快照在共用正規化重構後完全相同。
- 新鮮上下文EGM角色單次readiness未報material finding，詳見review.md；沒有完整協定宣稱。
- 原始資料與結果只留data/local。恢復：quickstart.md的swing-research命令；全驗證sh scripts/check.sh；實際分支／交付提交以git log核對。檢查及提交成功後FF合併main。
- 後續優先單位：將RS與低點組合為同一明示設定／預覽結果，保留資料未定狀態；正式行情／母體及授權、帳號設定、網頁／Android／圖表與三通知仍未完成。
