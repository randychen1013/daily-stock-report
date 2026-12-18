import test from 'node:test';
import assert from 'node:assert/strict';
import {
  ALLOWED_SCREENER_SORTS,
  adaptConfigForMarket,
  adjacentSymbols,
  alignSeries,
  computeRSLine,
  computeSMA,
  computeVolumeSMA,
  downloadWatchlistCsv,
  filterScreenerStocks,
  filterSectorOptions,
  formatPctChange,
  formatPrice,
  formatVolume,
  indexAt,
  makeViewport,
  pan,
  parseCsvDownloadFilename,
  parseScreenerUrlOverrides,
  partitionConfigFiltersForDom,
  sanitizeScreenerDraft,
  sortScreenerStocks,
  tradingViewUrl,
  visibleEntries,
  watchlistCsvEndpoint,
  zoom,
} from '../src/daily_stock_report/webapp/static/webapp/chart-model.mjs';

const days = ['2026-07-29', '2026-07-30', '2026-07-31', '2026-08-03'];
const bar = date => ({date, open:'100', high:'102', low:'99', close:'101'});

test('missing sessions stay empty on the shared market calendar', () => {
  const stock = alignSeries(days, [bar(days[0]),bar(days[2])]);
  const benchmark = alignSeries(days, days.map(bar));
  const frame = visibleEntries(days, stock, benchmark, makeViewport(days.length));
  assert.deepEqual(frame.map(row=>row.date), days);
  assert.equal(frame[1].stock, null);
  assert.equal(frame[1].benchmark.date, days[1]);
  assert.equal(frame[2].stock.date, frame[2].benchmark.date);
});
test('rejects duplicated, unordered or nonmarket dates', () => {
  assert.throws(()=>alignSeries(days,[bar(days[0]),bar(days[0])]), RangeError);
  assert.throws(()=>alignSeries(days,[bar('2026-08-01')]), RangeError);
  assert.throws(()=>alignSeries([...days].reverse(),[]), RangeError);
});
test('invalid OHLC and nonfinite numbers never turn into candles', () => {
  for (const value of [0,-1,'NaN','Infinity',true,null])
    assert.throws(()=>alignSeries(days,[{...bar(days[0]),low:value}]), RangeError);
  assert.throws(()=>alignSeries(days,[{...bar(days[0]),low:'101'}]), RangeError);
});
test('pan clamps at either end without changing visible count', () => {
  const initial=makeViewport(253,80);
  assert.equal(initial.first,173);
  assert.equal(pan(initial,-999).first,0);
  assert.equal(pan(initial,999).first,173);
  assert.equal(pan(initial,-10).count,80);
  assert.equal(initial.first,173);
});
test('zoom preserves cursor date while sharing one viewport', () => {
  const initial=pan(makeViewport(253,80),-40);
  const before=indexAt(initial,.5);
  const after=zoom(initial,.5,.5);
  assert.equal(after.count,40);
  assert.ok(Math.abs(indexAt(after,.5)-before)<=1);
});
test('zoom limits and short histories never create invalid ranges', () => {
  assert.equal(zoom(makeViewport(253),.0001).count,10);
  assert.equal(zoom(makeViewport(253),100).count,253);
  assert.deepEqual(makeViewport(4),{total:4,first:0,count:4});
  assert.equal(zoom(makeViewport(4),.5).count,4);
});
test('cursor clamps to the same visible dates on both panes', () => {
  const view=makeViewport(253,80);
  assert.equal(indexAt(view,-1),173);
  assert.equal(indexAt(view,2),252);
});
test('mismatched series and invalid viewport values are rejected', () => {
  assert.throws(()=>makeViewport(0),RangeError);
  assert.throws(()=>zoom(makeViewport(20),0),RangeError);
  assert.throws(()=>visibleEntries(days,[],[],makeViewport(4)),RangeError);
});
test('small positive quotes are never displayed as a fabricated zero', () => {
  assert.notEqual(formatPrice(0.0000000123),'0');
  assert.match(formatPrice(0.0000000123),/e-8/);
  assert.equal(formatPrice(100.5),'100.5');
});

test('computeSMA respects gap nulls and exact trailing window', () => {
  const s = [
    { close: 10 },
    { close: 20 },
    { close: 30 },
    null,
    { close: 50 },
    { close: 60 },
    { close: 70 },
  ];
  assert.deepEqual(computeSMA(s, 3), [null, null, 20, null, null, null, 60]);
});

test('computeRSLine preserves missing bars as null without bridging', () => {
  const stock = [{ close: 200 }, null, { close: 300 }];
  const bench = [{ close: 100 }, { close: 100 }, { close: 150 }];
  assert.deepEqual(computeRSLine(stock, bench), [2, null, 2]);
});

test('filterScreenerStocks and sortScreenerStocks handle sector, presets and query', () => {
  const stocks = [
    { symbol: '3017', name: '奇鋐', strong_match: true, rs_new_high: true, aligned: true, eff_pr: 94, sector_ids: ['tw_thermal'], sector_names: ['散熱與熱管理'], exchange: '上市' },
    { symbol: '2344', name: '華邦電', strong_match: false, rs_new_high: true, aligned: false, eff_pr: 78, sector_ids: ['tw_memory'], sector_names: ['記憶體'], exchange: '上市' },
    { symbol: '3324', name: '雙鴻', strong_match: true, rs_new_high: true, aligned: true, eff_pr: 97, sector_ids: ['tw_thermal'], sector_names: ['散熱與熱管理'], exchange: '上櫃' },
  ];
  const thermalStrong = sortScreenerStocks(
    filterScreenerStocks(stocks, { mode: 'strong', sectorId: 'tw_thermal' }),
    'strong_pr',
  );
  assert.deepEqual(thermalStrong.map(r => r.symbol), ['3324', '3017']);
  assert.deepEqual(filterScreenerStocks(stocks, { mode: 'all', query: '華邦' }).map(r => r.symbol), ['2344']);
  assert.equal(tradingViewUrl('TW', '3324', '上櫃'), 'https://www.tradingview.com/chart/?symbol=TPEX%3A3324');
  assert.equal(tradingViewUrl('US', 'NVDA', 'Nasdaq'), 'https://www.tradingview.com/chart/?symbol=NASDAQ%3ANVDA');
});

test('independent closing-price MA filters preserve unknown and strict false values', () => {
  const rows = [
    {symbol:'A', close_above_sma50:true, close_above_sma150:false, indicators:{rsi14:65}},
    {symbol:'B', close_above_sma50:false, close_above_sma150:true, indicators:{rsi14:45}},
    {symbol:'C', close_above_sma50:null, close_above_sma150:null, indicators:{rsi14:null}},
  ];
  assert.deepEqual(filterScreenerStocks(rows,{mode:'all',filters:[{key:'close_above_sma50',op:'true'}]}).map(r=>r.symbol),['A']);
  assert.deepEqual(filterScreenerStocks(rows,{mode:'all',filters:[{key:'close_above_sma50',op:'false'}]}).map(r=>r.symbol),['B']);
  assert.deepEqual(filterScreenerStocks(rows,{mode:'all',filters:[{key:'close_above_sma50',op:'unknown'}]}).map(r=>r.symbol),['C']);
  assert.deepEqual(filterScreenerStocks(rows,{mode:'all',filters:[{key:'rsi14',op:'gte',value:50}]}).map(r=>r.symbol),['A']);
  assert.equal(filterScreenerStocks(rows,{mode:'all',filters:[{key:'rsi14',op:'gte',value:'oops'}]}).length,0);
});

test('multiple conditions intersect without coercing zero, false or missing values', () => {
  const rows = [
    {symbol:'A',pr:80,sample_pr:null,eff_pr:80,indicators:{macd_histogram:0,breakout_20:true}},
    {symbol:'B',pr:null,sample_pr:95,eff_pr:95,indicators:{macd_histogram:2,breakout_20:true}},
    {symbol:'C',pr:90,sample_pr:null,eff_pr:90,indicators:{macd_histogram:null,breakout_20:false}},
  ];
  assert.deepEqual(filterScreenerStocks(rows,{mode:'all',filters:[{key:'pr',op:'known'},{key:'macd_histogram',op:'gte',value:0}]}).map(r=>r.symbol),['A']);
  assert.deepEqual(filterScreenerStocks(rows,{mode:'all',filters:[{key:'eff_pr',op:'gt',value:80},{key:'breakout_20',op:'true'}]}).map(r=>r.symbol),['B']);
});

