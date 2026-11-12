# Implementation Plan: 成員設定保存與網頁

**Branch**: `feat/member-settings-web` | **Date**: 2026-11-12 | **Spec**: [spec.md](spec.md)

## Summary

Django5.2 LTS提供session／CSRF／密碼表單，Axes登入節流。純strategy_config定義嚴格設定；Django service同時檢查active user、owner、草稿期限及版本CAS。網頁只呼叫服務，不自行繞過權限。不啟用admin或公開註冊。

## Technical Context

Python3.14.10；Django5.2.19、Axes9.0.0、pytest-django4.14.0已鎖版。SQLite作本機開發與測試；部署需明示獨立路徑，正式儲存／hosting仍未部署。模板與CSS在套件內，無外部CDN、內嵌腳本或跨站寫入豁免。
純設定與持久化服務採TDD；框架設定／模板／HTTP整合先接通，再以真實Django test client及實際HTTP驗證，不宣稱這部分全部先red。使用者BDD見spec，拒絕與不足情境不省略。

## Constitution Check

I：身分由session決定，owner不取自提交內容；inactive／anonymous拒絕，超級使用者無跨人修改例外。共享不含email、密碼或外部憑證。
II：純設定、資料服務、HTTP／CSRF／節流／Cookie／舊版本及框架檢查；實際使用另記證據。
III–IV：核心、設定、持久化、視圖分工；只重用公共計算API，預設合成資料，結果版本可追溯。
V：檢查差異分段Git；DB、密碼及本機Key留忽略目錄。
VI：dev／test／production設定分開，正式缺key／host／build／DB拒絕啟動，HTTPS-only；尚未部署，CI/CD與手機另交付。
VII：資源估計與A/B/C完成點見progress，保留回歸與Git。大增量若超估先完成持久化安全邊界，不降低測試。
設計後無原則例外。

## Project Structure

strategy_config.py純設定；webapp/models.py及services.py所有權／交易；forms.py／views.py／templates及static網頁；evaluation.py公共計算來源橋接；settings/dev、test、production；manage.py及create_member命令。
測試test_strategy_config.py、test_settings_service.py、test_web.py及環境／來源測試。既有核心不改。

## Complexity Tracking

使用既有框架安全元件，避免自造密碼或session。資料庫CAS避免兩視窗覆寫，草稿單次claim避免重送。未就緒的行情不阻止保存合法參數，但明示清單未定。
