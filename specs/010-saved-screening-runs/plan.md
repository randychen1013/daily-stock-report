# Implementation Plan: 清單執行與歷史

**Branch**: `feat/saved-screening-runs` | **Date**: 2026-11-12 | **Spec**: [spec.md](spec.md)

## Summary

ScreeningRun以PROTECT FK綁定StrategyRevision，run_services負責本人版本驗證、計算、保存前重查、canonical JSON／SHA256與唯一去重。薄HTTP與CLI共用服務。頁面固定取載入時的同版history及run，避免讀取競態混版。

## Technical Context

沿用Python3.14／Django5.2／SQLite本機、evaluate_settings；無新增依賴。計算在交易外，保存交易內重新檢查。未就緒也保存，供後續判斷阻止投遞。

## Constitution Check

後端owner／active／CSRF／版本，所有會員唯讀而無staff例外。歷史不存憑證，結果與通道解耦。測試先確認缺少模型RED，再實作服務與HTTP；模板整合後實際HTTP驗證。資源預估見progress；代理額度受限由主代理接續，精確餘額不可讀。無外部投遞／雲端發布。

## Project Structure

webapp/models.py及0002 migration；run_services.py／run_views.py／3個templates；detail同版結果；management/commands/run_saved_strategies.py；tests/test_saved_runs.py；scripts/smoke_web.py。

## Complexity Tracking

無新服務、queue或cron。未提供fresh行情、歷史圖表快照、背景工作進度。不可變是應用介面契約，直接DB維護須營運權限。SQLite競爭回報可重試衝突，不承諾多主機排程。
