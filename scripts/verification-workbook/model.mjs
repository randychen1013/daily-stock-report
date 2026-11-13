// Presentation only: the authoritative exact calculations live in verification.py.
export const headers = ['股票代碼', '名稱', '上市櫃／交易所', '收盤價', 'SMA50', 'SMA150', 'SMA200',
  '50 > 150', '50 > 200', '150 > 200', 'PR（1–99）', 'PR期間（交易日）',
  '近3月RS線曾創年高', '最近可確認創高日', '可判斷日數', '63日窗口完整', 'PR狀態', '資料說明'];

function invalid() { throw new Error('Invalid verification export'); }
function literal(value) {
  if (typeof value !== 'string' || value.length > 1000) invalid();
  return /^[=+\-@\t\r]/.test(value) ? "'" + value : value;
}
function day(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) invalid();
  const result = new Date(value + 'T00:00:00Z');
  if (!Number.isFinite(result.getTime()) || result.toISOString().slice(0, 10) !== value) invalid();
  return result;
}
function numeric(value) {
  if (value === null) return '資料不足';
  if (typeof value !== 'number' || !Number.isFinite(value)) invalid();
  return value;
}
function flag(value) {
  if (value === null) return '資料不足';
  if (typeof value !== 'boolean') invalid();
  return value ? '是' : '否';
}
const reasonLabels = {
  insufficient_sma50_history: '50日歷史不足', insufficient_sma150_history: '150日歷史不足',
  insufficient_sma200_history: '200日歷史不足', missing_sma50_price: '50日價格缺漏',
  missing_sma150_price: '150日價格缺漏', missing_sma200_price: '200日價格缺漏',
  missing_benchmark: '未設定大盤', insufficient_rs_line_history: 'RS線歷史不足',
  missing_rs_line_price: 'RS線窗口價格缺漏',
};
const prLabels = {ranked: '已排名', blocked_incomplete: '來源不完整',
  insufficient_history: '歷史不足', insufficient_population: '排名樣本不足'};
const scoreLabels = {missing_series: '缺少價格序列', missing_required_bar: 'PR期間價格缺漏',
  insufficient_history: '不足64個交易日，暫無PR',
  unverified_listing_history: '上市歷史尚未確認，不能當新股計算PR',
  insufficient_observed_history: '已知為舊股，觀測期間不足一年'};

function qualityNotes(row, schema, asOfDate) {
  if (schema !== '4') return [];
  if (typeof row.history_sessions_is_lower_bound !== 'boolean'
      || !Number.isInteger(row.history_sessions) || row.history_sessions < 0
      || !Array.isArray(row.score_reason_codes) || !Array.isArray(row.score_missing_dates)
      || row.score_reason_codes.some(code => typeof code !== 'string' || !Object.hasOwn(scoreLabels, code))) invalid();
  for (const value of [row.listed_on, row.history_start]) {
    if (value !== null && day(value) > asOfDate) invalid();
  }
  if (row.history_sessions_is_lower_bound && row.history_sessions < 253
      && (row.score_status !== 'source_incomplete' || row.pr !== null || row.pr_periods.length !== 0)) invalid();
  const notes = row.score_reason_codes.map(code => scoreLabels[code]);
  if (row.pr_status === 'blocked_incomplete' && row.score_status === 'computed') {
    notes.push('本市場有其他股票資料缺漏，PR暫停排名');
  }
  const dates = row.score_missing_dates;
  if (dates.some(value => day(value) > asOfDate)) invalid();
  if (dates.length) notes.push(`PR缺價日期：${dates.slice(0, 3).join('、')}${dates.length > 3 ? ` 等${dates.length}日` : ''}`);
  return notes;
}

