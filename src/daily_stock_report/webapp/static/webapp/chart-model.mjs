/* Pure chart state: both panes consume the same calendar and viewport. */
const clamp = (value, low, high) => Math.max(low, Math.min(high, value));
const priceFormat=new Intl.NumberFormat('zh-TW',{maximumFractionDigits:6});

export function formatPrice(value) {
  if (!Number.isFinite(value)) throw new RangeError('Invalid display price');
  return value!==0 && Math.abs(value)<.000001?value.toExponential(4):priceFormat.format(value);
}

export function formatPctChange(value, digits = 2) {
  if (value === null || value === undefined || typeof value === 'boolean') return '—';
  const num = Number(value);
  if (!Number.isFinite(num)) return '—';
  if (Math.abs(num) < 10 ** (-digits) / 2) return `${(0).toFixed(digits)}%`;
  return `${num > 0 ? '+' : ''}${num.toFixed(digits)}%`;
}

export function filterSectorOptions(sectors, query = '') {
  if (!Array.isArray(sectors)) return [];
  const q = typeof query === 'string' ? query.trim().toLowerCase() : '';
  if (!q) return sectors;
  return sectors.filter(sec => `${sec?.name || ''} ${sec?.sector_id || ''}`.toLowerCase().includes(q));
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
      if (field !== 'close' && raw.source_ohlcv === false) {
        row[field] = null;
        continue;
      }
      if (!['string','number'].includes(typeof raw[field])) throw new RangeError('Invalid price');
      row[field]=Number(raw[field]);
      if (!Number.isFinite(row[field]) || row[field]<=0) throw new RangeError('Invalid price');
    }
    if (row.open !== null && (row.low>Math.min(row.open,row.close) || row.high<Math.max(row.open,row.close)))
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
  if (!row || typeof row !== 'object') return null;
  if (Object.hasOwn(row, key)) return row[key];
  if (key === 'rs_today_high') return row.indicators?.rs_today_at_high ?? null;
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

export function closeHigh(row, days) {
  const valid = row.indicators?.close_valid_span;
  const high = row.indicators?.close_high_span;
  if (!Number.isInteger(days) || days < 2 || days > 1000 ||
      !Number.isInteger(valid) || valid < days || !Number.isInteger(high)) return null;
  return high >= days;
}

export function validRangeLimit(rule) {
  if (!rule || typeof rule !== 'object' || Array.isArray(rule) || Object.keys(rule).length !== 3) return false;
  const {days, offset, max_pct} = rule;
  return [days, offset, max_pct].every(Number.isInteger) && days >= 2 && offset >= 0
    && days + offset <= 252 && max_pct >= 1 && max_pct <= 100;
}

export function validContraction(rule) {
  if (!rule || typeof rule !== 'object' || Array.isArray(rule) || Object.keys(rule).length !== 6) return false;
  const {metric, recent, prior, gap, offset, min_pct} = rule;
  return ['range', 'true_range', 'log_std'].includes(metric) && [recent, prior, gap, offset, min_pct].every(Number.isInteger)
    && recent >= 2 && prior >= 2 && gap >= 0 && offset >= 0 && recent + prior + gap + offset <= 252
    && min_pct >= 1 && min_pct <= 100;
}

