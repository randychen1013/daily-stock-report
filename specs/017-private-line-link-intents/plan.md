# Implementation Plan: 私有LINE intent核心

**Branch**: `feat/private-line-link-intents` | **Date**: 2026-11-13

## Summary

三個provider-specific ORM models，owner-only ticket/state與signed intake service，共用016驗簽。code hash索引查找、15分鐘TTL、5/min與同kind替換；群組captured identity／actor比對。atomic claim與receipt、指紋去重／衝突rollback，沒有activation。

## Technical Context

沿用Django／SQLite，無新依賴；新0003 migration。user鎖先於intent鎖，nullable FK不在FOR UPDATE鎖集合（of=self），CAS再查owner／identity活性；鎖後取clock再查TTL。SQLite extended busy／locked以base error code判可重試，不用error字串猜。PG僅設計相容，本輪只驗SQLite。

## Constitution Check

BDD／代理tests先RED，主代理實作；私有資料不與Strategy序列化混合。每個service inputs／errors有contract，config與test隔離，不存秘密或rawcode。資源見progress，保留migration／回歸／Git。EGM互動workflow已退出，只用[設計筆記](../../docs/egm/line-link-intents-design.md)的文件結構參考，未聲稱人工Approved。

## Project Structure

line_models.py、models.py註冊與0003 migration；line_services.py；integrations/line.py新增公開config helper；settings.base/dev/production私有config；services.py extended SQLite重試修正；tests/test_line_link_intents.py與必要config／error案例；README／development-status與本規格。

## Complexity Tracking

只pending core，verified identity模型不提供啟用service；不新增公開route／CSRF exception／password reauth／delivery subscriptions。下輪須本人確認、fresh reauth與failure limit、撤銷與私有UI／HTTP，以及部署與真實LINE驗收。
