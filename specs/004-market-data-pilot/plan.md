# Implementation Plan: 台美真實行情研究增量

**Branch**: `feat/market-data-pilot` | **Date**: 2026-11-12 | **Spec**: [spec.md](spec.md)

## Summary

固定11個公開 FinMind 請求，原始位元組及 manifest 留本機；獨立匯入器核對指紋及來源後轉成 schema 2 研究快照，再重用003核心。原有 schema 1 與價格口徑維持相容。

## Technical Context

**Language/Version**: Python3.14.10，stdlib；pytest開發依賴沿用鎖檔。
**Storage**: `data/local/` 忽略目錄；原始 JSON、manifest、研究快照及報告。
**Testing**: 來源與匯入邊界採TDD；BDD驗收見spec，獨立假回應測試不連網；實際下載另記證據。
**Target Platform**: 本機CLI／Python套件，無登入、公開伺服器或外部通知。
**Performance Goals**: 單次11請求；按300次／小時的免費額度保守間隔12.1秒，不自動重試。
**Constraints**: 單回應20MiB；無金鑰；不覆寫；不購買；不把未確認價格調整當正式結果。
**Scale/Scope**: TW四股與TAIEX、US三股與QQQ／S&P500、台股交易日曆；不是全市場。

## Constitution Check

I：無憑證或對外共享；匯入路徑限定資料目錄、不可由manifest指定任意來源或讀取目錄外檔案。
II：來源失敗／改動／缺日／價格／歷史／回歸有測試；價格缺漏留給完整性gate，不假完成。
III–IV：fetch／importer／core各有明確API；研究格式版本化，通知／前端不參與計算。
V：設計、下載器、匯入與驗證分段提交，檢查差異，資料不進Git。
VI：本機增量尚未部署；不得宣稱CI/CD或手機已完成。
VII：資源評估與可恢復點見progress.md，保留整合／回歸／Git餘裕。
設計後複查無違反；正式產品要求均保留。

## Project Structure

- `src/daily_stock_report/market_data/fetch.py`：有界網路取得與來源紀錄。
- `src/daily_stock_report/market_data/importer.py`：純本機驗證、正規化與品質摘要。
- `models.py`／`snapshot.py`／`screen.py`：新增明示研究格式及歷史下限，舊格式不變。
- `cli.py`：薄命令介面；不讓screen隱藏下載。
- `tests/test_market_fetch.py`／`test_market_import.py`／`test_research_schema.py`／`test_market_cli.py`。
- 本目錄 research、data-model、contracts、quickstart、tasks、validation、progress。

## Complexity Tracking

不引入資料庫、供應商SDK或新服務；增加獨立研究格式是為了避免偽造上市日期或調整口徑。正式企業事件處理另立增量，不放寬既有正式口徑。
