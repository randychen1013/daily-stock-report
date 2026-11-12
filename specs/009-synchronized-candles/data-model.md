# 009資料模型

Candle不可變date／open／high／low／close精確Fraction、available_at。合成生成只接受is_demo；日Low維持close×0.99，和既有預覽一致；真實資料取來源原始欄位，不能以close偽造OHLC。
ResearchCandleInput共用004來源指紋與截止；任一OHLC零值留缺漏，負數／非有限／不一致high-low拒絕。
ChartSource持有Snapshot及candles，來源變更指紋不符拒絕。JSON chart_version1、來源／截止／口徑、共用sessions及兩檔candles，最多1000日；coverage分缺價與已知上市前。
前端alignSeries補的是null位置，不是假價格；兩pane共用一個viewport與一次visibleEntries。縮放／平移後仍按同一session index定位。
