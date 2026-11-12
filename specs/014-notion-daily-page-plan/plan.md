# Implementation Plan: Notion每日頁面計畫

**Branch**: `feat/notion-daily-page-plan` | **Date**: 2026-11-13

## Summary

Report加入frozen ReportStock／ReportSection及introduction，單一結構生成共同text；已有Report(subject,text)保留。notion_daily_page_plan產生無parent的page metadata、各市場table create及continuation rows，HTML預覽採同一sections資料。不得解析字串反推選股。

## Technical Context

純Python標準庫、既有Django；未新增SDK／migration。Notion官方create-page、block與append schema已核對；先建頁再append heading＋table，回應table id供續批使用，純計畫無實際request。

## Constitution Check

代理依契約先寫純plan測試並確認RED，主代理實作；HTML用既有權限與新preview斷言／HTTP。結果與管道解耦、未就緒明示、無憑證／目的地；資源預估見progress，保留完整回歸與Git。這不是Notion整合或正式資料交付。

## Project Structure

notifications/report.py擴充不可變結構及同一text renderer、notion_page.py／公開匯出；webapp/report_views與template新增每日頁面預覽；tests/test_notion_daily_page.py及既有report／HTTP測試；scripts/smoke_web.py。

## Complexity Tracking

不做connection／實際傳輸、queue、remote ids或重試執行；不改RS／低點結果。table create首批99資料列配header，其餘100分批，保守escaped JSON byte上限。
