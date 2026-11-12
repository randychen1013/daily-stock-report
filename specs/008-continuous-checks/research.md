# 008第一方查核

查核2026-11-12：[uv官方GitHub Actions整合](https://docs.astral.sh/uv/guides/integration/github/)列setup-uv9.0.0完整SHA與固定uv版本、按專案Python安裝；[checkout官方](https://github.com/actions/checkout)列7.0.1及較安全的fork處理；[GitHub安全說明](https://docs.github.com/en/code-security/tutorials/secure-your-organization/protect-against-threats)建議固定完整commit SHA。
本專案採checkout `3d3c42e5aac5ba805825da76410c181273ba90b1`、setup-uv `c771a70e6277c0a99b617c7a806ffedaca235ff9`，uv固定0.13.7；不持久保存git credential、不啟用cache或部署secrets，不用pull_request_target。
沒有remote、Docker、actionlint。Ruby可安全解析YAML，shell語法及本機等效執行另驗證；不將格式檢查稱為GitHub runtime或Linux執行證據。
