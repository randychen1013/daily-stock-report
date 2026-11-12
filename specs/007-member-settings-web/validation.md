# 007驗證證據

2026-11-12。Django5.2.19、Axes9.0.0、pytest-django4.14.0、Python3.14.10。

## 自動測試與套件

`sh scripts/check.sh`通過：**498項測試**、locked sync、Django check零問題、migration drift零變更、sdist及wheel建置。
365既有＋63純設定＋34服務＋22 HTTP＋9環境＋5來源評估。涵蓋active身分重查、他人／superuser修改拒絕、草稿私有、版本競爭、單次確認、過期、config變動、交易rollback、資料未定、CSRF／XSS／登入節流及來源隔離。
純設定先觀察missing-module red後green；服務測試先建立，代理額度中斷後主代理實作並通過34項。沒有保留服務pytest獨立red執行證據，不宣稱所有部分完成完整TDD循環。框架／模板採整合及HTTP驗證。
新乾淨虛擬環境離線安裝wheel及全部runtime依賴，從專案外確認site-packages，靜態資源／模板／migration均可用；實際Django client登入、預覽、確認與跨人唯讀／修改拒絕通過。

## 實際HTTP

本機127.0.0.1:8765的開發伺服器，以兩個本輪建立的測試帳號執行scripts/smoke_web.py：登入、CSRF、預覽、確認、重送409、他人讀200／寫403、私有草稿403、CSS及POST登出全部通過。
最新版重新啟動後再次通過；結果留忽略的data/local/web-development/http-smoke.json。開發DB/key／測試帳密均已確認被gitignore排除，帳密未輸出到工具回應或提交。
Work的瀏覽器控制設定停用，因此沒有瀏覽器視覺驗證，不以HTTP測試冒充實際畫面檢查。未繞過此設定。

## 部署check

以獨立暫存staging設定及隨機key執行check --deploy，exit0，僅security.W005／W021兩項：HSTS所有子網域及preload未開。這兩項需依真正hosting網域決定，沒有silence或宣稱正式部署完成；自動測試限制只能出現這兩項，其他問題會失敗。
Production DEBUG=False、HTTPS-only、安全Cookie、明示host／build／DB／static／environment，缺必要設定拒絕啟動；MD5僅test設定，dev／deployment沿用框架正式password hashers。

## 邊界

這是本機示範資料網頁，尚未公開部署。正式行情調整／全市場／授權、邀請信／帳號復原／MFA、Android、同步K線、每日排程、Gmail／Notion／LINE及遠端CI/CD仍未完成，不宣稱安全認證或正式多節點負載驗證。