test('clearing a chart cancels visible stale data even when a frame was already queued', async () => {
  const {createSyncChartController} = await import('../src/daily_stock_report/webapp/static/webapp/chart-renderer.mjs');
  const savedWindow = globalThis.window, savedRaf = globalThis.requestAnimationFrame;
  const queue=[];
  globalThis.window={devicePixelRatio:1,addEventListener(){},removeEventListener(){}};
  globalThis.requestAnimationFrame=callback=>queue.push(callback);
  const makeCanvas=()=>{
    const messages=[],calls=[];
    const context={setTransform(){},clearRect(){calls.push('clear');},fillRect(){calls.push('rect');},fillText(text){messages.push(text);},beginPath(){},moveTo(){},lineTo(){},stroke(){},save(){},restore(){},setLineDash(){}};
    return {messages,calls,getBoundingClientRect:()=>({width:400,height:200,left:0}),getContext:()=>context,addEventListener(){},removeEventListener(){}};
  };
  const top=makeCanvas(),bottom=makeCanvas();let frames=0;
  try{
    const controller=createSyncChartController({stockCanvas:top,subCanvas:bottom,onDrawFrame:()=>frames++});
    const candles=alignSeries(days,days.map(bar));
    controller.setSeries({sessions:days,stock:candles,benchmark:candles});
    controller.clear('沒有符合條件的標的');
    while(queue.length)queue.shift()();
    assert.equal(frames,0);
    assert.equal(top.messages.at(-1),'沒有符合條件的標的');
    assert.equal(bottom.messages.at(-1),'沒有符合條件的標的');
    controller.setSeries({sessions:days,stock:candles,benchmark:candles});
    while(queue.length)queue.shift()();
    assert.equal(frames,1);
    const previous=bottom.calls.length;
    controller.updateOptions({showSubPane:false});
    while(queue.length)queue.shift()();
    assert.equal(bottom.calls.length,previous);
    assert.equal(frames,2);
    controller.destroy();
  }finally{globalThis.window=savedWindow;globalThis.requestAnimationFrame=savedRaf;}
});

test('formatVolume, alignSeries volume rules, and computeVolumeSMA behave accurately', () => {
  assert.equal(formatVolume(null), '—');
  assert.equal(formatVolume(undefined), '—');
  assert.equal(formatVolume(-1), '—');
  assert.equal(formatVolume(850), '850');
  assert.equal(formatVolume(125000), '12.5萬');
  assert.equal(formatVolume(234000000), '2.34億');

  const aligned = alignSeries(days, [
    {...bar(days[0]), volume: '1000', source_ohlcv: true, source_volume: true},
    {...bar(days[1]), volume: 2000, source_ohlcv: true, source_volume: false},
    {...bar(days[2]), volume: 0, source_ohlcv: false, source_volume: false},
    {...bar(days[3]), volume: 3000, source_ohlcv: true, source_volume: true},
  ]);
  assert.equal(aligned[0].volume, 1000);
  assert.equal(aligned[1].volume, null);
  assert.equal(aligned[2].volume, null);
  assert.equal(aligned[3].volume, 3000);

  const fractional = alignSeries(days, [
    {...bar(days[0]), volume: 0.031674, source_ohlcv: true, source_volume: true},
    {...bar(days[1]), volume: 0, source_ohlcv: true, source_volume: true},
    {...bar(days[2]), volume: 0.031674, source_ohlcv: true, source_volume: false},
    {...bar(days[3]), volume: 4e-6, source_ohlcv: true, source_volume: true},
  ]);
  assert.equal(fractional[0].volume, 0.031674);
  assert.equal(fractional[1].volume, 0);
  assert.equal(fractional[2].volume, null);
  assert.equal(fractional[3].volume, 4e-6);

  const continuous = alignSeries(days, [
    {...bar(days[0]), volume: 100, source_volume: true},
    {...bar(days[1]), volume: 200, source_volume: true},
    {...bar(days[2]), volume: null, source_volume: false},
    {...bar(days[3]), volume: 400, source_volume: true},
  ]);
  assert.deepEqual([...computeVolumeSMA(continuous, 2)], [null, 150, null, null]);

  const full = alignSeries(days, [
    {...bar(days[0]), volume: 100, source_volume: true},
    {...bar(days[1]), volume: 200, source_volume: true},
    {...bar(days[2]), volume: 300, source_volume: true},
    {...bar(days[3]), volume: 400, source_volume: true},
  ]);
  assert.deepEqual([...computeVolumeSMA(full, 2)], [null, 150, 250, 350]);
});

test('filterScreenerStocks supports kind filtering for stocks, ETFs/ETPs, fund_other, emerging, and equity_eff_pr', () => {
  const rows = [
    {symbol: '2330', kind: 'common_stock', name: '台積電', eff_pr: 90, equity_eff_pr: 94},
    {symbol: '0050', kind: 'etf', name: '元大台灣50', eff_pr: 95, equity_eff_pr: null},
    {symbol: 'GLD', kind: 'etv', name: 'SPDR Gold', eff_pr: 88, equity_eff_pr: null},
    {symbol: 'FNGS', kind: 'etn', name: 'FANG+ ETN', eff_pr: 85, equity_eff_pr: null},
    {symbol: 'CLM', kind: 'fund', name: 'Cornerstone Fund', eff_pr: 60, equity_eff_pr: null},
    {symbol: 'PFFA', kind: 'pfd', name: 'Preferred ETF', eff_pr: 50, equity_eff_pr: null},
    {symbol: '7924', kind: 'emerging', name: 'TLC-KY', eff_pr: null, equity_eff_pr: null},
    {symbol: 'LEGACY', name: '舊格式個股', eff_pr: 75, equity_eff_pr: 78},
  ];
  assert.deepEqual(filterScreenerStocks(rows, {mode: 'all'}).map(r => r.symbol), ['2330', '0050', 'GLD', 'FNGS', 'CLM', 'PFFA', '7924', 'LEGACY']);
  assert.deepEqual(filterScreenerStocks(rows, {mode: 'all', kind: 'stock'}).map(r => r.symbol), ['2330', 'LEGACY']);
  assert.deepEqual(filterScreenerStocks(rows, {mode: 'all', kind: 'etf'}).map(r => r.symbol), ['0050', 'GLD', 'FNGS']);
  assert.deepEqual(filterScreenerStocks(rows, {mode: 'all', kind: 'fund_other'}).map(r => r.symbol), ['CLM', 'PFFA']);
  assert.deepEqual(filterScreenerStocks(rows, {mode: 'all', kind: 'emerging'}).map(r => r.symbol), ['7924']);
  assert.deepEqual(filterScreenerStocks(rows, {mode: 'all', kind: 'common_stock'}).map(r => r.symbol), ['2330']);
  assert.deepEqual(
    filterScreenerStocks(rows, {mode: 'all', filters: [{key: 'equity_eff_pr', op: 'gte', value: 80}]}).map(r => r.symbol),
    ['2330'],
  );
  assert.equal(tradingViewUrl('TW', '7924', '興櫃'), 'https://www.tradingview.com/chart/?symbol=7924');
  assert.equal(tradingViewUrl('US', 'GLD', 'NYSE Arca'), 'https://www.tradingview.com/chart/?symbol=AMEX%3AGLD');
});

