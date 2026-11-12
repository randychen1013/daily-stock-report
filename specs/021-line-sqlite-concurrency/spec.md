# Feature: 真實SQLite競爭自動回歸

實際thread實驗已驗但僅有文字證據，需要可重現且每次CI會執行的安全回歸。以新temporary file DB、獨立thread連線、dummy config／user／signed claim、preseed reauth guard與check_password後barrier，測同intent正確密碼／首次錯／第五錯，各五次。

Given兩個thread都已讀相同proof與guard，When競爭確認，Then正確情境恰一成功／一受控競爭且單一identity／connection；錯密碼恰一持久失敗／一競爭，counter分別1／5且第五鎖定，沒有啟用，receipt保留。Given繼承任何runtime credentials，When啟動harness，Then只用test settings及新tempDB，不觸及既有DB／網路或輸出secret。任何invariant／timeout失敗必須非零退出。

測試先缺script RED。這是安全regression gate，不新增product功能；不聲稱PG／WAL／multiprocess／production password成本通過。
