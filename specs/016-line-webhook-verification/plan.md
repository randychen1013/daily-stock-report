# Implementation Plan: LINE輸入驗證

**Branch**: `feat/line-webhook-verification` | **Date**: 2026-11-13

## Summary

integrations/line.py獨立標準庫模組，純HMAC先驗原body，再有限嚴格JSON與精確命令／source投影。frozen LineBindingEvent不在repr顯示private IDs或code，batch去重／衝突有界。

## Technical Context

hashlib／hmac／base64／json／dataclasses／re，無新依賴或Django耦合。raw body262144／events100為本專案限制；字串／float／duplicate／型別嚴格。dummy secret只在測試，真實secret尚未提供且不寫repo。

## Constitution Check

代理依契約先RED、主代理實作；來源需驗簽但不代表member授權。只有指定綁定命令被投影，無任意程式執行／普通聊天保存。API inputs／outputs／errors見contracts；資源與接續見progress，保留回歸／Git。

## Project Structure

integrations/__init__.py與line.py；tests/test_line_webhook.py；本spec與README／development-status。

## Complexity Tracking

不新增endpoint／CSRF例外／connection模型，先讓驗證邊界獨立完成。私有intent、持久replay保護及實際授權／外部連接屬後續，不能當已完成。