test('chart controller renders logarithmic price scale and standalone volume subpane', async () => {
  const {createSyncChartController} = await import('../src/daily_stock_report/webapp/static/webapp/chart-renderer.mjs');
  const savedWindow = globalThis.window, savedRaf = globalThis.requestAnimationFrame;
  const queue = [];
  globalThis.window = {devicePixelRatio: 1, addEventListener(){}, removeEventListener(){}};
  globalThis.requestAnimationFrame = callback => queue.push(callback);
  const makeCanvas = () => {
    const texts = [], rects = [];
    const context = {
      setTransform(){}, clearRect(){}, beginPath(){}, moveTo(){}, lineTo(){}, stroke(){}, save(){}, restore(){}, setLineDash(){},
      fillRect(x, y, w, h){ rects.push([x, y, w, h]); },
      fillText(text){ texts.push(String(text)); },
      measureText(text){ return {width: String(text).length * 6}; },
    };
    return {texts, rects, getBoundingClientRect: () => ({width: 500, height: 240, left: 0}), getContext: () => context, addEventListener(){}, removeEventListener(){}};
  };
  const top = makeCanvas(), bottom = makeCanvas();
  const drawn = [];
  try {
    const controller = createSyncChartController({stockCanvas: top, subCanvas: bottom, onDrawFrame: info => drawn.push(info)});
    const candles = alignSeries(days, [
      {date: days[0], open: '10', high: '12', low: '9', close: '11', volume: 100000, source_volume: true},
      {date: days[1], open: '11', high: '20', low: '10', close: '19', volume: 250000, source_volume: true},
      {date: days[2], open: '19', high: '50', low: '18', close: '48', volume: 400000, source_volume: true},
      {date: days[3], open: '48', high: '100', low: '45', close: '95', volume: 800000, source_volume: true},
    ]);
    const volSma = computeVolumeSMA(candles, 2);
    controller.setSeries({sessions: days, stock: candles, benchmark: candles, volumeSma: volSma, benchVolumeSma: volSma, scaleMode: 'log', showVolume: true, subMode: 'volume'});
    while (queue.length) queue.shift()();
    assert.equal(drawn.length, 1);
    assert.equal(drawn[0].volumeSmaValue, 600000);
    assert.ok(top.rects.length > 0);
    assert.ok(bottom.rects.length > 0);
    const yLabels = top.texts.slice(0, 4).map(Number);
    assert.ok(yLabels.every(n => Number.isFinite(n) && n > 0));
    assert.ok(Math.abs((yLabels[1] / yLabels[0]) - (yLabels[2] / yLabels[1])) < 0.02);
    assert.ok(top.texts.some(t => t.includes('量 80萬')));
    assert.ok(bottom.texts.some(t => t.includes('86.4萬')));
    controller.updateOptions({scaleMode: 'linear', subMode: 'benchmark'});
    while (queue.length) queue.shift()();
    assert.equal(drawn.length, 2);
    controller.destroy();
  } finally {
    globalThis.window = savedWindow;
    globalThis.requestAnimationFrame = savedRaf;
  }
});

test('filterScreenerStocks handles Minervini SMA200 rising and 52w high/low distance conditions', () => {
  const rows = [
    {
      symbol: '2330',
      indicators: {
        sma200_rising_1m: true,
        above_52w_low_25pct: true,
        within_52w_high_25pct: true,
        pct_above_52w_low: 42.5,
        pct_below_52w_high: 6.0,
      },
    },
    {
      symbol: '2317',
      indicators: {
        sma200_rising_1m: false,
        above_52w_low_25pct: true,
        within_52w_high_25pct: false,
        pct_above_52w_low: 30.0,
        pct_below_52w_high: 28.5,
      },
    },
    {
      symbol: '7924',
      indicators: {
        sma200_rising_1m: null,
        above_52w_low_25pct: null,
        within_52w_high_25pct: null,
        pct_above_52w_low: null,
        pct_below_52w_high: null,
      },
    },
  ];
  assert.deepEqual(
    filterScreenerStocks(rows, {
      mode: 'all',
      filters: [
        {key: 'sma200_rising_1m', op: 'true'},
        {key: 'above_52w_low_25pct', op: 'true'},
        {key: 'within_52w_high_25pct', op: 'true'},
      ],
    }).map(r => r.symbol),
    ['2330'],
  );
  assert.deepEqual(
    filterScreenerStocks(rows, {
      mode: 'all',
      filters: [{key: 'sma200_rising_1m', op: 'unknown'}],
    }).map(r => r.symbol),
    ['7924'],
  );
  assert.deepEqual(
    filterScreenerStocks(rows, {
      mode: 'all',
      filters: [{key: 'pct_below_52w_high', op: 'lte', value: 25}],
    }).map(r => r.symbol),
    ['2330'],
  );
});

test('adjacentSymbols and sanitizeScreenerDraft support dock navigation and corrupt-safe drafts', () => {
  const list = [{symbol: '2330'}, {symbol: '2317'}, {symbol: '2454'}];
  assert.deepEqual(adjacentSymbols(list, '2317'), {prev: '2330', next: '2454', index: 1, total: 3});
  assert.deepEqual(adjacentSymbols(list, '2330'), {prev: null, next: '2317', index: 0, total: 3});
  assert.deepEqual(adjacentSymbols(list, '2454'), {prev: '2317', next: null, index: 2, total: 3});
  assert.deepEqual(adjacentSymbols(list, 'UNKNOWN'), {prev: null, next: null, index: -1, total: 3});
  assert.deepEqual(adjacentSymbols([], '2330'), {prev: null, next: null, index: -1, total: 0});

  const clean = sanitizeScreenerDraft({
    sector_id: 'sec-1',
    kind: 'stock',
    mode: 'rs_high',
    sort_by: 'rs_gain_desc',
    filters: [{key: 'eff_pr', op: 'gte', value: 85}, {bad: true}, {key: 'aligned', op: 'invalid'}, {key: 'sma200_rising_1m', op: 'true', value: 'ignored'}],
    dual: false,
    scale_mode: 'log',
    show_volume: false,
    bars: 1000,
    sub_mode: 'rs_and_bench',
    lock_lower: false,
    lower_symbol: '0050',
    rs_compare: {benchmark: 'TAIEX', first: '2026-10-01', second: '2026-11-16', min_gain_pct: '5', require_non_decline: true},
  });
  assert.equal(clean.mode, 'rs_high');
  assert.equal(clean.sort_by, 'rs_gain_desc');
  assert.equal(clean.bars, 1000);
  assert.equal(clean.sub_mode, 'rs_and_bench');
  assert.equal(clean.filters.length, 2);
  assert.equal(clean.filters[1].value, undefined);
  assert.equal(clean.rs_compare.benchmark, 'TAIEX');
  assert.equal(clean.rs_compare.min_gain_pct, 5);
  assert.equal(clean.rs_compare.require_non_decline, true);
  assert.equal(clean.lock_lower, false);
  assert.equal(clean.lower_symbol, '0050');
  assert.equal(sanitizeScreenerDraft('not-an-object'), null);

  assert.deepEqual(
    sortScreenerStocks(
      [{symbol: 'A', eff_pr: 99}, {symbol: 'B', eff_pr: 50}, {symbol: 'C', eff_pr: 80}],
      'rs_gain_desc',
      {A: 1.5, B: 12.4, C: null},
    ).map(r => r.symbol),
    ['B', 'A', 'C'],
  );
});

