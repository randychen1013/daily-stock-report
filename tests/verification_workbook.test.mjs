import assert from 'node:assert/strict';
import test from 'node:test';
import { prepareWorkbook } from '../scripts/verification-workbook/model.mjs';

function row(symbol = 'TEST') {
  return {symbol, close: 10, sma50: 9, sma150: 8, sma200: 7,
    sma50_gt150: true, sma50_gt200: true, sma150_gt200: true,
    ma_reason_codes: [], pr: 99, pr_status: 'ranked', score_status: 'computed',
    pr_periods: [63, 126, 189, 252], rs_line_new_high_3m: false,
    rs_line_latest_confirmed_high_date: null, rs_line_checked_sessions: 63,
    rs_line_requested_sessions: 63, rs_line_window_complete: true, rs_line_reason_codes: []};
}
function input() {
  return {is_demo: true, scope: 'declared_snapshot_universe',
    price_basis: 'split-adjusted-price-v1', snapshot_id: 'synthetic-test',
    cutoff: '2026-11-11T23:00:00+00:00', markets: ['TW', 'US'].map(market => ({
      market, as_of: '2026-11-11', benchmark: market === 'TW' ? 'TAIEX' : 'QQQ',
      stock_count: 1, ranked_count: 1, rows: [row()],
    }))};
}
test('typed values, fixed requested columns and positive high dates survive preparation', () => {
  const source = input();
  Object.assign(source.markets[0].rows[0], {symbol: '00123', rs_line_new_high_3m: true,
    rs_line_latest_confirmed_high_date: '2026-11-05'});
  const saved = JSON.stringify(source);
  const result = prepareWorkbook(source);
  const values = result.markets[0].rows[0];
  assert.equal(values[0], '00123'); assert.equal(values[3], 10);
  assert.equal(values[10], 99); assert.equal(values[12], '是');
  assert.ok(values[13] instanceof Date); assert.equal(values[14], 63);
  assert.equal(result.markets[0].headers.length, 18);
  assert.equal(JSON.stringify(source), saved);
});
test('unknown is distinct from false and remains filterable', () => {
  const source = input(); const value = source.markets[0].rows[0];
  Object.assign(value, {sma50: null, sma150: null, sma200: null, sma50_gt150: null,
    sma50_gt200: null, sma150_gt200: null, pr: null, pr_status: 'insufficient_history',
    rs_line_new_high_3m: null, rs_line_checked_sessions: 0, rs_line_window_complete: false});
  source.markets[0].ranked_count = 0;
  const result = prepareWorkbook(source);
  assert.equal(result.markets[0].rows[0][7], '資料不足');
  assert.equal(result.markets[0].rows[0][12], '資料不足');
  assert.equal(result.markets[1].rows[0][12], '否');
  assert.equal(result.markets[0].rows[0][10], '資料不足');
});
test('all declared rows are retained without a 100-stock cap', () => {
  const source = input();
  source.markets[0].rows = Array.from({length: 201}, (_, i) => row(`T${i}`));
  source.markets[0].stock_count = source.markets[0].ranked_count = 201;
  const result = prepareWorkbook(source);
  assert.equal(result.markets[0].rows.length, 201);
  assert.equal(result.markets[0].rows[200][0], 'T200');
});
test('provider text cannot become a workbook formula', () => {
  const source = input(); source.markets[0].rows[0].symbol = '=UNTRUSTED';
  const metadata = {TW: {'=UNTRUSTED': {name: '=HYPERLINK("bad")', venue: '+bad'}}};
  const values = prepareWorkbook(source, metadata).markets[0].rows[0];
  assert.equal(values[0], "'=UNTRUSTED");
  assert.equal(values[1], "'=HYPERLINK(\"bad\")"); assert.equal(values[2], "'+bad");
});
test('invalid counts, duplicate IDs, nonfinite numbers and inconsistent high evidence are rejected', () => {
  for (const mutate of [
    x => x.markets[0].stock_count++,
    x => x.markets[0].ranked_count++,
    x => x.markets[0].rows.push(row()),
    x => x.markets[0].rows[0].sma50 = Infinity,
    x => x.markets[0].rows[0].sma50 = null,
    x => x.markets[0].rows[0].pr = 100,
    x => x.markets[0].rows[0].rs_line_new_high_3m = true,
    x => Object.assign(x.markets[0].rows[0], {rs_line_new_high_3m: true, rs_line_latest_confirmed_high_date: '2026-02-30'}),
    x => x.markets[0].rows[0].rs_line_window_complete = false,
  ]) { const source = input(); mutate(source); assert.throws(() => prepareWorkbook(source)); }
});
test('exact-comparison flags are preserved rather than recomputed from exported floating values', () => {
  const source = input(); source.markets[0].rows[0].sma50 = source.markets[0].rows[0].sma150;
  assert.equal(prepareWorkbook(source).markets[0].rows[0][7], '是');
});
test('demo and declared-universe provenance stays visible', () => {
  const result = prepareWorkbook(input());
  assert.match(result.markets[0].title, /合成測試/);
  assert.match(result.scopeLabel, /不是實際市場/);
  assert.equal(result.markets[0].benchmark, 'TAIEX');
  assert.equal(result.markets[1].benchmark, 'QQQ');
  assert.equal(result.markets[0].currency, 'TWD');
  assert.equal(result.markets[1].currency, 'USD');
});
