# Implementation Plan: 多條件組合預覽核心

**Branch**: `feat/combined-screening-preview` | **Date**: 2026-11-12 | **Spec**: [spec.md](spec.md)

## Summary

preview.py只組合既有screen與compare_swing_lows；不重排母體、不接受來源不明的已計算報告混接。Snapshot是同份市場／截止／口徑宣告；LowBar仍透過swings驗證。

## Technical Context

Python3.14.10、stdlib、既有pytest；無新依賴、網路或持久寫入。純Python套件API，後續CLI／設定頁另接。
TDD覆蓋AND、disabled、不完整市場、IPO排除、未知個股及版本／輸入不變；BDD情境見spec。真實樣本從004公共匯入API讀取，核對source snapshot ID及前後manifest雜湊，避免混批。

## Constitution Check

無憑證／權限擴充；來源與策略仍研究用途。單責任組合模組、高低階API分明，不影響原核心。行為有測試，原資料唯讀，分段Git記錄，資源邊界見progress。未部署，不宣稱CI/CD或手機完成。無例外。

## Project Structure

`src/daily_stock_report/preview.py`：SwingRule及preview；`tests/test_preview.py`：獨立情境。既有screen／swings不改。
本目錄spec／plan／research／data-model／contracts／quickstart／tasks／validation／progress。

## Complexity Tracking

不加入web框架／資料庫；先定預覽輸出及獨立API。缺行情調整、圖表與帳號不能以本模組替代。