test('touch gestures prioritize vertical scroll unless horizontal drag or touchPanLock', async () => {
  const {createSyncChartController} = await import('../src/daily_stock_report/webapp/static/webapp/chart-renderer.mjs');
  const savedWindow = globalThis.window, savedRaf = globalThis.requestAnimationFrame;
  const queue = [];
  globalThis.window = {devicePixelRatio: 1, addEventListener(){}, removeEventListener(){}};
  globalThis.requestAnimationFrame = callback => queue.push(callback);
  const makeCanvas = () => {
    const listeners = {};
    const captures = [];
    const context = {
      setTransform(){}, clearRect(){}, beginPath(){}, moveTo(){}, lineTo(){}, stroke(){}, save(){}, restore(){}, setLineDash(){},
      fillRect(){}, fillText(){}, measureText: text => ({width: String(text).length * 6}),
    };
    return {
      listeners,
      captures,
      getBoundingClientRect: () => ({width: 360, height: 220, left: 0}),
      getContext: () => context,
      addEventListener(type, fn){ listeners[type] = fn; },
      removeEventListener(){},
      setPointerCapture(id){ captures.push(id); },
      hasPointerCapture(id){ return captures.includes(id); },
      releasePointerCapture(id){ const i = captures.indexOf(id); if (i >= 0) captures.splice(i, 1); },
    };
  };
  const top = makeCanvas(), bottom = makeCanvas();
  const drawn = [];
  try {
    const controller = createSyncChartController({stockCanvas: top, subCanvas: bottom, defaultBars: 20, onDrawFrame: info => drawn.push(info)});
    const sessions = Array.from({length: 40}, (_, idx) => `2026-08-${String(idx + 1).padStart(2, '0')}`).map((_, i) => {
      const d = new Date(Date.UTC(2026, 7, 3 + i));
      return d.toISOString().slice(0, 10);
    });
    const stock = alignSeries(sessions, sessions.map(d => ({date: d, open: '100', high: '105', low: '95', close: '102', volume: 1000})));
    controller.setSeries({sessions, stock, benchmark: stock, scaleMode: 'linear', showVolume: false});
    while (queue.length) queue.shift()();
    const initialFirst = drawn.at(-1).view.first;

    // 1. Vertical touch drag should cancel drag, skip capture, avoid panning, and avoid redraws.
    top.listeners.pointerdown({pointerId: 1, pointerType: 'touch', button: 0, clientX: 200, clientY: 100});
    assert.deepEqual(top.captures, []);
    top.listeners.pointermove({pointerId: 1, pointerType: 'touch', clientX: 202, clientY: 135});
    assert.equal(queue.length, 0);
    top.listeners.pointerup({pointerId: 1, pointerType: 'touch', clientX: 202, clientY: 135});
    assert.equal(drawn.length, 1);

    // 2. Horizontal touch drag (>10px and >1.4 * |dy|) captures and pans chart into earlier bars.
    top.listeners.pointerdown({pointerId: 2, pointerType: 'touch', button: 0, clientX: 120, clientY: 100});
    top.listeners.pointermove({pointerId: 2, pointerType: 'touch', clientX: 220, clientY: 103});
    assert.deepEqual(top.captures, [2]);
    while (queue.length) queue.shift()();
    assert.ok(drawn.at(-1).view.first < initialFirst);
    top.listeners.pointerup({pointerId: 2, pointerType: 'touch', clientX: 220, clientY: 103});

    // 3. touchPanLock: true activates capture immediately on touch pointerdown.
    controller.updateOptions({touchPanLock: true});
    while (queue.length) queue.shift()();
    top.listeners.pointerdown({pointerId: 4, pointerType: 'touch', button: 0, clientX: 220, clientY: 100});
    assert.deepEqual(top.captures, [4]);
    top.listeners.pointerup({pointerId: 4, pointerType: 'touch', clientX: 220, clientY: 100});

    // 4. Tap (<8px movement) updates hover crosshair readout without panning.
    controller.updateOptions({touchPanLock: false});
    while (queue.length) queue.shift()();
    const drawsBeforeTap = drawn.length;
    const firstBeforeTap = drawn.at(-1).view.first;
    top.listeners.pointerdown({pointerId: 3, pointerType: 'touch', button: 0, clientX: 90, clientY: 100});
    top.listeners.pointerup({pointerId: 3, pointerType: 'touch', clientX: 92, clientY: 101});
    while (queue.length) queue.shift()();
    assert.equal(drawn.length, drawsBeforeTap + 1);
    assert.equal(drawn.at(-1).view.first, firstBeforeTap);

    controller.destroy();
  } finally {
    globalThis.window = savedWindow;
    globalThis.requestAnimationFrame = savedRaf;
  }
});

test('adaptConfigForMarket preserves shared rules across TW/US while adapting market-specific fields', () => {
  const twConfig = sanitizeScreenerDraft({
    kind: 'stock',
    mode: 'aligned',
    sector_id: 'tw_pcb',
    exchange: '上市',
    sort_by: 'rs_gain_desc',
    pr_scope: 'sample',
    dual: true,
    lock_lower: true,
    lower_symbol: 'IX0001',
    scale_mode: 'log',
    bars: 126,
    filters: [
      {key: 'eff_pr', op: 'gte', value: 85},
      {key: 'sma200_rising_1m', op: 'true'},
      {key: 'exchange', op: 'eq', value: '上市'},
    ],
    rs_compare: {benchmark: 'IX0001', first: '2026-07-30', second: '2026-11-06', min_gain_pct: 5, require_non_decline: true},
  });

  const adaptedUs = adaptConfigForMarket(twConfig, {
    defaultBenchmark: 'QQQ',
    validSectorIds: new Set(['us_ai_compute']),
    validExchanges: new Set(['NASDAQ', 'NYSE']),
    validSymbols: new Set(['QQQ', 'NVDA', 'AVGO']),
  });
  assert.equal(adaptedUs.sector_id, '');
  assert.equal(adaptedUs.exchange, '');
  assert.equal(adaptedUs.lower_symbol, 'QQQ');
  assert.equal(adaptedUs.rs_compare.benchmark, 'QQQ');
  assert.equal(adaptedUs.rs_compare.first, '2026-07-30');
  assert.equal(adaptedUs.rs_compare.min_gain_pct, 5);
  assert.deepEqual(adaptedUs.filters.map(f => f.key), ['eff_pr', 'sma200_rising_1m']);

  const keptTw = adaptConfigForMarket(twConfig, {
    defaultBenchmark: 'IX0001',
    validSectorIds: new Set(['tw_pcb']),
    validExchanges: new Set(['上市', '上櫃']),
    validSymbols: new Set(['IX0001', '2330', '1303']),
  });
  assert.equal(keptTw.sector_id, 'tw_pcb');
  assert.equal(keptTw.exchange, '上市');
  assert.equal(keptTw.lower_symbol, 'IX0001');
  assert.equal(keptTw.rs_compare.benchmark, 'IX0001');
  assert.deepEqual(keptTw.filters.map(f => f.key), ['eff_pr', 'sma200_rising_1m', 'exchange']);
});

test('narrow mobile canvas uses compact left margin and places volume label inside plot area', async () => {
  const {createSyncChartController} = await import('../src/daily_stock_report/webapp/static/webapp/chart-renderer.mjs');
  const savedWindow = globalThis.window, savedRaf = globalThis.requestAnimationFrame;
  const queue = [];
  globalThis.window = {devicePixelRatio: 1, addEventListener(){}, removeEventListener(){}};
  globalThis.requestAnimationFrame = callback => queue.push(callback);
  const makeCanvas = () => {
    const fills = [];
    const context = {
      setTransform(){}, clearRect(){}, beginPath(){}, moveTo(){}, lineTo(){}, stroke(){}, save(){}, restore(){}, setLineDash(){},
      fillRect(){},
      fillText(text, x, y){ fills.push({text: String(text), x, y, align: context.textAlign}); },
      measureText: text => ({width: String(text).length * 6}),
      textAlign: 'left',
    };
    return {fills, getBoundingClientRect: () => ({width: 360, height: 215, left: 0}), getContext: () => context, addEventListener(){}, removeEventListener(){}};
  };
  const top = makeCanvas(), bottom = makeCanvas();
  try {
    const controller = createSyncChartController({stockCanvas: top, subCanvas: bottom});
    const candles = alignSeries(days, [
      {date: days[0], open: '100', high: '120', low: '95', close: '115', volume: 100000, source_volume: true},
      {date: days[1], open: '115', high: '140', low: '110', close: '135', volume: 250000, source_volume: true},
      {date: days[2], open: '135', high: '200', low: '130', close: '190', volume: 400000, source_volume: true},
      {date: days[3], open: '190', high: '250', low: '185', close: '240', volume: 800000, source_volume: true},
    ]);
    controller.setSeries({sessions: days, stock: candles, benchmark: candles, scaleMode: 'log', showVolume: true, subMode: 'benchmark'});
    while (queue.length) queue.shift()();
    const volCall = top.fills.find(f => f.text.includes('量 80萬'));
    const firstDate = top.fills.find(f => f.text === days[0]);
    assert.ok(volCall, 'Expected volume label');
    assert.ok(firstDate, 'Expected left-aligned X date at left edge of plot');
    assert.ok(firstDate.x <= 50, `Expected compact mobile left margin <= 50px, got ${firstDate.x}`);
    assert.ok(volCall.x >= firstDate.x, `Expected volume label inside plot area (>= ${firstDate.x}), got ${volCall.x}`);
    controller.destroy();
  } finally {
    globalThis.window = savedWindow;
    globalThis.requestAnimationFrame = savedRaf;
  }
});

