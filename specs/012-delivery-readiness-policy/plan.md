# Implementation Plan: 投遞政策

**Branch**: `feat/delivery-readiness-policy` | **Date**: 2026-11-12

## Summary

notifications/policy.py提供immutable Readiness、RetryPlan及兩個純決策API。資料檢查接受已通過保存完整性檢查的result、明確TW／US預期日與aware now；不推測日曆。重試分類接受已正規化的HTTP／傳送階段觀察、provider receipt、原retry key與原首次嘗試時間，回傳accepted／retry／verify／stop。

## Technical Context

標準庫datetime／email.utils／UUID，無依賴。固定最多5次，退避2**attempt秒、上限300；Retry-After優先較長值，只接受小於7天否則停止交由營運。LINE任何retry須同key且下一時間早於first+24h，不確定Gmail／Notion需verify。provider receipt只是API接受，非端到端送達。

## Constitution Check

先BDD／TDD，純政策不讀secret／DB／網路。無環境發布或收件人假設，不把前置條件通過當投遞完成。延用SpecKit模板、資源紀錄；預留回歸及Git。沒有新增外部依賴或下游已用此政策的假宣稱。

## Project Structure

notifications/policy.py，tests/test_delivery_policy.py，公開API匯出，specs/012與README／development-status說明。

## Complexity Tracking

無queue、worker、連結、排程或傳輸adapter。Gmail ambiguous需verify是本專案為避免重複的保守選擇，不宣稱Google API提供通用冪等保證。
