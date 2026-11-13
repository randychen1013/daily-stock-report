import {prepareWorkbook} from './model.mjs';

function invalid() { throw new Error('Invalid MVP verification export'); }

export function prepareMvpWorkbook(source, metadata = {}) {
  const mvp = source?.mvp;
  if (!mvp || mvp.version !== 'mvp-screening-v1' || !mvp.sample_pr
      || !mvp.sample_pool_counts || !mvp.eligible_counts) invalid();
  const model = prepareWorkbook(source, metadata);
  for (const market of source.markets) {
    const key = market.market, pool = mvp.sample_pr[key] ?? {};
    const count = mvp.sample_pool_counts[key];
    if (!pool || typeof pool !== 'object' || Array.isArray(pool)
        || !Number.isInteger(count) || count < 0 || count > market.stock_count
        || mvp.eligible_counts[key] !== market.stock_count
        || Object.keys(pool).length !== count
        || market.rows.some(row => row.pr !== null)) invalid();
    const computed = market.rows.filter(row => row.score_status === 'computed');
    const bySymbol = new Map(market.rows.map(row => [row.symbol, row]));
    for (const [symbol, value] of Object.entries(pool)) {
      if (bySymbol.get(symbol)?.score_status !== 'computed'
          || !Number.isInteger(value) || value < 1 || value > 99) invalid();
    }
    if (key === 'US' && (count !== (computed.length >= 2 ? computed.length : 0)
        || computed.some(row => count && !Object.hasOwn(pool, row.symbol)))) invalid();
    if (key === 'TW') {
      if (count !== 0 || computed.length !== 0) invalid();
      for (const row of market.rows) {
        if (['sma50', 'sma150', 'sma200', 'sma50_gt150', 'sma50_gt200', 'sma150_gt200',
          'pr_raw', 'rs_line_new_high_3m', 'rs_line_latest_confirmed_high_date'].some(k => row[k] !== null)
            || row.rs_line_checked_sessions !== 0 || row.rs_line_window_complete !== false
            || row.pr_periods.length !== 0) invalid();
      }
    }
    const view = model.markets.find(item => item.sheetName === (key === 'TW' ? '台股' : '美股'));
    view.title = `${key === 'TW' ? '台股' : '美股'}最小可用清單${source.is_demo ? '（合成測試）' : ''}`;
    view.headers[10] = '全市場PR（未就緒）';
    view.headers.push('可計算樣本PR（非全市場）');
    view.priceBasisLabel = key === 'US' ? '拆股調整，不還原現金股利' : '原始收盤價；技術欄位待核對';
    view.scopeLabel = key === 'US'
      ? `最小可用版；樣本PR：${count}／${market.stock_count}檔；非全市場排名，資料補齊後排名可能改變。`
      : `最小可用版；保留${market.stock_count}檔；僅提供當日原始收盤價，均線／RS／PR待股本調整核對。`;
    if (source.is_demo) view.scopeLabel = '合成測試。' + view.scopeLabel;
    view.explanation = key === 'US'
      ? 'S欄僅比較可計算樣本，缺資料股票不入該樣本。全市場PR仍未就緒。63／252為交易日近似。'
      : '未確認的技術欄位不提供數值或真假判斷；沒有行情日報價即顯示資料不足，不以舊價替代。';
    for (const [index,row] of view.rows.entries()) {
      row[10] = '尚未就緒';
      row[16] = key === 'US' ? '全市場PR未就緒' : '技術欄位待核對';
      const symbol=market.rows[index].symbol;
      row.push(Object.hasOwn(pool, symbol) ? pool[symbol] : '資料不足');
    }
  }
  // Put the immediately usable indicator table first.
  model.markets.sort((a,b) => (a.sheetName === '美股' ? -1 : 1) - (b.sheetName === '美股' ? -1 : 1));
  return model;
}