export function filterScreenerStocks(
  stocks,
  { kind = '', mode = 'strong', sectorId = '', query = '', filters = [], symbols = null, excludeSymbols = null,
    highDays = null, contractionMatches = null, widthMatches = null } = {},
) {
  if (!Array.isArray(stocks)) return [];
  const q = typeof query === 'string' ? query.trim().toLowerCase() : '';
  const symSet = symbols instanceof Set
    ? symbols
    : (Array.isArray(symbols) ? new Set(symbols.map(s => String(s || '').trim().toUpperCase()).filter(Boolean)) : null);
  const exclSet = excludeSymbols instanceof Set
    ? excludeSymbols
    : (Array.isArray(excludeSymbols) ? new Set(excludeSymbols.map(s => String(s || '').trim().toUpperCase()).filter(Boolean)) : null);
  return stocks.filter(row => {
    const rowSym = String(row.symbol || '').toUpperCase();
    if (symSet && !symSet.has(rowSym)) return false;
    if (exclSet && exclSet.has(rowSym)) return false;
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
    if (mode === 'minervini') {
      if (
        row.aligned !== true ||
        screenerValue(row, 'sma200_rising_1m') !== true ||
        screenerValue(row, 'above_52w_low_25pct') !== true ||
        screenerValue(row, 'within_52w_high_25pct') !== true ||
        typeof row.eff_pr !== 'number' ||
        row.eff_pr < 70
      ) {
        return false;
      }
    }
    if (mode === 'rs_high' && !row.rs_new_high) return false;
    if (mode === 'aligned' && !row.aligned) return false;
    if (sectorId && (!Array.isArray(row.sector_ids) || !row.sector_ids.includes(sectorId))) return false;
    if (highDays !== null && closeHigh(row, highDays) !== true) return false;
    if (widthMatches !== null && !Object.hasOwn(widthMatches, row.symbol)) return false;
    if (contractionMatches !== null && !Object.hasOwn(contractionMatches, row.symbol)) return false;
    if (!filters.every(condition => matchesScreenerCondition(row, condition))) return false;
    if (q) {
      const hay = `${row.symbol || ''} ${row.name || ''} ${(row.sector_names || []).join(' ')}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

const NUMERIC_SORT_SPECS = {
  ret1_desc: ['return_1', -1],
  ret1_asc: ['return_1', 1],
  ret5_desc: ['return_5', -1],
  ret20_desc: ['return_20', -1],
  vol_ratio_desc: ['volume_ratio20', -1],
  turnover_desc: ['avg_turnover20', -1],
  near_high_asc: ['pct_below_52w_high', 1],
  mcap_desc: ['market_cap', -1],
};

export const ALLOWED_SCREENER_SORTS = [
  'strong_pr',
  'pr_desc',
  ...Object.keys(NUMERIC_SORT_SPECS),
  'rs_gain_desc',
  'symbol_asc',
];

export function sortScreenerStocks(stocks, sortBy = 'strong_pr', rsGains = null, { fromUrl = false } = {}) {
  if (!Array.isArray(stocks)) return [];
  const copy = [...stocks];
  const numericSpec = NUMERIC_SORT_SPECS[sortBy];
  const compareSymbols = (a, b) => {
    const left = String(a.symbol || '');
    const right = String(b.symbol || '');
    if (!fromUrl) return left.localeCompare(right);
    if (left === right) return 0;
    return left < right ? -1 : 1;
  };
  copy.sort((a, b) => {
    if (sortBy === 'symbol_asc') return compareSymbols(a, b);
    if (numericSpec) {
      const [field, dir] = numericSpec;
      const av = screenerValue(a, field);
      const bv = screenerValue(b, field);
      const aOk = typeof av === 'number' && Number.isFinite(av);
      const bOk = typeof bv === 'number' && Number.isFinite(bv);
      if (aOk !== bOk) return aOk ? -1 : 1;
      if (aOk && av !== bv) return dir * (av - bv);
      const dPr = (b.eff_pr ?? -1) - (a.eff_pr ?? -1);
      return dPr !== 0 ? dPr : compareSymbols(a, b);
    }
    if (sortBy === 'rs_gain_desc' && rsGains) {
      const aGain = typeof rsGains[a.symbol] === 'number' && Number.isFinite(rsGains[a.symbol]) ? rsGains[a.symbol] : -Infinity;
      const bGain = typeof rsGains[b.symbol] === 'number' && Number.isFinite(rsGains[b.symbol]) ? rsGains[b.symbol] : -Infinity;
      if (bGain !== aGain) return bGain - aGain;
    }
    if (sortBy === 'pr_desc') {
      const dPr = (b.eff_pr ?? -1) - (a.eff_pr ?? -1);
      if (dPr !== 0) return dPr;
      const dSt = Number(Boolean(b.strong_match)) - Number(Boolean(a.strong_match));
      return dSt !== 0 ? dSt : compareSymbols(a, b);
    }
    const dSt = Number(Boolean(b.strong_match)) - Number(Boolean(a.strong_match));
    if (dSt !== 0) return dSt;
    const dPr = (b.eff_pr ?? -1) - (a.eff_pr ?? -1);
    return dPr !== 0 ? dPr : compareSymbols(a, b);
  });
  return copy;
}

export function adjacentSymbols(stocks, currentSymbol) {
  if (!Array.isArray(stocks) || stocks.length === 0) {
    return { prev: null, next: null, index: -1, total: 0 };
  }
  const index = stocks.findIndex(item => item?.symbol === currentSymbol);
  if (index < 0) {
    return { prev: null, next: null, index: -1, total: stocks.length };
  }
  return {
    prev: index > 0 ? stocks[index - 1].symbol : null,
    next: index + 1 < stocks.length ? stocks[index + 1].symbol : null,
    index,
    total: stocks.length,
  };
}

const ALLOWED_FILTER_OPS = new Set(['true', 'false', 'known', 'unknown', 'eq', 'gte', 'lte', 'gt', 'lt']);

export function sanitizeScreenerDraft(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
  const str = (v, max = 80) => (typeof v === 'string' ? v.trim().slice(0, max) : '');
  const pick = (v, allowed, fallback) => (allowed.includes(v) ? v : fallback);
  const filters = Array.isArray(raw.filters)
    ? raw.filters
        .filter(item => item && typeof item === 'object' && typeof item.key === 'string' && /^[a-z0-9_]{1,64}$/.test(item.key.trim()) && ALLOWED_FILTER_OPS.has(item.op))
        .slice(0, 80)
        .flatMap(item => {
          const key = item.key.trim();
          const op = item.op;
          if (op === 'eq') {
            const v = str(item.value, 40);
            return v ? [{ key, op, value: v }] : [];
          }
          if (['gte', 'lte', 'gt', 'lt'].includes(op)) {
            const n = Number(item.value);
            return item.value !== '' && item.value !== null && Number.isFinite(n) ? [{ key, op, value: n }] : [];
          }
          return [{ key, op }];
        })
    : [];
  const rawRs = raw.rs_compare ?? raw.rsCompare;
  let rsCompare = null;
  if (rawRs && typeof rawRs === 'object' && !Array.isArray(rawRs)) {
    const benchmark = str(rawRs.benchmark, 40);
    const first = str(rawRs.first, 16);
    const second = str(rawRs.second, 16);
    if (benchmark && /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(first) && /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(second) && first < second) {
      const mg = rawRs.min_gain_pct;
      const mgNum = mg === '' || mg === null || mg === undefined ? null : Number(mg);
      rsCompare = {
        benchmark,
        first,
        second,
        min_gain_pct: mgNum !== null && Number.isFinite(mgNum) && mgNum >= -100 && mgNum <= 10000 ? mgNum : null,
        require_non_decline: Boolean(rawRs.require_non_decline ?? rawRs.non_decline),
      };
    }
  }
  const barsNum = Number(raw.bars);
  return {
    kind: pick(raw.kind, ['', 'stock', 'etf', 'fund_other', 'emerging'], ''),
    mode: pick(raw.mode, ['all', 'strong', 'minervini', 'rs_high', 'aligned'], 'all'),
    sector_id: str(raw.sector_id ?? raw.sector, 80),
    sort_by: pick(raw.sort_by ?? raw.sort, ALLOWED_SCREENER_SORTS, 'strong_pr'),
    pr_scope: pick(raw.pr_scope, ['', 'formal', 'sample', 'unknown'], ''),
    exchange: str(raw.exchange, 40),
    pr_min_operator: pick(raw.pr_min_operator, ['gte', 'gt'], 'gte'),
    dual: typeof raw.dual === 'boolean' ? raw.dual : true,
    lock_lower: typeof (raw.lock_lower ?? raw.lockLower) === 'boolean' ? Boolean(raw.lock_lower ?? raw.lockLower) : true,
    lower_symbol: str(raw.lower_symbol ?? raw.lowerSymbol, 40),
    scale_mode: pick(raw.scale_mode ?? raw.scaleMode, ['linear', 'log'], 'linear'),
    show_volume: typeof (raw.show_volume ?? raw.showVolume) === 'boolean' ? Boolean(raw.show_volume ?? raw.showVolume) : true,
    bars: Number.isInteger(barsNum) && barsNum >= 10 && barsNum <= 1000 ? barsNum : 126,
    sub_mode: pick(raw.sub_mode ?? raw.subMode, ['benchmark', 'rs', 'rs_and_bench', 'volume'], 'benchmark'),
    filters,
    high_days: Number.isInteger(raw.high_days) && raw.high_days >= 2 && raw.high_days <= 1000 ? raw.high_days : null,
    range_limit: validRangeLimit(raw.range_limit) ? {...raw.range_limit} : null,
    contraction: validContraction(raw.contraction) ? {...raw.contraction} : null,
    rs_compare: rsCompare,
  };
}

export function adaptConfigForMarket(
  rawConfig,
  { defaultBenchmark = '', validSectorIds = null, validExchanges = null, validSymbols = null, preserveUrlFilters = false } = {},
) {
  const cfg = sanitizeScreenerDraft(rawConfig);
  if (!cfg) return null;
  const keepSector = preserveUrlFilters || !cfg.sector_id || !validSectorIds || validSectorIds.has(cfg.sector_id);
  const keepExchange = !cfg.exchange || !validExchanges || validExchanges.has(cfg.exchange);
  const filters = cfg.filters.filter(item => {
    if (item.key !== 'exchange' || item.op !== 'eq') return true;
    return preserveUrlFilters || !validExchanges || validExchanges.has(item.value);
  });
  const keepLower = cfg.lower_symbol && (!validSymbols || validSymbols.has(cfg.lower_symbol));
  const rsCompare = cfg.rs_compare
    ? {
        ...cfg.rs_compare,
        benchmark:
          !validSymbols || validSymbols.has(cfg.rs_compare.benchmark)
            ? cfg.rs_compare.benchmark
            : (defaultBenchmark || cfg.rs_compare.benchmark),
      }
    : null;
  return {
    ...cfg,
    sector_id: keepSector ? cfg.sector_id : '',
    exchange: keepExchange ? cfg.exchange : '',
    lower_symbol: keepLower ? cfg.lower_symbol : (defaultBenchmark || cfg.lower_symbol),
    filters,
    rs_compare: rsCompare,
  };
}

const STATELESS_URL_KEYS = [
  'symbols',
  'exclude',
  'label',
  'kind',
  'mode',
  'sort',
  'min_pr',
  'filters',
  'rs_bench',
  'rs_first',
  'rs_second',
  'rs_min_gain',
  'rs_non_decline',
];

function parseUrlSymbolCsv(rawCsv) {
  if (rawCsv === null || rawCsv === undefined) return null;
  const seen = new Set();
  const parsed = [];
  for (const part of String(rawCsv).split(',')) {
    const sym = part.trim().toUpperCase();
    if (!sym || sym.includes('..') || !/^[A-Z0-9][A-Z0-9._-]{0,31}$/.test(sym)) continue;
    if (seen.has(sym)) continue;
    seen.add(sym);
    parsed.push(sym);
    if (parsed.length >= 300) break;
  }
  return parsed.length ? parsed : null;
}

export function parseScreenerUrlOverrides(searchStr = '') {
  if (typeof searchStr !== 'string' || !searchStr) return null;
  const params = new URLSearchParams(searchStr);
  if (!STATELESS_URL_KEYS.some(key => params.has(key))) return null;

  const symbols = params.has('symbols') ? parseUrlSymbolCsv(params.get('symbols')) : null;
  const excludeSymbols = params.has('exclude') ? parseUrlSymbolCsv(params.get('exclude')) : null;

  const invalidSymbols = (params.has('symbols') && symbols === null) || (params.has('exclude') && excludeSymbols === null);

  const rawLabel = params.get('label') || '';
  const label = Array.from(rawLabel.trim())
    .filter(ch => {
      const code = ch.charCodeAt(0);
      return code >= 32 && code !== 127;
    })
    .join('')
    .slice(0, 40);

  let rawFilters = [];
  const filtersParam = params.get('filters');
  if (filtersParam) {
    try {
      const decoded = JSON.parse(filtersParam);
      if (Array.isArray(decoded)) rawFilters = decoded;
    } catch {}
  }

  const minPrParam = params.get('min_pr');
  if (minPrParam !== null && minPrParam.trim() !== '') {
    const minPrNum = Number(minPrParam);
    if (Number.isFinite(minPrNum)) {
      const hasPr = rawFilters.some(f => f && f.key === 'eff_pr' && (f.op === 'gte' || f.op === 'gt'));
      if (!hasPr) rawFilters = [...rawFilters, { key: 'eff_pr', op: 'gte', value: minPrNum }];
    }
  }

  let rawRs = null;
  if (params.get('rs_bench') && params.get('rs_first') && params.get('rs_second')) {
    rawRs = {
      benchmark: params.get('rs_bench'),
      first: params.get('rs_first'),
      second: params.get('rs_second'),
      min_gain_pct: params.get('rs_min_gain'),
      require_non_decline: params.get('rs_non_decline') === '1' || params.get('rs_non_decline') === 'true',
    };
  }

  const config = sanitizeScreenerDraft({
    kind: params.get('kind') || '',
    mode: params.get('mode') || 'all',
    sector_id: params.get('sector') || '',
    sort_by: params.get('sort') || 'strong_pr',
    filters: rawFilters,
    rs_compare: rawRs,
  });
  if (!config) return null;

  return {
    hasExternalOverrides: true,
    symbols: invalidSymbols ? [] : symbols,
    invalidSymbols,
    excludeSymbols,
    label,
    config,
  };
}

export function partitionConfigFiltersForDom(
  cfg,
  { booleanKeys = new Set(), numericKeys = new Set(), validExchanges = null } = {},
) {
  const rawFilters = Array.isArray(cfg?.filters) ? cfg.filters : [];
  let prScope = ['formal', 'sample', 'unknown'].includes(cfg?.pr_scope) ? cfg.pr_scope : '';
  let exchange = typeof cfg?.exchange === 'string' && cfg.exchange && (!validExchanges || validExchanges.has(cfg.exchange))
    ? cfg.exchange
    : '';
  let prMinOperator = cfg?.pr_min_operator === 'gt' ? 'gt' : 'gte';

  const consumed = new Set();

  if (!prScope) {
    const idxPrKnown = rawFilters.findIndex((c, i) => !consumed.has(i) && c.key === 'pr' && c.op === 'known');
    const idxPrUnknown = rawFilters.findIndex((c, i) => !consumed.has(i) && c.key === 'pr' && c.op === 'unknown');
    const idxSampleKnown = rawFilters.findIndex((c, i) => !consumed.has(i) && c.key === 'sample_pr' && c.op === 'known');
    const idxEffUnknown = rawFilters.findIndex((c, i) => !consumed.has(i) && c.key === 'eff_pr' && c.op === 'unknown');
    if (idxPrKnown >= 0) {
      prScope = 'formal';
      consumed.add(idxPrKnown);
    } else if (idxPrUnknown >= 0 && idxSampleKnown >= 0) {
      prScope = 'sample';
      consumed.add(idxPrUnknown);
      consumed.add(idxSampleKnown);
    } else if (idxEffUnknown >= 0) {
      prScope = 'unknown';
      consumed.add(idxEffUnknown);
    }
  } else if (prScope === 'formal') {
    const idx = rawFilters.findIndex(c => c.key === 'pr' && c.op === 'known');
    if (idx >= 0) consumed.add(idx);
  } else if (prScope === 'sample') {
    const idxU = rawFilters.findIndex(c => c.key === 'pr' && c.op === 'unknown');
    const idxS = rawFilters.findIndex(c => c.key === 'sample_pr' && c.op === 'known');
    if (idxU >= 0 && idxS >= 0) {
      consumed.add(idxU);
      consumed.add(idxS);
    }
  } else if (prScope === 'unknown') {
    const idx = rawFilters.findIndex(c => c.key === 'eff_pr' && c.op === 'unknown');
    if (idx >= 0) consumed.add(idx);
  }

  const booleanSelects = {};
  const numericInputs = {};
  const extraFilters = [];

  for (let i = 0; i < rawFilters.length; i += 1) {
    if (consumed.has(i)) continue;
    const cond = rawFilters[i];
    if (cond.key === 'exchange' && cond.op === 'eq' && exchange && cond.value === exchange) continue;
    if (cond.key === 'exchange' && cond.op === 'eq' && !exchange) {
      const valStr = String(cond.value ?? '');
      if (valStr && (!validExchanges || validExchanges.has(valStr))) {
        exchange = valStr;
        continue;
      }
    }
    if (booleanKeys.has(cond.key) && ['true', 'false', 'unknown'].includes(cond.op) && !(cond.key in booleanSelects)) {
      booleanSelects[cond.key] = cond.op;
      continue;
    }
    if (cond.key === 'eff_pr' && (cond.op === 'gte' || cond.op === 'gt') && !('eff_pr:gte' in numericInputs) && cond.value !== undefined) {
      prMinOperator = cond.op;
      numericInputs['eff_pr:gte'] = String(cond.value);
      continue;
    }
    if (numericKeys.has(cond.key) && (cond.op === 'gte' || cond.op === 'lte') && !(`${cond.key}:${cond.op}` in numericInputs) && cond.value !== undefined) {
      numericInputs[`${cond.key}:${cond.op}`] = String(cond.value);
      continue;
    }
    extraFilters.push(cond);
  }

  return {
    prScope,
    exchange,
    prMinOperator,
    booleanSelects,
    numericInputs,
    extraFilters,
  };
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

export function watchlistCsvEndpoint(watchlistsUrl, watchlistId) {
  const base = String(watchlistsUrl || '').trim();
  const id = String(watchlistId || '').trim();
  if (!base || !id) return '';
  const prefix = base.endsWith('/') ? base : `${base}/`;
  return `${prefix}${encodeURIComponent(id)}/csv/`;
}

export function parseCsvDownloadFilename(contentDisposition, fallbackName = 'watchlist.csv') {
  const header = String(contentDisposition || '');
  let candidate = '';
  const utf8Match = header.match(/filename\*\s*=\s*UTF-8''([^;\r\n]+)/i);
  if (utf8Match?.[1]) {
    try {
      candidate = decodeURIComponent(utf8Match[1].trim());
    } catch {
      candidate = utf8Match[1].trim();
    }
  }
  if (!candidate) {
    const asciiMatch = header.match(/filename\s*=\s*"([^"\r\n]+)"/i) || header.match(/filename\s*=\s*([^;\s\r\n]+)/i);
    if (asciiMatch?.[1]) candidate = asciiMatch[1].trim();
  }
  const raw = candidate || String(fallbackName || 'watchlist.csv');
  const basename = raw.split(/[\\/]/).pop() || '';
  const cleaned = basename.replace(/[\\/:*?"<>|\x00-\x1f\x7f]+/g, '_').replace(/^\.+/, '').trim();
  if (!cleaned) return 'watchlist.csv';
  return cleaned.toLowerCase().endsWith('.csv') ? cleaned : `${cleaned}.csv`;
}

export async function downloadWatchlistCsv(
  watchlistsUrl,
  watchlist,
  {
    origin = typeof location !== 'undefined' ? location.origin : 'http://localhost',
    fetchImpl = typeof fetch !== 'undefined' ? fetch : null,
    urlApi = typeof URL !== 'undefined' ? URL : null,
    doc = typeof document !== 'undefined' ? document : null,
  } = {},
) {
  const csvUrl = watchlistCsvEndpoint(watchlistsUrl, watchlist?.id);
  if (!csvUrl || !fetchImpl) throw new Error('目前無法匯出 CSV。');
  const parsed = new URL(csvUrl, origin);
  if (parsed.origin !== origin) throw new Error('不允許跨網域請求。');
  const resp = await fetchImpl(parsed, {
    method: 'GET',
    credentials: 'same-origin',
    cache: 'no-store',
    headers: { Accept: 'text/csv, application/json' },
  });
  if (resp.redirected) throw new Error('登入狀態已失效，請重新整理登入。');
  if (!resp.ok) {
    let body = {};
    try { body = await resp.json(); } catch {}
    const msg = (body?.error && typeof body.error === 'object' ? body.error.message : null) || body?.message;
    throw new Error(msg || '匯出 CSV 失敗，請稍後重試。');
  }
  const ct = resp.headers?.get?.('content-type') || '';
  if (!ct.includes('text/csv')) {
    throw new Error('登入狀態已失效，請重新整理登入。');
  }
  const market = watchlist?.market || 'TW';
  const name = watchlist?.name || 'watchlist';
  const filename = parseCsvDownloadFilename(
    resp.headers?.get?.('content-disposition'),
    `watchlist-${market}-${name}.csv`,
  );
  const blob = await resp.blob();
  if (urlApi && typeof urlApi.createObjectURL === 'function' && doc && typeof doc.createElement === 'function') {
    const objectUrl = urlApi.createObjectURL(blob);
    try {
      const link = doc.createElement('a');
      link.href = objectUrl;
      link.download = filename;
      link.rel = 'noopener';
      link.click();
    } finally {
      setTimeout(() => urlApi.revokeObjectURL?.(objectUrl), 1000);
    }
  }
  return filename;
}
