# Feature: 私人LINE v1 API

2026-11-13，feat/private-line-api。使用現有session＋CSRF給前端／未來手機client重用019行為，與共享選股讀取明確隔離。

## BDD

1. Given登入會員，When list/get連結，Then只取本人遮蔽DTO與分頁；別人或staff猜UUID仍拒絕，未登入GET JSON401。
2. Given有效channel，When exact JSON建立intent，Then201僅本次含完整message；GET不再含code，owner取消／查詢受保護。
3. Givenclaimed candidate，When exact password JSON confirm/revoke，Then走018單次確認／durable失敗限制／撤銷；沒有自行回填owner／verified或IDs。
4. Given無CSRF／未知key／重複JSONkey／錯編碼／非有限數／超界／非JSON／錯password型別，When寫入，Then拒絕固定JSON錯誤，無副作用／密碼echo。
5. Given既有策略API，When共用bounded JSON／分頁public helper，Then原URL與response不變，讀寫舊測試全回歸。

## Scope

只7個新端點、明確序列化、共用helpers，不改HTML或public callback的權限／豁免。錯誤codes沿用API v1，所有ServiceConflict409。API不公開raw LINE IDs、hash、server channel或password。TDD代理先route404 RED。phone原生登入與分發不在此單位，不稱App已完成。
