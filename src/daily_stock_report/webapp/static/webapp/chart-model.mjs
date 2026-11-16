/* Pure chart state: both panes consume the same calendar and viewport. */
const clamp = (value, low, high) => Math.max(low, Math.min(high, value));
const priceFormat=new Intl.NumberFormat('zh-TW',{maximumFractionDigits:6});

export function formatPrice(value) {
  if (!Number.isFinite(value)) throw new RangeError('Invalid display price');
  return value!==0 && Math.abs(value)<.000001?value.toExponential(4):priceFormat.format(value);
}

export function formatVolume(value) {
  if (value === null || value === undefined || !Number.isFinite(Number(value)) || Number(value) < 0) return '—';
  const v = Number(value);
  if (v >= 1e8) return `${(v / 1e8).toLocaleString('zh-TW', { maximumFractionDigits: 2 })}億`;
  if (v >= 1e4) return `${(v / 1e4).toLocaleString('zh-TW', { maximumFractionDigits: 1 })}萬`;
  return v.toLocaleString('zh-TW', { maximumFractionDigits: 0 });
}

export function alignSeries(sessions, candles) {
  if (!Array.isArray(sessions) || sessions.length < 1 || sessions.length > 1000 || !Array.isArray(candles))
    throw new RangeError('Invalid chart series');
  let previous = '';
  for (const day of sessions) {
    if (typeof day !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(day) || day <= previous ||
        !Number.isFinite(Date.parse(day+'T00:00:00Z')) || new Date(day+'T00:00:00Z').toISOString().slice(0,10)!==day)
      throw new RangeError('Invalid market calendar');
    previous=day;
  }
  const allowed = new Set(sessions), rows = new Map();
  previous='';
  for (const raw of candles) {
    if (!raw || typeof raw !== 'object' || !allowed.has(raw.date) || raw.date <= previous)
      throw new RangeError('Invalid candle date');
    const row={date:raw.date};
    for (const field of ['open','high','low','close']) {
      if (!['string','number'].includes(typeof raw[field])) throw new RangeError('Invalid price');
      row[field]=Number(raw[field]);
      if (!Number.isFinite(row[field]) || row[field]<=0) throw new RangeError('Invalid price');
    }
    if (row.low>Math.min(row.open,row.close) || row.high<Math.max(row.open,row.close))
      throw new RangeError('Inconsistent OHLC');
    if (raw.source_volume === false || raw.volume === undefined || raw.volume === null) {
      row.volume = null;
    } else {
      const vol = Number(raw.volume);
      row.volume = (typeof raw.volume !== 'boolean' && Number.isFinite(vol) && vol >= 0 && !(raw.source_ohlcv === false && raw.source_volume !== true && vol === 0)) ? vol : null;
    }
    rows.set(row.date,Object.freeze(row)); previous=row.date;
  }
  return Object.freeze(sessions.map(day=>rows.get(day) ?? null));
}

function bounded(total, first, count) {
  const size=clamp(Math.round(count),Math.min(10,total),total);
  return Object.freeze({total,first:clamp(Math.round(first),0,total-size),count:size});
}

export function makeViewport(total, count=80) {
  if (!Number.isInteger(total) || total<1 || !Number.isInteger(count) || count<1)
    throw new RangeError('Invalid viewport');
  const size=clamp(count,Math.min(10,total),total);
  return bounded(total,total-size,size);
}

export function pan(view, delta) {
  if (!Number.isInteger(delta)) throw new RangeError('Invalid pan');
  return bounded(view.total,view.first+delta,view.count);
}

export function zoom(view, factor, anchor=.5) {
  if (!Number.isFinite(factor) || factor<=0 || !Number.isFinite(anchor) || anchor<0 || anchor>1)
    throw new RangeError('Invalid zoom');
  const count=clamp(Math.round(view.count*factor),Math.min(10,view.total),view.total);
  const position=view.first+anchor*(view.count-1);
  return bounded(view.total,position-anchor*(count-1),count);
}

export function indexAt(view, ratio) {
  if (!Number.isFinite(ratio)) throw new RangeError('Invalid cursor');
  return view.first+Math.round(clamp(ratio,0,1)*(view.count-1));
}

export function visibleEntries(sessions, stock, benchmark, view) {
  if (sessions.length!==view.total || stock.length!==sessions.length || benchmark.length!==sessions.length)
    throw new RangeError('Mismatched chart calendars');
  return Object.freeze(sessions.slice(view.first,view.first+view.count).map((date,offset)=>Object.freeze({
    index:view.first+offset,date,stock:stock[view.first+offset],benchmark:benchmark[view.first+offset],
  })));
}

export function computeSMA(series, period) {
  if (!Array.isArray(series) || !Number.isInteger(period) || period < 1)
    throw new RangeError('Invalid SMA arguments');
  const out = new Array(series.length).fill(null);
  let sum = 0, nulls = 0;
  for (let i = 0; i < series.length; i++) {
    const enter = series[i];
    if (enter && Number.isFinite(enter.close)) sum += enter.close;
    else nulls++;
    if (i >= period) {
      const leave = series[i - period];
      if (leave && Number.isFinite(leave.close)) sum -= leave.close;
      else nulls--;
    }
    if (i >= period - 1 && nulls === 0) out[i] = sum / period;
  }
  return Object.freeze(out);
}

