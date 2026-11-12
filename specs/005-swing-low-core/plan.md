# Implementation Plan: 可配置低點比較研究核心

**Branch**: `feat/swing-low-core` | **Date**: 2026-11-12 | **Spec**: [spec.md](spec.md)

## Summary

純swings模組接受已驗證Market、獨立LowBar與明示參數；來源適配器從004同一批驗證後位元組取得min／Low，薄CLI輸出研究報告。採嚴格低點、完整搜尋窗口、固定候選排序，不改RS。

## Technical Context

Python3.14.10／stdlib／Fraction／既有pytest，無新依賴。原始資料只讀data/local；不下載、不保存策略。CLI及套件雙入口。
窗口限left/right1–20、radius0–20；只計必要日期，資料缺漏不補值。結果完全可重現。
TDD用手算低價、缺漏／截止／平手及輸入錯誤；BDD驗收見spec。真實資料證據另留validation.md。

## Constitution Check

I：無帳號／憑證／通知，不增加共享權限。
II：所有支援行為有正常及拒絕／不足情境；測試先red再實作。
III–IV：swings純核心不依賴來源；source adapter與CLI透過公開介面整合；價格口徑及選點都可追溯。
V：分支／文件／核心及整合按已驗證成果提交，原始資料排除。
VI：不宣稱已部署或完成CI/CD／App。
VII：資源及縮小策略見progress.md，預留回歸與Git。
設計後複查無原則例外；研究數值不冒充已核准正式預設。

## Project Structure

- `src/daily_stock_report/swings.py`：LowBar、SwingConfigurationError、compare_swing_lows。
- `market_data/importer.py`：共用單次驗證後的原始回應，build_research_low_input；不重抓資料。
- `cli.py`：swing-research命令，所有策略參數必填。
- `tests/test_swings.py`／`tests/test_market_swings.py`／`tests/test_swing_cli.py`。
- 本目錄spec／plan／research／data-model／contracts／quickstart／tasks／validation／progress。

## Complexity Tracking

維持單套件；只新增日最低價領域型別，不把close改當low。企業事件調整與正式策略選點UX留後續，不放寬研究警語。
