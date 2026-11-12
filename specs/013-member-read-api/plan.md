# Implementation Plan: 會員唯讀API

**Branch**: `feat/member-read-api` | **Date**: 2026-11-12

## Summary

api_views.py薄GET-only JSON adapter，明確錯誤與嚴格分頁。共用services.get_strategy_state捕捉同版history／run；report_services.report_for_run抽離原view供HTML與JSON使用。Django session與CSRF持續保護，不加入CORS／token。

## Technical Context

沿用Django與標準庫；login_not_required只跳過全域HTML redirect，由每個API共用wrapper fresh require_member認證，匿名返回401、停用拒絕。所有API wrapper需標記，不能單靠路徑前綴免認證。非法id用str路由再由service UUID解析JSON404；無新增依賴／migration。

## Constitution Check

BDD情境與獨立代理tests先RED，主代理實作。只輸出已確認共享欄位，不輸出私人draft／帳號email／憑證。共用版本與權限服務不私有跨模組引用；HTML依賴者與JSON一併回歸。資源紀錄見progress，無外部發布或手機交付假宣稱。

## Project Structure

webapp/api_views.py、report_services.py、services.py的StrategyState與get_strategy_state；views／report_views改用共用helper；urls.py；tests/test_member_read_api.py；scripts/smoke_web.py；本規格文件。

## Complexity Tracking

只做讀取；未加入跨原生App登入、寫入API、CORS／API tokens或Android UI。可新增明確API行為，但不暗改既有計算／通知。全域CSRF可能先於view拒絕非法POST，這是保留的保護。
