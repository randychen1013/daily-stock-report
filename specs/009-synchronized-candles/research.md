# 009設計與工具

圖表時間座標只用市場session index，不用各股票獨立現有bars，避免缺日使上下錯位。已知上市前另標；未知IPO不假裝新股。圖表獨立選基準，不保存策略。
[Node官方版本](https://nodejs.org/en/about/previous-releases)及[發行索引](https://nodejs.org/dist/index.json)查核2026-11-12：維護中v24 LTS最新24.22.3（11月10日）。本機Darwin arm64官方archive SHA256：1d64136c8a43d648d1b3bad10797a4c995b1ca032d2bde8799de43b37f058fe5；核對SHASUMS256後只取node二進位，不安裝npm或修改全域PATH。
[setup-node官方](https://github.com/actions/setup-node) v7 ref查核完整SHA949feb2413d6458794dcd2491c4babbbce0c15c1，讀.node-version，關閉package-manager-cache。
價格源仍沿用004限制；精確十進位字串供畫面轉數值顯示，核心Fraction計算不變。瀏覽器控制停用，Node狀態測試不代表Canvas畫面已視覺驗收。
