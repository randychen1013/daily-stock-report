# Implementation Plan: 三通知報表

**Branch**: `feat/notification-report-previews` | **Date**: 2026-11-12 | **Spec**: [spec.md](spec.md)

## Summary

純notifications/report.py建立不可變Report，對固定run metadata及結果驗證／組裝完整文本；formats.py以同文本轉成無收件人的MIME base64url、LINE每message5000 UTF16 units且每批最多5、Notion rich text2000 UTF16 units且每批最多100 blocks／小於500KB。Web service僅讀run並驗證保存digest，view／template呈現預覽，不接受目的地或發送參數。

## Technical Context

沿用Python標準庫email／base64／html及Django既有保護。分段逐code point累計UTF16，emoji不拆半；全部文字可還原。Notion採保守UTF16界線，實際JSON byte size分批。MIME不設定From／To，不是可直接投遞的完整請求。純Report immutable，格式每次新dict避免後續改寫。

## Constitution Check

先測試純報表／format RED，再實作；HTTP行為先案例再view。結果只引用固定run與原始設定版本，不改運算；缺資料不正常化為零。無secret／目的地、無新外部呼叫。資源估計見progress；正式投遞另做且需active owner及環境隔離。

## Project Structure

notifications/report.py、formats.py、__init__.py；webapp/report_views.py及模板／URL；tests/test_notification_reports.py、test_report_previews.py；smoke_web.py擴充；SpecKit文件。

## Complexity Tracking

不引入SDK、背景工作或外部服務；不加入自動重試，不把預覽標為送達。瀏覽器控制仍停用，實際HTTP與模板檢查有別於視覺驗收。