test('screener deep-link from sector statistics always renders list and chart even with saved draft or default preset', async () => {
  const {resolveScreenerHydrationPlan, hydrateInitialScreenerView} = await import('../src/daily_stock_report/webapp/static/webapp/screener.mjs');

  const draft = {presetId: '', config: {dual: true, scale_mode: 'log', filters: [{key: 'eff_pr', op: 'gte', value: 85}]}};
  const preset = {id: 'p1', name: 'My Preset', market: 'ALL', is_default: true, config: {dual: false, filters: []}};

  const planExplicit = resolveScreenerHydrationPlan({explicitSector: 'tw_cybersecurity', draft, defaultPreset: preset});
  assert.equal(planExplicit.source, 'draft');
  assert.equal(planExplicit.applySector, false);
  assert.equal(planExplicit.applyFilters, false);
  assert.equal(planExplicit.runRemote, false);

  const planNormal = resolveScreenerHydrationPlan({explicitSector: '', draft, defaultPreset: preset});
  assert.equal(planNormal.source, 'draft');
  assert.equal(planNormal.applySector, true);
  assert.equal(planNormal.applyFilters, true);

  // Case 1: ?sector=... + saved draft -> applyConfig runs with applyFilters=false (listUpdated=false),
  // so hydrateInitialScreenerView MUST invoke renderFallback() to populate the sector list and load chart.
  let fallbackCount = 0;
  let lastStatus = '';
  await hydrateInitialScreenerView({
    explicitSector: 'tw_cybersecurity',
    draft,
    defaultPreset: null,
    setActivePresetId: () => {},
    renderPresetSelect: () => {},
    setPresetStatus: msg => { lastStatus = msg; },
    applyConfig: async (_cfg, opts) => ({applied: true, listUpdated: Boolean(opts.applyFilters)}),
    renderFallback: () => { fallbackCount += 1; },
  });
  assert.equal(fallbackCount, 1);
  assert.ok(lastStatus.includes('指定族群'));

  // Case 2: ?sector=... + defaultPreset (no draft) -> MUST also invoke renderFallback().
  let fallbackPreset = 0;
  let presetIdSet = null;
  await hydrateInitialScreenerView({
    explicitSector: 'tw_cybersecurity',
    draft: null,
    defaultPreset: preset,
    setActivePresetId: id => { presetIdSet = id; },
    renderPresetSelect: () => {},
    setPresetStatus: () => {},
    applyConfig: async (_cfg, opts) => ({applied: true, listUpdated: Boolean(opts.applyFilters)}),
    renderFallback: () => { fallbackPreset += 1; },
  });
  assert.equal(presetIdSet, 'p1');
  assert.equal(fallbackPreset, 1);

  // Case 3: Normal /screener/ + saved draft (applyFilters=true -> listUpdated=true) -> does NOT double-render.
  let fallbackNormal = 0;
  await hydrateInitialScreenerView({
    explicitSector: '',
    draft,
    defaultPreset: null,
    setActivePresetId: () => {},
    renderPresetSelect: () => {},
    setPresetStatus: () => {},
    applyConfig: async (_cfg, opts) => ({applied: true, listUpdated: Boolean(opts.applyFilters)}),
    renderFallback: () => { fallbackNormal += 1; },
  });
  assert.equal(fallbackNormal, 0);

  // Case 4: Corrupt draft where applyConfig returns {applied: false, listUpdated: false} -> falls back safely.
  let fallbackCorrupt = 0;
  await hydrateInitialScreenerView({
    explicitSector: '',
    draft,
    defaultPreset: null,
    setActivePresetId: () => {},
    renderPresetSelect: () => {},
    setPresetStatus: () => {},
    applyConfig: async () => ({applied: false, listUpdated: false}),
    renderFallback: () => { fallbackCorrupt += 1; },
  });
  assert.equal(fallbackCorrupt, 1);
});

test('screener preset buttons, sector clearing, version check, debounce, and lower-pane hidden CSS work cleanly', async () => {
  const fs = await import('node:fs');
  const {
    createDebounced,
    presetButtonDisabledState,
    resolveAppliedSectorId,
    shouldReloadOverviewForVersion,
  } = await import('../src/daily_stock_report/webapp/static/webapp/screener.mjs');

  // 1. #save-new-preset is only disabled while busy, and always re-enabled after mutation finishes.
  assert.deepEqual(presetButtonDisabledState(false, true), {saveNew: true, update: true, setDefault: true, remove: true});
  assert.deepEqual(presetButtonDisabledState(false, false), {saveNew: false, update: true, setDefault: true, remove: true});
  assert.deepEqual(presetButtonDisabledState(true, false), {saveNew: false, update: false, setDefault: false, remove: false});

  // 2. Switching to a preset with empty sector_id clears stale sectorId (while applySector=false keeps explicit URL sector).
  assert.equal(resolveAppliedSectorId('tw_pcb', '', ['tw_pcb', 'tw_foundry'], {applySector: true}), '');
  assert.equal(resolveAppliedSectorId('tw_pcb', 'tw_foundry', ['tw_pcb', 'tw_foundry'], {applySector: true}), 'tw_foundry');
  assert.equal(resolveAppliedSectorId('tw_pcb', '', ['tw_pcb', 'tw_foundry'], {applySector: false}), 'tw_pcb');

  // 3. Lightweight version check only triggers full overview reload when source_id actually changes.
  assert.equal(shouldReloadOverviewForVersion('snap-1', {source_id: 'snap-1'}), false);
  assert.equal(shouldReloadOverviewForVersion('snap-1', {source_id: 'snap-2'}), true);
  assert.equal(shouldReloadOverviewForVersion('snap-1', {}), false);

  // 4. Debounce coalesces rapid input bursts and supports cancel.
  let called = [];
  const debounced = createDebounced(val => called.push(val), 20);
  debounced.call('a');
  debounced.call('ab');
  debounced.call('abc');
  await new Promise(r => setTimeout(r, 45));
  assert.deepEqual(called, ['abc']);
  debounced.call('ignored');
  debounced.cancel();
  await new Promise(r => setTimeout(r, 35));
  assert.deepEqual(called, ['abc']);

  // 5. CSS explicitly hides #lower-pane[hidden] so single-pane mode works despite #lower-pane{display:flex}.
  const css = fs.readFileSync(new URL('../src/daily_stock_report/webapp/static/webapp/app.css', import.meta.url), 'utf8');
  assert.ok(css.includes('#lower-pane[hidden]{display:none}'));
});

test('watchlists handles null close without RangeError and re-renders when snapshot metadata arrives after lists', async () => {
  const {
    formatWatchlistItemQuote,
    hydrateWatchlistPage,
  } = await import('../src/daily_stock_report/webapp/static/webapp/watchlists.mjs');

  assert.equal(formatWatchlistItemQuote(undefined), '今日快照無資料或未上市');
  assert.equal(formatWatchlistItemQuote({close: null, eff_pr: null, aligned: false}), '收盤 — · PR —');
  assert.equal(formatWatchlistItemQuote({close: Number.NaN, eff_pr: 88, aligned: false}), '收盤 — · PR 88');
  assert.equal(formatWatchlistItemQuote({close: 1050, eff_pr: 95, aligned: true}), '收盤 1,050 · PR 95 · 多頭排列');

  // Race case: reloadLists finishes BEFORE loadSnapshotMeta -> renderItems MUST re-run once metadata finishes!
  let metaLoaded = false;
  const renderedStates = [];
  const renderItems = () => renderedStates.push(metaLoaded ? 'with-meta' : 'empty-meta');
  await hydrateWatchlistPage({
    reloadLists: async () => {
      renderItems();
    },
    loadSnapshotMeta: async () => {
      await new Promise(r => setTimeout(r, 15));
      metaLoaded = true;
    },
    renderItems,
  });
  assert.deepEqual(renderedStates, ['empty-meta', 'with-meta']);

  // Fast-meta case: loadSnapshotMeta finishes BEFORE reloadLists -> single render with metadata!
  let metaLoaded2 = false;
  const renderedStates2 = [];
  const renderItems2 = () => renderedStates2.push(metaLoaded2 ? 'with-meta' : 'empty-meta');
  await hydrateWatchlistPage({
    loadSnapshotMeta: async () => {
      metaLoaded2 = true;
    },
    reloadLists: async () => {
      await new Promise(r => setTimeout(r, 15));
      renderItems2();
    },
    renderItems: renderItems2,
  });
  assert.deepEqual(renderedStates2, ['with-meta']);
});

