# Implementation Plan: 會員寫入API

**Branch**: `feat/member-write-api` | **Date**: 2026-11-13

## Summary

api_common公開response/error/member_methods，api_serializers共享Strategy／Run／Preview欄位，既有GET wrapper保留。api_write_views新路徑薄呼叫既有權限／版本service。bounded JSON parser精確keys、所有層duplicates／nonfinite／surrogate拒絕；csrf.failure保留HTML預設並對API回JSON。

## Technical Context

不加依賴／migration，Django session與CSRF middleware保留。使用request.read(limit+1)限讀，不只依Content-Length；先owner檢查再body／運算；JSON只限application/json UTF8。全域名稱驗證補控制字元／surrogate，錯誤只code/path，不回原值。session新增非機密app metadata。

## Constitution Check

代理依契約先新路徑404 RED，主代理實作；CSRF實際Client與HTTP驗證、競態及錯誤涵蓋。共用public helpers避免跨模組private引用，不新增權限例外；HTML與六GET依賴者回歸。資源見progress；未用平台額度問題停工或略測試。

## Project Structure

webapp/api_common.py、api_serializers.py、api_write_views.py、csrf.py；既有api_views改用共用helper；services名稱檢查、settings.base與urls；tests/test_member_write_api.py、smoke_web.py。

## Complexity Tracking

不新增OAuth／原生登入、通知目的地、真正傳輸或手機交付。POST路徑獨立於原GET列表，保留原非GET405契約；API草稿限定owner不是公開草稿端點。
