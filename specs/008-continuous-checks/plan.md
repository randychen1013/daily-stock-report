# Implementation Plan: 持續自動檢查準備

**Branch**: `chore/continuous-checks` | **Date**: 2026-11-12 | **Spec**: [spec.md](spec.md)

## Summary

.github/workflows/checks.yml定義GitHub-hosted Ubuntu job，僅contents:read、完整SHA固定actions、uv0.13.7及專案Python版本。每次PR／main push／手動執行原check.sh，再跑獨立HTTP煙霧。不配置部署或秘密。

## Technical Context

既有Python／Django／uv；無新依賴。prepare_web_smoke.py只接受明示新空development/demo目錄；check_web_http.sh探測空埠、啟動本次server並trap關閉；smoke_web.py限本機、等候最多10秒及核對環境／build ref。
TDD先驗證新狀態、拒絕覆寫及拒絕部署／真實來源；YAML及shell是可逆設定，採Ruby安全解析／sh -n／本機實際流程，不寫鏡像測試。GitHub尚未配置，不能宣稱遠端執行成功。

## Constitution Check

無外部憑證或資料發布；煙霧只合成資料、私密帳密。每步失敗即停止，版本由SHA識別。單一腳本跨本機／未來CI重用。Git分段紀錄，資源與代理限制見progress。完整CD及手機要求保留，無原則例外。

## Project Structure

.github/workflows/checks.yml；scripts/prepare_web_smoke.py、check_web_http.sh及smoke_web.py；tests/test_ci_smoke_setup.py；dev設定讀APP_BUILD_REF。既有業務邏輯不改。

## Complexity Tracking

不引入Docker、部署供應商或外部儲存。完整雲端執行及branch protection必須等目的地與授權提供。
