# 階段資源評估與接續紀錄

## 評估：2026-11-12，原則 v1.2.0 生效時

- 目標限制在已完成契約的 003 離線核心，不擴張到帳號、真實行情、手機或部署。
- 無可讀取的精確剩餘 token／上下文額度；一個分工代理已遇使用額度限制，餘下由主要代理收尾，不再開新的並行研究。
- 依剩餘文件與程式量保守估計為中等工作量；分成三個可收尾單位，預留完整測試、修正、套件驗證與 Git／交接資源。這是範圍估計，不是假定可用額度數字。
- A：修正 parser 錯誤分類與一個測試取錯序列的假設，完成 parser／RS／條件 API 的針對性測試並提交。
- B：依已定契約完成 screen 協調器與 demo／CLI，跑對應行為測試；不更換架構或加入新依賴。
- C：全測試、locked 檢查、wheel 乾淨安裝與示例比對、文件／任務更新、Git 提交及合併。
- 若資源不足，不擴大階段；保留已驗證單位與此文件中的失敗／未完成事項及可重跑命令，不聲稱 003 完成。

## 已有證據

- 設計提交 f52c8f8；原則 v1.2.0 提交 1363f5f；工作分支 feat/offline-screening-core。
- Python 3.14.10 已安裝，專案 .venv 已使用；原 3.9 環境保留於忽略的 .venv-python39-backup-20261112/。
- pytest 9.2.0 及 uv.lock 已解析。計算／驗證及 CLI 測試先呈現缺少模組的 RED；後續 parser／RS／conditions 共154案例，149通過、5失敗，尚未宣稱全部完成。

## 接續命令

```sh
.venv/bin/python -m pytest tests/test_snapshot.py tests/test_rs.py tests/test_conditions.py -q
.venv/bin/python -m pytest tests/test_screen.py tests/test_cli.py -q
sh scripts/check.sh
```

最終驗證及未完成項將在收尾時補於下方；tasks.md 只勾選已有證據的項目。

## A 收尾

parser／RS／conditions 共154項測試全部通過（pytest，0.35秒）。修正兩個錯誤分類，及測試用排序後首條序列誤當指定股票的假設；價格精度斷言仍以指定輸入日期驗證。下一段只完成已定契約的協調器及CLI，預計工作量中等；精確剩餘額度仍不可得，保留完整驗證與提交餘裕。
