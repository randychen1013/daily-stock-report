import test from 'node:test';
import assert from 'node:assert/strict';
import {
  alignSeries,
  computeRSLine,
  computeSMA,
  filterScreenerStocks,
  formatPrice,
  indexAt,
  makeViewport,
  pan,
  sortScreenerStocks,
  tradingViewUrl,
  visibleEntries,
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