export function computeVolumeSMA(series, period = 20) {
  if (!Array.isArray(series) || !Number.isInteger(period) || period < 1)
    throw new RangeError('Invalid volume SMA arguments');
  const out = new Array(series.length).fill(null);
  let sum = 0, count = 0;
  for (let i = 0; i < series.length; i++) {
    const enter = series[i];
    if (enter && typeof enter.volume === 'number' && Number.isFinite(enter.volume)) {
      sum += enter.volume;
      count++;
    }
    if (i >= period) {
      const leave = series[i - period];
      if (leave && typeof leave.volume === 'number' && Number.isFinite(leave.volume)) {
        sum -= leave.volume;
        count--;
      }
    }
    if (i >= period - 1 && count === period) out[i] = sum / period;
  }
  return Object.freeze(out);
}

export function computeRSLine(stockSeries, benchmarkSeries) {
  if (!Array.isArray(stockSeries) || !Array.isArray(benchmarkSeries) || stockSeries.length !== benchmarkSeries.length)
    throw new RangeError('Mismatched series for RS Line');
  return Object.freeze(stockSeries.map((s, i) => {
    const b = benchmarkSeries[i];
    if (!s || !b || !Number.isFinite(s.close) || !Number.isFinite(b.close) || b.close <= 0) return null;
    return s.close / b.close;
  }));
}

export function screenerValue(row, key) {
  if (Object.hasOwn(row, key)) return row[key];
  return row.indicators?.[key] ?? null;
}

export function matchesScreenerCondition(row, { key, op, value }) {
  const actual = screenerValue(row, key);
  const known = actual !== null && actual !== undefined;
  if (op === 'unknown') return !known;
  if (op === 'known') return known;
  if (op === 'true') return actual === true;
  if (op === 'false') return actual === false;
  if (!known) return false;
  if (op === 'eq') return actual === value;
  if (typeof actual !== 'number' || !Number.isFinite(actual)) return false;
  if (value === '' || value === null || value === undefined || !Number.isFinite(Number(value))) return false;
  const target = Number(value);
  if (op === 'gte') return actual >= target;
  if (op === 'lte') return actual <= target;
  if (op === 'gt') return actual > target;
  if (op === 'lt') return actual < target;
  return false;
}

export function filterScreenerStocks(stocks, { kind = '', mode = 'strong', sectorId = '', query = '', filters = [] } = {}) {
  if (!Array.isArray(stocks)) return [];
  const q = typeof query === 'string' ? query.trim().toLowerCase() : '';
  return stocks.filter(row => {
    if (kind === 'stock') {
      if (row.kind && !['common_stock', 'adr', 'reit', 'stock'].includes(row.kind)) return false;
    } else if (kind === 'etf') {
      if (!['etf', 'etv', 'ets', 'etn'].includes(row.kind)) return false;
    } else if (kind === 'fund_other') {
      if (!['fund', 'sp', 'pfd'].includes(row.kind)) return false;
    } else if (kind && row.kind !== kind) {
      return false;
    }
    if (mode === 'strong' && !row.strong_match) return false;
    if (mode === 'rs_high' && !row.rs_new_high) return false;
    if (mode === 'aligned' && !row.aligned) return false;
    if (sectorId && (!Array.isArray(row.sector_ids) || !row.sector_ids.includes(sectorId))) return false;
    if (!filters.every(condition => matchesScreenerCondition(row, condition))) return false;
    if (q) {
      const hay = `${row.symbol || ''} ${row.name || ''} ${(row.sector_names || []).join(' ')}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

export function sortScreenerStocks(stocks, sortBy = 'strong_pr') {
  if (!Array.isArray(stocks)) return [];
  const copy = [...stocks];
  copy.sort((a, b) => {
    if (sortBy === 'symbol_asc') return String(a.symbol || '').localeCompare(String(b.symbol || ''));
    if (sortBy === 'pr_desc') {
      const dPr = (b.eff_pr ?? -1) - (a.eff_pr ?? -1);
      if (dPr !== 0) return dPr;
      const dSt = Number(Boolean(b.strong_match)) - Number(Boolean(a.strong_match));
      return dSt !== 0 ? dSt : String(a.symbol || '').localeCompare(String(b.symbol || ''));
    }
    const dSt = Number(Boolean(b.strong_match)) - Number(Boolean(a.strong_match));
    if (dSt !== 0) return dSt;
    const dPr = (b.eff_pr ?? -1) - (a.eff_pr ?? -1);
    return dPr !== 0 ? dPr : String(a.symbol || '').localeCompare(String(b.symbol || ''));
  });
  return copy;
}

export function tradingViewUrl(market, symbol, exchange = '') {
  const sym = encodeURIComponent(String(symbol || '').trim());
  if (market === 'TW') {
    const ex = String(exchange || '');
    if (ex.includes('興櫃') || ex === 'ESB' || ex === 'emerging') return `https://www.tradingview.com/chart/?symbol=${sym}`;
    const prefix = ex.includes('櫃') || ex === 'TPEx' || ex === 'OTC' ? 'TPEX' : 'TWSE';
    return `https://www.tradingview.com/chart/?symbol=${prefix}%3A${sym}`;
  }
  const ex = String(exchange || '').toLowerCase();
  if (ex.includes('nasdaq') || ex === 'xnas') return `https://www.tradingview.com/chart/?symbol=NASDAQ%3A${sym}`;
  if (ex.includes('american') || ex.includes('arca') || ex === 'xase' || ex === 'arcx') return `https://www.tradingview.com/chart/?symbol=AMEX%3A${sym}`;
  if (ex.includes('bzx') || ex === 'bats') return `https://www.tradingview.com/chart/?symbol=CBOE%3A${sym}`;
  if (ex.includes('nyse') || ex === 'xnys') return `https://www.tradingview.com/chart/?symbol=NYSE%3A${sym}`;
  return `https://www.tradingview.com/chart/?symbol=${sym}`;
}
