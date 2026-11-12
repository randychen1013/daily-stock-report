# Implementation Plan: 離線篩選核心

**Branch**: `feat/offline-screening-core` | **Date**: 2026-11-12 | **Spec**: [spec.md](spec.md)
**Input**: `specs/003-offline-screening-core/spec.md`；計分繼承 002。

## Summary

可安裝 Python 套件＋薄 CLI，固定快照驗證台美部分期間 RS、RS 線、SMA。快照、計分、排名、條件及批次分模組。無網路／帳號；低點未定稿不猜測，本增量不等於完整日用版本或 002 完成。

## Technical Context

**Language/Version**: Python 3.14.10，uv 已成功安裝；專案環境固定該版本並核實。
**Primary Dependencies**: 執行期僅標準庫 dataclasses／Fraction／Decimal／datetime／argparse；uv_build 建置、pytest 開發，uv.lock 固定解析版本。
**Storage**: 唯讀 JSON 快照，stdout 結果，無資料庫。
**Testing**: pytest 單元／模組／CLI 整合，計算與驗證 red→green，Given/When/Then 案例，無額外 BDD 框架。
**Target Platform**: macOS 本機；標準庫跨平台，Linux 留待 CI 實測。
**Project Type**: library + CLI 開發增量。
**Performance Goals**: 8 股、253 日示例可重現執行；無真實全市場時效承諾。
**Constraints**: 離線、精確分數、不可縮母體／使用未來資料。
**Scale/Scope**: TW／US 快照，小型固定示例及故障驗證。

## Constitution Check

依 v1.2.0，設計前後檢查皆無例外：

| 原則 | 落實與範圍 |
| --- | --- |
| I | 無服務／私人資料，嚴格驗輸入；未宣稱應用身分驗證 |
| II | 故事情境、計算／驗證先寫失敗測試，再實作及整合測試 |
| III | 一個 distribution，內部分模組與明確 API／錯誤契約 |
| IV | CLI 共用同核心，保存版本／截止／期間／權重 |
| V | 設計、測試、功能分段 Git，驗證後合併 main，無遠端發布 |
| VI | 本機測試＋build，無部署；手機及遠端測試／生產 CI/CD 仍待後續階段 |
| VII | 階段資源、資訊限制、縮小範圍及接續命令記於 progress.md；保留驗證與Git收尾餘裕 |

## Project Structure

### Documentation (this feature)

spec.md、plan.md、research.md、data-model.md、contracts/core-api.md、quickstart.md、tasks.md、checklists/requirements.md。

### Source Code (repository root)

```text
pyproject.toml / .python-version / uv.lock / README.md
src/daily_stock_report/
  __init__.py / models.py / snapshot.py / rs.py
  conditions.py / screen.py / demo.py / cli.py
tests/
  test_snapshot.py / test_rs.py / test_conditions.py
  test_screen.py / test_cli.py
scripts/check.sh
```

**Structure Decision**: 單一可安裝核心，模組契約互動；不先加 workspace／微服務。

## Execution Decisions

1. [data-model.md](data-model.md) 與 [contracts/core-api.md](contracts/core-api.md) 定義資料、API、錯誤及狀態。未知格式／版本／條件直接拒絕。
2. snapshot.py 建不可變模型並驗上市日曆、時區截止與資料可得時間；格式錯誤拒絕，來源缺漏由協調器標不完整。
3. rs.py 用 Fraction 精確計算，排序量化明確採 12 位半入；不採二進位浮點或 half-even。同分分組排序，不按顯示值。
4. conditions.py 只要求啟用條件需要的資料。screen.py 先驗母體／來源，再分市場排名，最後 AND；優先序依契約。
5. demo.py 產生虛構 weekday 日曆及八股；P現在=663，四段錨點=510／442／390／331.5，正好產生 30／50／70／100% 報酬。CLI 只管 I/O 與退出碼。
6. 原 .venv 更名保留，再建立 3.14 環境；本機 runtime／cache／環境不提交。
7. scripts/check.sh 執行 locked sync、pytest、build；README 記範圍、命令及後續，不建遠端或部署。

## Test Plan

- US1：H 邊界、精確歸一化、同分、N=0／1、過濾不改池、缺股／缺日／截短、截止／價格／版本拒絕。
- US2：RS 運算子門檻、RS 線低／等／高、252／253 差別、SMA 相等／不足、關閉條件不額外要求資料、AND 狀態。
- US3：示例／dump／screen roundtrip、退出碼、兩次一致、wheel 乾淨安裝後比對。
- 不測真實資料商、App 權限或外部投遞；不以本切片驗證宣稱這些已完成。

## Complexity Tracking

無原則例外。完整產品依賴持續保留於需求摘要。
