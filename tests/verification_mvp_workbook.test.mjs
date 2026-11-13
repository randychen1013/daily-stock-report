import assert from 'node:assert/strict';
import test from 'node:test';
import {prepareMvpWorkbook} from '../scripts/verification-workbook/mvp-model.mjs';

function input() {
  const stock = symbol => ({symbol, close: 10, sma50: 9, sma150: 8, sma200: 7,
    sma50_gt150: true, sma50_gt200: true, sma150_gt200: true,
    ma_reason_codes: [], pr: null, pr_status: 'blocked_incomplete', score_status: 'computed',
    pr_raw: .2, pr_periods: [63,126,189,252], rs_line_new_high_3m: false,
    rs_line_latest_confirmed_high_date: null, rs_line_checked_sessions: 63,
    rs_line_requested_sessions: 63, rs_line_window_complete: true, rs_line_reason_codes: []});
  const tw = stock('1101');
  Object.assign(tw, {sma50: null, sma150: null, sma200: null, sma50_gt150: null,
    sma50_gt200: null, sma150_gt200: null, score_status: 'source_incomplete', pr_raw: null,
    pr_periods: [], rs_line_new_high_3m: null, rs_line_checked_sessions: 0, rs_line_window_complete: false});
  return {is_demo: false, scope: 'declared_snapshot_universe', price_basis: 'split-adjusted-price-v1',
    markets: [{market:'TW', as_of:'2026-11-13', benchmark:'IX0001', stock_count:1,ranked_count:0,rows:[tw]},
      {market:'US',as_of:'2026-11-12',benchmark:'QQQ',stock_count:2,ranked_count:0,rows:[stock('A'),stock('B')]}],
    mvp:{version:'mvp-screening-v1',sample_pr:{US:{A:1,B:99}},sample_pool_counts:{US:2,TW:0},eligible_counts:{US:2,TW:1}}};
}

test('sample ranks are separately labelled and full-market PR remains unavailable', () => {
  const source=input(), saved=JSON.stringify(source), model=prepareMvpWorkbook(source);
  const us=model.markets[0];
  assert.equal(us.sheetName,'美股');
  assert.equal(us.headers.length,19);assert.match(us.headers[18], /非全市場/);
  assert.equal(us.rows[0][10],'尚未就緒');assert.equal(us.rows[1][18],99);
  assert.match(us.scopeLabel,/2／2/);assert.match(us.scopeLabel,/排名可能改變/);
  assert.equal(JSON.stringify(source),saved);
});
test('Taiwan rows preserve actual closing price while withholding unverified signals', () => {
  const tw=prepareMvpWorkbook(input()).markets[1];
  assert.equal(tw.rows.length,1);assert.equal(tw.rows[0][3],10);
  assert.equal(tw.rows[0][7],'資料不足');assert.equal(tw.rows[0][18],'資料不足');
  assert.match(tw.priceBasisLabel,/原始收盤價/);assert.match(tw.scopeLabel,/技術|均線/);
});
test('mismatched or fabricated sample membership cannot silently enter the workbook', () => {
  for(const mutate of [s=>s.mvp.sample_pool_counts.US=1,
    s=>s.mvp.sample_pr.US.C=50,s=>s.mvp.sample_pr.US.A=100,
    s=>s.markets[1].rows[0].score_status='source_incomplete',
    s=>s.mvp.eligible_counts.US=5000,s=>delete s.mvp.sample_pr.US.B]) {
    const source=input();mutate(source);assert.throws(()=>prepareMvpWorkbook(source));
  }
});
test('Taiwan unverified indicators or full-market PR values are rejected', () => {
  for(const mutate of [s=>s.markets[0].rows[0].sma50=8,
    s=>s.markets[0].rows[0].rs_line_new_high_3m=false,
    s=>s.markets[1].rows[0].pr=99]) {
    const source=input();mutate(source);assert.throws(()=>prepareMvpWorkbook(source));
  }
});
test('escaped provider symbols retain their sample rank without becoming formulas', () => {
  const source=input();source.markets[1].rows[0].symbol='=A';
  source.mvp.sample_pr.US={'=A':1,B:99};
  const row=prepareMvpWorkbook(source).markets[0].rows[0];
  assert.equal(row[0],"'=A");assert.equal(row[18],1);
});