export function prepareWorkbook(source, metadata = {}) {
  if (!source || typeof source.is_demo !== 'boolean' || source.scope !== 'declared_snapshot_universe'
      || !Array.isArray(source.markets) || source.markets.length !== 2) invalid();
  const basis = {'split-adjusted-price-v1': '股本事件還原價',
    'provider-close-unverified-v1': '未核實來源價'}[source.price_basis];
  if (!basis) invalid();
  const seenMarkets = new Set();
  const markets = source.markets.map(market => {
    if (!['TW', 'US'].includes(market.market) || seenMarkets.has(market.market)
        || !Array.isArray(market.rows) || !market.rows.length || market.rows.length > 1048570
        || market.stock_count !== market.rows.length
        || market.ranked_count !== market.rows.filter(row => row.pr !== null).length) invalid();
    seenMarkets.add(market.market);
    const asOfDate = day(market.as_of), seen = new Set();
    if (market.benchmark !== null && typeof market.benchmark !== 'string') invalid();
    const rows = market.rows.map(row => {
      if (typeof row.symbol !== 'string' || !row.symbol || seen.has(row.symbol)) invalid();
      seen.add(row.symbol);
      if (row.pr !== null && (!Number.isInteger(row.pr) || row.pr < 1 || row.pr > 99)) invalid();
      if (!prLabels[row.pr_status] || ((row.pr !== null) !== (row.pr_status === 'ranked'))) invalid();
      if (!Array.isArray(row.pr_periods) || row.pr_periods.some(p => ![63, 126, 189, 252].includes(p))) invalid();
      for (const [left, right, result] of [['sma50', 'sma150', 'sma50_gt150'],
        ['sma50', 'sma200', 'sma50_gt200'], ['sma150', 'sma200', 'sma150_gt200']]) {
        const missing = row[left] === null || row[right] === null;
        if ((missing && row[result] !== null) || (!missing && typeof row[result] !== 'boolean')) invalid();
      }
      const checked = row.rs_line_checked_sessions;
      if (!Number.isInteger(checked) || checked < 0 || checked > 63 || row.rs_line_requested_sessions !== 63
          || row.rs_line_window_complete !== (checked === 63)) invalid();
      let highDate;
      if (row.rs_line_new_high_3m === true) {
        highDate = day(row.rs_line_latest_confirmed_high_date);
        if (highDate > asOfDate || checked === 0) invalid();
      } else {
        if (row.rs_line_latest_confirmed_high_date !== null) invalid();
        if (row.rs_line_new_high_3m === false && checked !== 63) invalid();
        if (row.rs_line_new_high_3m === null && checked === 63) invalid();
        highDate = row.rs_line_new_high_3m === null ? '資料不足' : '無創高';
      }
      const reasons = [...(row.ma_reason_codes ?? []), ...(row.rs_line_reason_codes ?? [])];
      if (reasons.some(code => typeof code !== 'string' || !reasonLabels[code])) invalid();
      const info = metadata[market.market]?.[row.symbol] ?? {};
      const venue = {TWSE: '上市', TSE: '上市', TPEx: '上櫃', OTC: '上櫃', TIB: '上市（創新板）',
        XNAS: 'Nasdaq', XNYS: 'NYSE', XASE: 'NYSE American'}[info.venue] ?? info.venue ?? '未提供';
      const sourceNotes = info.notes ?? [];
      if (!Array.isArray(sourceNotes) || sourceNotes.some(note => typeof note !== 'string')) invalid();
      const notes = [...reasons.map(code => reasonLabels[code]),
        ...qualityNotes(row, source.schema_version, asOfDate), ...sourceNotes];
      return [literal(row.symbol), literal(info.name ?? '未提供'), literal(venue), numeric(row.close),
        numeric(row.sma50), numeric(row.sma150), numeric(row.sma200),
        flag(row.sma50_gt150), flag(row.sma50_gt200), flag(row.sma150_gt200),
        row.pr === null ? '資料不足' : row.pr, row.pr_periods.join(', '), flag(row.rs_line_new_high_3m),
        highDate, checked, flag(row.rs_line_window_complete),
        row.pr_status === 'ranked' && row.short_history ? '短歷史排名' : prLabels[row.pr_status],
        literal([...new Set(notes)].join('；') || '—')];
    });
    const name = market.market === 'TW' ? '台股' : '美股';
    return {sheetName: name, title: name + '驗證清單' + (source.is_demo ? '（合成測試）' : ''),
      asOfDate, currency: market.market === 'TW' ? 'TWD' : 'USD',
      benchmark: market.benchmark === null ? '未設定' : literal(market.benchmark),
      stockCount: market.stock_count, rankedCount: market.ranked_count, headers: [...headers], rows};
  });
  return {isDemo: source.is_demo, scopeLabel: source.is_demo
    ? '合成測試，不是實際市場清單' : '宣告母體，完整來源仍須核對', priceBasisLabel: basis, markets};
}
