# CI/CD 與金鑰安全查核（2026-11-17）

查核者：Codex。範圍為程式／設定、可達 Git 歷史、本機行情憑證權限、GitHub／Railway 唯讀 API 與匿名 HTTPS；沒有修改線上服務、重設密碼、撤銷 key 或觸發部署。初查程式基準為 `7622c14`，期間平行階段已於 `b4ff49a` 修復 CI；收尾同步至 `main`／`0b6ef70`，並獨立重查外部結果。

## 結論

**沒有找到現用兩把行情 key 被提交到 Git 或由測試的公開網址提供的證據，但不能宣稱已證明絕對安全。收尾時 CI 已轉綠且同版自動部署成功；首次登入密碼變數仍殘留。** 以下將金鑰暴露、發布把關與可用性問題分開描述。

## 收尾重查（10:58 Asia/Taipei）

- GitHub API 確認 [run 44004950480](https://github.com/randychen1013/daily-stock-report/actions/runs/44004950480) 為 `completed / success`，對應 `b4ff49a8e8934c04319bb55f0934bed39ccba8ed`。
- Railway 唯讀確認 deployment `92788872-eb16-47ba-9d02-762f8c081395` 為 `SUCCESS`、實例 `RUNNING`，commit 與上述 CI 完全相同；前輪已證實此輪由 Wait for CI 自動部署。已驗證一次同版本 CI → CD 成功，不代表 staging／image 一致性或 rollback 已驗收。
- bootstrap 帳密變數重查仍存在；匿名 health／登入／兩個私有檔案路徑結果仍為下述 200／302／404。金鑰與其餘安全補強項沒有因此自動完成。

## 初查外部狀態（CI 修復前）

- GitHub API 確認 `randychen1013/daily-stock-report` 是 **private**。本機已有 `origin`；舊文件「無遠端」僅是歷史基線。
- 查得最近五筆 `main` push run 都是 `completed / failure`：`44002394844`（`1a5131b`）、`44001668591`（`7622c14`）、`43999459281`（`c300012`）、`43900978568`（`53f2561`）、`43900269407`（`901a483`）。[最新失敗 run](https://github.com/randychen1013/daily-stock-report/actions/runs/44002394844) 的名稱是 workflow 檔案路徑，建立／更新時間相同、`jobs=[]`，對應 commit 的 `check_runs=[]`；不能把等待約 100 秒推論成測試曾啟動。
- Railway 唯讀狀態確認 repo source 已綁定，production 內 `6601c783-85be-41c7-9538-894d9dff1584` 為 `SUCCESS`，實例 `RUNNING`、程式 `7622c14`；該版依部署交接為手動觸發。查詢當下 `1a5131b` 的新部署 `7be33e3f` 是 `WAITING`，並非另一個已成功上線的版本。只觀察到一個 production environment，未驗收 staging 發布鏈。
- 匿名 HTTPS 實測：`/healthz/` → `200` 且內容恰為 `{"status":"ok"}`，含 HSTS／CSP；`/screener/` → `302` 至登入；`/.env` 與 `/data/local/market-data-credentials/keys.json` → `404`。這些結果只代表所測路徑。
- Railway 變數只輸出存在與否：`CLOUD_BOOTSTRAP_USERNAME`／`CLOUD_BOOTSTRAP_PASSWORD` **仍存在**。未見名稱為 `FUGLE_API_KEY`／`MASSIVE_API_KEY`／`POLYGON_API_KEY`／`OPENAI_API_KEY`／`ANTHROPIC_API_KEY` 的變數；不等於 key 未在 Volume，前輪已搬入私有 `keys.json`。

## 金鑰保護與掃描證據

- 本機 `data/local/market-data-credentials/` 是 `0700`，`keys.json` 是 `0600`，兩者不受 Git 追蹤且被 ignore；`data/local` 也被 Docker context 排除。
- 掃描時點為 `1a5131b`：遍歷所有本機 refs 可達的 **141 個提交／1,074 個 blob（8,222,278 bytes）**，將現用兩個憑證只載入記憶體做精確比對，並掃描目前 tracked worktree；命中均為 **0**。另外 GitHub／AWS／Google／私鑰／Slack／OpenAI 常見格式候選均為 0。沒有輸出金鑰、片段或雜湊。
- 這不是所有歷史憑證的完整辨識器；不含不存在於本機的遠端 refs、已刪不可達物件、私人聊天、雲端歷史日誌、第三方副本或供應商使用紀錄。
- [acquisition_io.py](../../src/daily_stock_report/market_data/acquisition_io.py) 只接受本人持有、私有、非 symlink 的檔案；限定明確 HTTPS provider origin，透過 header 傳 key、禁止 redirect，拒絕反射 key 的回應落盤並遮蔽上游錯誤。相關測試本輪通過。
- CI workflow 只使用 demo，沒有 `secrets.*`、`pull_request_target` 或 artifact upload；`contents: read`、完整 SHA pin 與 `persist-credentials: false` 是已有保護。GitHub API 亦確認預設 token 為 read、不能批准 PR。

## 問題與處理狀態

以下保留原始發現，並標明平行階段 `b4ff49a` 已修復的 CI 問題；其他安全項目仍待處理。

| 優先順序 | 發現／證據 | 影響及建議 |
| --- | --- | --- |
| 已修復 | 原 `.github/workflows/checks.yml:21–23` 在 job-level `env` 使用 `runner.temp`；官方 context 表不允許此用法。 | 平行階段已改由第一個 step 使用 `$RUNNER_TEMP` 寫入 `$GITHUB_ENV` 並補回歸測試；本輪獨立重查遠端 CI success 與同版自動部署 SUCCESS。未關閉 Wait for CI。 |
| 優先 | Railway 仍有 bootstrap 密碼變數。`cloud_entrypoint.py:22–23` 只 pop 環境副本；父程序 `os.environ` 仍有值，migrate／collectstatic 亦先於 pop 執行（80–86 行）。 | 先由本人在 `/password/change/` 改成獨立強密碼，再刪兩個 bootstrap 變數。刪變數不會更改資料庫既有密碼。Gunicorn／scheduler／Caddy 的指定副本已移除，但不能聲稱整容器明文已消失。 |
| 中 | `cloud_entrypoint.py:20–34` 直接 `create_user()`，未呼叫 `validate_password()`。 | 可接受不符合既有 12 字元／常見密碼規則的初始化密碼。記憶體合成資料驗證 manager 接受短密碼、validator 拒絕；應補 fail-closed 驗證與不洩漏密碼的失敗測試。未檢查使用者實際密碼強度。 |
| 中 | `Dockerfile:13–18` 未使用 `uv.lock`，`pip install . "gunicorn>=23,<24"` 重新解析套件；CI 卻使用 `uv sync --locked`。 | 測過與部署的依賴可能不同，CI 也沒有 image build／container smoke。應鎖定含 Gunicorn 的部署依賴並測試實際 image。尚未做依賴漏洞掃描，不能宣稱無 CVE。 |
| 中（可用性） | Caddy → loopback Gunicorn；`security.py:8–12` 只讀 `REMOTE_ADDR`，`base.py:53–60` 對 username、IP 分別鎖定。 | 雲端請求共用代理 IP，單一來源的五次錯誤可讓所有使用者遇到 15 分鐘鎖定。應設計可信代理邊界與隔離測試；不可直接信任任意 X-Forwarded-For。未在線上故意觸發鎖定。 |
| 防禦強化 | Dockerfile 沒有 `USER`，Web／排程共用執行身分及憑證 Volume，基底 image 使用 mutable tags。 | Web runtime 若被攻破，`0600` 不能隔離同使用者或 root。應評估非 root、資料／key 最小可讀權限、固定 image digest，必要時分離抓取 worker；不是已入侵的證據。 |
| 防禦強化 | `.dockerignore` 未排除 `.env*`、`*.pem`／`*.key`、credentials JSON、`.aws`。 | 現行明示 COPY 不會將根目錄這些檔案放進 image，但其他本機 context 路徑應排除。未發現它們已進 image 的證據；Git ignore 已有多數對應規則。 |
| 偵測／待驗 | workflow 未加入 secret／dependency／image scan；branch protection／rulesets API 是 `403`，secret-scanning alerts API 是 `404`。 | 分支保護與 GitHub secret scanning 狀態**無法確認**，不能把無權限當成未開啟；需以具備適當權限的設定頁或 API 再驗。帳號 MFA、成員權限、key 使用量亦未驗。 |

## 平台事件的適用範圍

Railway 的 [2026-11-10 官方事件報告](https://blog.railway.com/p/incident-report-october-security-incident) 確認 10 月的攻擊涉及部分客戶環境變數，也包括少數 build histories 中的 sealed variables；sealed 不是雲端全面失陷的保證。依本專案交接，專案於 11/16 建立、行情 key 於 11/17 搬入，晚於該事件，**不能據此斷言本專案或這兩把 key 受影響**。本輪沒有證據支持緊急停站或認定 key 已被盜用。

## 驗證與下一步

本輪執行：

```sh
.venv/bin/pytest -q tests/test_cloud_deployment.py tests/test_web_environments.py tests/test_acquisition_io.py tests/test_web.py tests/test_ci_smoke_setup.py
```

結果 **131 passed in 4.12s**，不是全套回歸或 Linux runner／部署 image 驗證。另以不落盤的合成記憶體 probe 核對密碼 validator 與 axes filter 行為；唯讀掃描及外部 API／HTTPS 結果如上。稽核文件最後編輯後另執行 `git diff --check`。

後續先處理 bootstrap 密碼殘留，再補鎖檔／container gate／初始化密碼／代理鎖定及 staging／rollback 驗收。正式修復時同步規格與驗收測試。平行修復階段的全套 2,383 Python／33 JS／41 HTTP 與推送見交接；本輪自行執行的是上述 131 項及外部唯讀重查。本輪是查核，不新增產品要求，未改應用程式或 spec；稽核初版已由平行階段收錄於 `3af304c`，本次只本機提交最新查核補充，不額外推送或重啟服務。不可多代理同編工作樹或併發抓取行情。

官方依據：[GitHub context availability](https://docs.github.com/en/actions/reference/workflows-and-actions/contexts#context-availability)、[環境變數寫入](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands#setting-an-environment-variable)、[Railway Wait for CI](https://docs.railway.com/deployments/github-autodeploys)、[Railway variables](https://docs.railway.com/variables)。
