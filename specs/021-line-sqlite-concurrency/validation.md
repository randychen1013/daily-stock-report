# 021驗證

2026-11-13：原temporary實驗15次通過，保存portable main後pytest wrapper先missing script RED，再GREEN。完整scripts/check.sh 1405 Python＋9前端通過，Django check零問題、migration無漂移、sdist／wheel成功。wrapper最後補summary隱私斷言後另跑1項通過；15內部races不冒充15個pytest案例。

三種情境各5次，實際file SQLite contention（非注入）。每次正確恰1success＋1line_concurrent_update且單一connection／verified identity；錯誤恰1受控reauth結果＋1競爭、counter1或5（第五locked）、無activation、receipt保留。獨立協作代理核對原稿與port無material差異，測試另驗single JSON、獨立連線／兩次check、cleanup completed、無raw ID／password／body／signature或絕對路徑。CLI print前退出TemporaryDirectory，成功只回aggregate。

無production source／HTTP／DB模型變更，沒有新migration／provider呼叫，沿用020 HTTP驗證，不重跑未變更HTTP。test設定新tempDB，沒有動既有開發DB或8765（session95637）。SQLite3.53.1／DELETE已驗；PG／WAL／multiprocess／production hash成本未驗。無LINE真實接通／公開部署／通知。

此CLI與pytest是Git checkout內的開發檢查，不列入runtime wheel／sdist；建置成功不表示套件內附這些檢查檔。既有CI從checkout執行pytest，因此會納入。