test('minervini preset filters trend template rules and expanded sort modes place missing values last', () => {
  const rows = [
    {
      symbol: 'PASS',
      aligned: true,
      eff_pr: 85,
      indicators: {
        sma200_rising_1m: true,
        above_52w_low_25pct: true,
        within_52w_high_25pct: true,
        return_1: 3.5,
        return_5: 8.2,
        return_20: 15.0,
        volume_ratio20: 2.1,
        avg_turnover20: 5e8,
        pct_below_52w_high: 4.5,
        market_cap: 2e10,
      },
    },
    {
      symbol: 'LOWPR',
      aligned: true,
      eff_pr: 69,
      indicators: {
        sma200_rising_1m: true,
        above_52w_low_25pct: true,
        within_52w_high_25pct: true,
        return_1: -2.4,
        pct_below_52w_high: 1.2,
        market_cap: 9e10,
      },
    },
    {
      symbol: 'MISSING',
      aligned: true,
      eff_pr: 92,
      indicators: {
        sma200_rising_1m: null,
        above_52w_low_25pct: true,
        within_52w_high_25pct: true,
      },
    },
  ];
  assert.deepEqual(filterScreenerStocks(rows, { mode: 'minervini' }).map(r => r.symbol), ['PASS']);
  assert.deepEqual(sortScreenerStocks(rows, 'ret1_desc').map(r => r.symbol), ['PASS', 'LOWPR', 'MISSING']);
  assert.deepEqual(sortScreenerStocks(rows, 'ret1_asc').map(r => r.symbol), ['LOWPR', 'PASS', 'MISSING']);
  assert.deepEqual(sortScreenerStocks(rows, 'near_high_asc').map(r => r.symbol), ['LOWPR', 'PASS', 'MISSING']);
  assert.deepEqual(sortScreenerStocks(rows, 'mcap_desc').map(r => r.symbol), ['LOWPR', 'PASS', 'MISSING']);
  assert.deepEqual(sortScreenerStocks(rows, 'vol_ratio_desc').map(r => r.symbol), ['PASS', 'MISSING', 'LOWPR']);

  for (const s of ALLOWED_SCREENER_SORTS) {
    const clean = sanitizeScreenerDraft({ mode: 'minervini', sort_by: s });
    assert.equal(clean.mode, 'minervini');
    assert.equal(clean.sort_by, s);
  }
});

test('formatPctChange and filterSectorOptions format percentages and search sectors cleanly', () => {
  assert.equal(formatPctChange(2.345), '+2.35%');
  assert.equal(formatPctChange(-1.4), '-1.40%');
  assert.equal(formatPctChange(0), '0.00%');
  assert.equal(formatPctChange(null), '—');
  assert.equal(formatPctChange(undefined), '—');

  const sectors = [
    { sector_id: 'us_bio_oncology', name: '腫瘤與癌症療法 (Oncology & Cancer)' },
    { sector_id: 'tw_connectors_cables', name: '連接器與線材' },
  ];
  assert.deepEqual(filterSectorOptions(sectors, '腫瘤').map(s => s.sector_id), ['us_bio_oncology']);
  assert.deepEqual(filterSectorOptions(sectors, 'CABLES').map(s => s.sector_id), ['tw_connectors_cables']);
  assert.equal(filterSectorOptions(sectors, '').length, 2);
});

test('all sibling ES module imports carry cache-bust query version and resolve cleanly', async () => {
  const { readdirSync, readFileSync } = await import('node:fs');
  const staticDir = new URL('../src/daily_stock_report/webapp/static/webapp/', import.meta.url);
  const mjsFiles = readdirSync(staticDir).filter(name => name.endsWith('.mjs')).sort();
  assert.ok(mjsFiles.includes('screener.mjs'));

  const relativeImportRe = /from\s+['"](\.\/[^'"]+\.mjs(?:\?[^'"]*)?)['"]/g;
  const versions = new Set();
  for (const name of mjsFiles) {
    const src = readFileSync(new URL(name, staticDir), 'utf8');
    for (const match of src.matchAll(relativeImportRe)) {
      const m = match[1].match(/\?v=([a-zA-Z0-9_-]+)$/);
      assert.ok(m, `${name} has unversioned sibling import: ${match[1]}`);
      versions.add(m[1]);
    }
  }
  assert.equal(versions.size, 1, `Expected all sibling .mjs imports to share one cache-bust version, got: ${[...versions].join(', ')}`);

  const screenerMod = await import('../src/daily_stock_report/webapp/static/webapp/screener.mjs?v=test');
  const watchlistsMod = await import('../src/daily_stock_report/webapp/static/webapp/watchlists.mjs?v=test');
  const rendererMod = await import('../src/daily_stock_report/webapp/static/webapp/chart-renderer.mjs?v=test');
  assert.equal(typeof screenerMod.resolveScreenerHydrationPlan, 'function');
  assert.equal(typeof watchlistsMod.formatWatchlistItemQuote, 'function');
  assert.equal(typeof rendererMod.createSyncChartController, 'function');
});

test('external result ties use the same ticker order as the MCP server', () => {
  const rows = ['AB_A', 'ABC', 'AB.A', 'AB-A'].map(symbol => ({ symbol, eff_pr: 90, strong_match: true }));
  const rsGains = Object.fromEntries(rows.map(({symbol}) => [symbol, 10]));
  for (const sort of ['strong_pr', 'pr_desc', 'symbol_asc', 'ret20_desc', 'rs_gain_desc']) {
    const sorted = sortScreenerStocks(rows, sort, rsGains, { fromUrl: true });
    assert.deepEqual(sorted.map(({symbol}) => symbol), ['AB-A', 'AB.A', 'ABC', 'AB_A']);
  }
});

test('a refresh keeps an external exchange filter when its last stock leaves the snapshot', () => {
  const config = { filters: [{ key: 'exchange', op: 'eq', value: 'XNAS' }] };
  const initial = partitionConfigFiltersForDom(config, { validExchanges: new Set(['XNAS', 'XNYS']) });
  assert.equal(initial.exchange, 'XNAS');
  assert.deepEqual(initial.extraFilters, []);

  const refreshed = partitionConfigFiltersForDom(config, { validExchanges: new Set(['XNYS']) });
  assert.equal(refreshed.exchange, '');
  assert.deepEqual(refreshed.extraFilters, config.filters);
  assert.deepEqual(filterScreenerStocks([{symbol: 'XYZ', exchange: 'XNYS'}], {
    mode: 'all',
    filters: refreshed.extraFilters,
  }), []);
});

test('watchlistCsvEndpoint and parseCsvDownloadFilename build safe export URLs and filenames', () => {
  assert.equal(watchlistCsvEndpoint('/api/v1/watchlists/', 'abc-123'), '/api/v1/watchlists/abc-123/csv/');
  assert.equal(watchlistCsvEndpoint('/api/v1/watchlists', 'abc-123'), '/api/v1/watchlists/abc-123/csv/');
  assert.equal(watchlistCsvEndpoint('/api/v1/watchlists/', ''), '');

  assert.equal(
    parseCsvDownloadFilename(
      "attachment; filename=\"watchlist-TW.csv\"; filename*=UTF-8''watchlist-TW-%E6%B3%A2%E6%AE%B5%E8%BF%BD%E8%B9%A4.csv",
      'fallback.csv',
    ),
    'watchlist-TW-波段追蹤.csv',
  );
  assert.equal(
    parseCsvDownloadFilename('attachment; filename="watchlist-US-core.csv"', 'fallback.csv'),
    'watchlist-US-core.csv',
  );
  assert.equal(
    parseCsvDownloadFilename("attachment; filename*=UTF-8''..%2F..%2Fevil.csv", 'watchlist-TW.csv'),
    'evil.csv',
  );
  assert.equal(parseCsvDownloadFilename('', 'watchlist-TW-我的自選.csv'), 'watchlist-TW-我的自選.csv');
});

