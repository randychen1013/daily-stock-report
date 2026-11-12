# Implementation Plan: 上下同步K線

**Branch**: `feat/synchronized-candles` | **Date**: 2026-11-12 | **Spec**: [spec.md](spec.md)

## Summary

精確Fraction Candle、demo共用生成器及原始OHLC匯入；登入保護chart_source／chart_views供JSON與頁面。原生Canvas兩圖使用同一viewport／calendar／cursor；ES module純狀態可獨立測試，不用外部CDN。

## Technical Context

Python既有Django／來源；Node24.22.3僅作前端檢查。官方SHA核對後裝在忽略的.local-tools，不改全域。CI用固定setup-node SHA與.node-version，無npm依賴。
OHLC、來源／API、前端狀態先red後green；Canvas渲染／模板先整合後語法／HTTP檢查，瀏覽器視覺功能停用，未做視覺驗收。

## Constitution Check

登入保護所有圖表資料，唯讀、不接收來源路徑，不改個人策略。資料與演算分開，demo低價同源；缺日／來源更新明示。CSP只開本站腳本、保留禁止inline及第三方；不宣稱正式行情或部署。資源、代理限制及驗證邊界見progress；Git按已驗證增量提交，無例外。

## Project Structure

candles.py；market_data/importer.py新Candle API；webapp/chart_source.py／chart_views.py／templates/webapp/chart*.html；static/webapp/chart-model.mjs／chart.mjs；scripts/check_frontend.sh；Python與Node測試、CI action更新。

## Complexity Tracking

不引入圖表SDK、npm依賴、交易功能或新的外部資料下載。現在來源最多1000日，後續正式母體／歷史分頁另做。