test('downloadWatchlistCsv triggers attachment download and surfaces auth/error states', async () => {
  const clicks = [];
  const doc = {
    createElement(tag) {
      const node = { tag, click() { clicks.push({ href: node.href, download: node.download, rel: node.rel }); } };
      return node;
    },
  };
  const urlApi = {
    createObjectURL: () => 'blob:mock-csv',
    revokeObjectURL: () => {},
  };
  const filename = await downloadWatchlistCsv(
    '/api/v1/watchlists/',
    { id: 'wl-1', market: 'TW', name: '波段追蹤' },
    {
      origin: 'http://localhost:8000',
      doc,
      urlApi,
      fetchImpl: async url => {
        assert.equal(String(url), 'http://localhost:8000/api/v1/watchlists/wl-1/csv/');
        return {
          ok: true,
          redirected: false,
          headers: new Map([
            ['content-type', 'text/csv; charset=utf-8'],
            ['content-disposition', "attachment; filename=\"watchlist-TW.csv\"; filename*=UTF-8''watchlist-TW-%E6%B3%A2%E6%AE%B5%E8%BF%BD%E8%B9%A4-2026-11-20.csv"],
          ]),
          blob: async () => new Uint8Array([1, 2, 3]),
        };
      },
    },
  );
  assert.equal(filename, 'watchlist-TW-波段追蹤-2026-11-20.csv');
  assert.deepEqual(clicks, [{ href: 'blob:mock-csv', download: 'watchlist-TW-波段追蹤-2026-11-20.csv', rel: 'noopener' }]);

  await assert.rejects(
    () =>
      downloadWatchlistCsv(
        '/api/v1/watchlists/',
        { id: 'wl-1', market: 'TW', name: '波段追蹤' },
        {
          origin: 'http://localhost:8000',
          fetchImpl: async () => ({ ok: true, redirected: true, headers: new Map() }),
        },
      ),
    /登入狀態已失效/,
  );

  await assert.rejects(
    () =>
      downloadWatchlistCsv(
        '/api/v1/watchlists/',
        { id: 'wl-1', market: 'TW', name: '波段追蹤' },
        {
          origin: 'http://localhost:8000',
          fetchImpl: async () => ({
            ok: false,
            redirected: false,
            headers: new Map([['content-type', 'application/json']]),
            json: async () => ({ error: { message: '無權限匯出此清單' } }),
          }),
        },
      ),
    /無權限匯出此清單/,
  );
});

test('parseScreenerUrlOverrides, symbols filtering, and hydration priority preserve saved drafts', async () => {
  const fs = await import('node:fs');
  const { resolveScreenerHydrationPlan } = await import('../src/daily_stock_report/webapp/static/webapp/screener.mjs?v=test2');

  // Plain URLs without stateless deep-link params return null so existing draft/preset flow is 100% untouched.
  assert.equal(parseScreenerUrlOverrides(''), null);
  assert.equal(parseScreenerUrlOverrides('?market=TW'), null);
  assert.equal(parseScreenerUrlOverrides('?market=TW&sector=tw_pcb_ccl&symbol=2313'), null);

  // Complex Hermes deep link with symbols, label, mode, min_pr, JSON filters, and RS comparison:
  const filtersJson = encodeURIComponent(JSON.stringify([{ key: 'distance_sma50', op: 'lte', value: 12 }]));
  const parsed = parseScreenerUrlOverrides(
    `?market=TW&symbols=3491,2313,6285,3491,../bad&label=%E4%BD%8E%E8%BB%8C%E8%A1%9B%E6%98%9F%0A&mode=aligned&min_pr=85&sort=pr_desc&filters=${filtersJson}&rs_bench=2330&rs_first=2026-10-01&rs_second=2026-11-28&rs_min_gain=5&rs_non_decline=1`,
  );
  assert.ok(parsed);
  assert.equal(parsed.hasExternalOverrides, true);
  assert.deepEqual(parsed.symbols, ['3491', '2313', '6285']);
  assert.equal(parsed.label, '低軌衛星');
  assert.equal(parsed.config.mode, 'aligned');
  assert.equal(parsed.config.sort_by, 'pr_desc');
  assert.deepEqual(parsed.config.filters, [
    { key: 'distance_sma50', op: 'lte', value: 12 },
    { key: 'eff_pr', op: 'gte', value: 85 },
  ]);
  assert.deepEqual(parsed.config.rs_compare, {
    benchmark: '2330',
    first: '2026-10-01',
    second: '2026-11-28',
    min_gain_pct: 5,
    require_non_decline: true,
  });

  // filterScreenerStocks intersects symbols whitelist with existing screener conditions cleanly
  const sampleStocks = [
    { symbol: '3491', aligned: true, eff_pr: 92, indicators: { distance_sma50: 6 } },
    { symbol: '2313', aligned: true, eff_pr: 80, indicators: { distance_sma50: 4 } },
    { symbol: '2330', aligned: true, eff_pr: 95, indicators: { distance_sma50: 3 } },
  ];
  const matched = filterScreenerStocks(sampleStocks, {
    mode: parsed.config.mode,
    filters: parsed.config.filters,
    symbols: parsed.symbols,
  });
  assert.deepEqual(matched.map(r => r.symbol), ['3491']);

  // Hydration plan prioritizes urlOverrides over local draft while inheriting user's chart scale/bars preferences
  const savedDraft = {
    presetId: 'preset-1',
    config: sanitizeScreenerDraft({ mode: 'minervini', scale_mode: 'log', bars: 252 }),
  };
  const plan = resolveScreenerHydrationPlan({
    explicitSector: '',
    draft: savedDraft,
    defaultPreset: null,
    urlOverrides: parsed,
  });
  assert.equal(plan.source, 'url_overrides');
  assert.equal(plan.presetId, '');
  assert.equal(plan.config.mode, 'aligned');
  assert.equal(plan.config.scale_mode, 'log');
  assert.equal(plan.config.bars, 252);

  // Template & CSS contain default-hidden #external-filter-banner with explicit [hidden]{display:none}
  const html = fs.readFileSync(new URL('../src/daily_stock_report/webapp/templates/webapp/screener.html', import.meta.url), 'utf8');
  const css = fs.readFileSync(new URL('../src/daily_stock_report/webapp/static/webapp/app.css', import.meta.url), 'utf8');
  assert.ok(html.includes('id="external-filter-banner"') && html.includes('hidden'));
  assert.ok(css.includes('.external-filter-banner[hidden]{display:none}'));
});

test('partitionConfigFiltersForDom preserves non-DOM MCP filter operators (gt/lt/known/pr) and rs_today_high alias', async () => {
  const { partitionConfigFiltersForDom, screenerValue } = await import('../src/daily_stock_report/webapp/static/webapp/chart-model.mjs');

  assert.equal(screenerValue({ symbol: '2330', indicators: { rs_today_at_high: true } }, 'rs_today_high'), true);

  const cfg = sanitizeScreenerDraft({
    filters: [
      { key: 'eff_pr', op: 'gt', value: 85 },
      { key: 'distance_sma50', op: 'lte', value: 10 },
      { key: 'atr14_pct', op: 'lt', value: 4 },
      { key: 'return_1', op: 'gt', value: 2 },
      { key: 'pr', op: 'gte', value: 80 },
      { key: 'sma200', op: 'known' },
      { key: 'aligned', op: 'true' },
      { key: 'sample_pr', op: 'known' },
      { key: 'exchange', op: 'eq', value: '上市' },
    ],
  });
  const partitioned = partitionConfigFiltersForDom(cfg, {
    booleanKeys: new Set(['aligned', 'rs_new_high']),
    numericKeys: new Set(['eff_pr', 'distance_sma50', 'atr14_pct', 'return_1']),
    validExchanges: new Set(['上市', '上櫃']),
  });
  assert.equal(partitioned.prScope, '');
  assert.equal(partitioned.exchange, '上市');
  assert.equal(partitioned.prMinOperator, 'gt');
  assert.deepEqual(partitioned.booleanSelects, { aligned: 'true' });
  assert.deepEqual(partitioned.numericInputs, { 'eff_pr:gte': '85', 'distance_sma50:lte': '10' });
  // Non-DOM conditions (lt, gt on return_1, pr>=80, sma200 known, standalone sample_pr known) MUST NOT be lost!
  assert.deepEqual(partitioned.extraFilters, [
    { key: 'atr14_pct', op: 'lt', value: 4 },
    { key: 'return_1', op: 'gt', value: 2 },
    { key: 'pr', op: 'gte', value: 80 },
    { key: 'sma200', op: 'known' },
    { key: 'sample_pr', op: 'known' },
  ]);
});

test('exclude deep-link parameter removes symbols from the stateless view and stays draft-safe', async () => {
  const parsed = parseScreenerUrlOverrides('?market=TW&exclude=2330,../x,2454,2330&label=test');
  assert.ok(parsed);
  assert.deepEqual(parsed.excludeSymbols, ['2330', '2454']);
  assert.equal(parsed.symbols, null);
  // exclude alone counts as an external override (banner + no draft save)
  const onlyExclude = parseScreenerUrlOverrides('?market=US&exclude=NVDA');
  assert.ok(onlyExclude?.hasExternalOverrides);
  const rows = [{ symbol: '2330' }, { symbol: '2454' }, { symbol: '3491' }];
  const kept = filterScreenerStocks(rows, { mode: 'all', excludeSymbols: parsed.excludeSymbols });
  assert.deepEqual(kept.map(r => r.symbol), ['3491']);
  // symbols whitelist and exclude intersect cleanly
  const both = filterScreenerStocks(rows, { mode: 'all', symbols: ['2330', '3491'], excludeSymbols: ['2330'] });
  assert.deepEqual(both.map(r => r.symbol), ['3491']);
});

test('strict daily highs preserve unknown and intersect with contraction and other filters', async () => {
  const {closeHigh} = await import('../src/daily_stock_report/webapp/static/webapp/chart-model.mjs');
  const row = (symbol, span, valid) => ({symbol, indicators: {close_high_span: span, close_valid_span: valid}, eff_pr: 90});
  const rows = [row('A', 37, 40), row('B', 36, 37), row('C', 35, 35), row('D', 50, 50)];
  assert.deepEqual(rows.map(r => closeHigh(r, 37)), [true, false, null, true]);
  assert.equal(closeHigh({}, 20), null);
  assert.equal(closeHigh(row('X', 1000, 1000), 1000), true);
  assert.equal(closeHigh(rows[0], 1), null);
  assert.equal(closeHigh(rows[0], 2.1), null);
  const opts = {mode: 'all', highDays: 37, contractionMatches: {A: {}, B: {}, C: {}}};
  assert.deepEqual(filterScreenerStocks(rows, opts).map(s => s.symbol), ['A']);
  assert.deepEqual(filterScreenerStocks(rows, {...opts, contractionMatches: {}}), []);
  assert.deepEqual(filterScreenerStocks(rows, {...opts, filters: [{key: 'eff_pr', op: 'gt', value: 90}]}), []);
  assert.equal(filterScreenerStocks(rows, {mode: 'all'}).length, 4);
});

test('momentum preset and draft validation survives cross-market adaptation', () => {
  const rule = {metric: 'log_std', recent: 7, prior: 17, gap: 3, offset: 0, min_pct: 25};
  const cfg = adaptConfigForMarket({high_days: 33, contraction: rule});
  assert.deepEqual(cfg.contraction, rule);
  assert.equal(cfg.high_days, 33);
  assert.equal(sanitizeScreenerDraft({high_days: 2}).high_days, 2);
  for (const bad of [true, 1, 1001, 2.1, '30']) assert.equal(sanitizeScreenerDraft({high_days: bad}).high_days, null);
  for (const patch of [{metric:'atr'}, {recent:1}, {prior:250}, {offset:-1}, {gap:false}, {extra:1}, {min_pct:0}, {min_pct:101}]) {
    assert.equal(sanitizeScreenerDraft({contraction: {...rule, ...patch}}).contraction, null);
  }
  assert.equal(sanitizeScreenerDraft({}).contraction, null);
});

test('late contraction responses cannot reactivate a cleared rule or cross snapshots', async () => {
  const {createContractionRequest} = await import('../src/daily_stock_report/webapp/static/webapp/screener.mjs');
  const pending = [];
  const request = createContractionRequest((url, {signal}) => new Promise(resolve => pending.push({resolve, signal})));
  const result = {source_id: 'new', market: 'TW', matches: {}, known_count: 1};
  const older = request.run('url', 'TW', 'old');
  const newer = request.run('url', 'TW', 'new');
  assert.equal(pending[0].signal.aborted, true);
  pending[0].resolve({...result, source_id: 'old'});
  assert.equal(await older, null);
  pending[1].resolve(result);
  assert.equal(await newer, result);
  const canceled = request.run('url', 'TW', 'new');
  request.cancel();
  pending[2].resolve(result);
  assert.equal(await canceled, null);
  const stale = request.run('url', 'US', 'new');
  pending[3].resolve(result);
  await assert.rejects(stale);
});

test('restoring a momentum preset keeps one editable exchange condition', () => {
  const saved = {exchange:'XNAS', high_days:37, filters:[{key:'exchange',op:'eq',value:'XNAS'}]};
  const restored = partitionConfigFiltersForDom(saved, {validExchanges: new Set(['XNAS','XNYS'])});
  assert.equal(restored.exchange, 'XNAS');
  assert.deepEqual(restored.extraFilters, []);
  const rows = ['XNAS','XNYS'].map(exchange => ({exchange, indicators:{close_high_span:40,close_valid_span:40}}));
  const opts = {mode:'all',highDays:saved.high_days,filters:restored.extraFilters};
  assert.equal(filterScreenerStocks(rows, opts).length, 2);
  assert.equal(filterScreenerStocks(rows, {...opts, filters:[...opts.filters,{key:'exchange',op:'eq',value:'XNYS'}]}).length, 1);
});

test('a close-only bar keeps its quote but lacks OHLC and an invalid link never broadens results', () => {
  const [observed] = alignSeries(days, [{date: days[0], close: '101', source_ohlcv: false}]);
  assert.equal(observed.close, 101);
  assert.equal(observed.open, null);
  assert.equal(observed.high, null);
  assert.equal(observed.low, null);
  for (const search of ['?symbols=!!!','?symbols=','?exclude=!!!']) {
    const options = parseScreenerUrlOverrides(search);
    assert.deepEqual(options.symbols, []);
    assert.ok(options.invalidSymbols);
  }
});

test('true range and independent width presets intersect without broadening results', () => {
  const contraction = {metric: 'true_range', recent: 5, prior: 60, gap: 0, offset: 1, min_pct: 30};
  const range_limit = {days: 7, offset: 0, max_pct: 5};
  const cfg = adaptConfigForMarket({contraction, range_limit});
  assert.deepEqual(cfg.range_limit, range_limit);
  assert.deepEqual(cfg.contraction, contraction);
  assert.equal(sanitizeScreenerDraft({contraction}).range_limit, null);
  for (const patch of [{days:1}, {days:253}, {offset:-1}, {max_pct:101}, {days:true}, {extra:0}]) {
    assert.equal(sanitizeScreenerDraft({range_limit: {...range_limit,...patch}}).range_limit, null);
  }
  const rows = ['A','B','C'].map(symbol => ({symbol}));
  const opts = {mode:'all', widthMatches:{A:{},B:{}}};
  assert.deepEqual(filterScreenerStocks(rows, opts), rows.slice(0,2));
  assert.deepEqual(filterScreenerStocks(rows, {...opts, contractionMatches:{B:{},C:{}}}), [rows[1]]);
  assert.deepEqual(filterScreenerStocks(rows, {...opts, widthMatches:{}}), []);
});

test('stock rows reserve room for multiline momentum evidence in long lists', async () => {
  const {readFileSync} = await import('node:fs');
  const css = readFileSync(new URL('../src/daily_stock_report/webapp/static/webapp/app.css', import.meta.url), 'utf8');
  assert.match(css, /\.stock-item:has\(\.stock-momentum\)\s*\{[^}]*flex-shrink:\s*0/);
});
