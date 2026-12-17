/* Daily market workspace. Conditions are local views of an immutable daily result. */
import {
  adaptConfigForMarket,
  adjacentSymbols,
  alignSeries,
  closeHigh,
  validContraction,
  validRangeLimit,
  computeRSLine,
  computeSMA,
  computeVolumeSMA,
  downloadWatchlistCsv,
  filterScreenerStocks,
  filterSectorOptions,
  formatPctChange,
  formatPrice,
  formatVolume,
  parseScreenerUrlOverrides,
  partitionConfigFiltersForDom,
  sanitizeScreenerDraft,
  screenerValue,
  sortScreenerStocks,
  tradingViewUrl,
} from './chart-model.mjs?v=20261218c';
import { createSyncChartController } from './chart-renderer.mjs?v=20261218c';

const app = typeof document !== 'undefined' ? document.getElementById('screener-app') : null;
const $ = id => document.getElementById(id);

export function resolveScreenerHydrationPlan({
  explicitSector = '',
  draft = null,
  defaultPreset = null,
  urlOverrides = null,
} = {}) {
  if (urlOverrides?.hasExternalOverrides && urlOverrides.config) {
    const visualBase = draft?.config || defaultPreset?.config || {};
    const mergedConfig = {
      ...urlOverrides.config,
      dual: typeof visualBase.dual === 'boolean' ? visualBase.dual : urlOverrides.config.dual,
      lock_lower: typeof visualBase.lock_lower === 'boolean' ? visualBase.lock_lower : urlOverrides.config.lock_lower,
      lower_symbol: visualBase.lower_symbol || urlOverrides.config.lower_symbol,
      scale_mode: visualBase.scale_mode || urlOverrides.config.scale_mode,
      show_volume: typeof visualBase.show_volume === 'boolean' ? visualBase.show_volume : urlOverrides.config.show_volume,
      bars: Number.isInteger(visualBase.bars) ? visualBase.bars : urlOverrides.config.bars,
      sub_mode: visualBase.sub_mode || urlOverrides.config.sub_mode,
    };
    return {
      source: 'url_overrides',
      presetId: '',
      config: mergedConfig,
      applySector: true,
      applyFilters: true,
      runRemote: true,
      statusText: urlOverrides.label
        ? `已套用外部連結篩選「${urlOverrides.label}」（單次檢視，不覆蓋原草稿）。`
        : '已套用外部連結篩選條件（單次檢視，不覆蓋原草稿）。',
    };
  }
  const hasExplicitSector = Boolean(explicitSector);
  if (draft?.config) {
    return {
      source: 'draft',
      presetId: draft.presetId || '',
      config: draft.config,
      applySector: !hasExplicitSector,
      applyFilters: !hasExplicitSector,
      runRemote: !hasExplicitSector,
      statusText: hasExplicitSector ? '已切換至指定族群（保留圖表偏好設定）。' : '已自動套用台美共用草稿。',
    };
  }
  if (defaultPreset?.config) {
    return {
      source: 'default_preset',
      presetId: defaultPreset.id || '',
      config: defaultPreset.config,
      applySector: !hasExplicitSector,
      applyFilters: !hasExplicitSector,
      runRemote: !hasExplicitSector,
      statusText: hasExplicitSector
        ? '已切換至指定族群（保留預設圖表偏好）。'
        : `已套用預設條件「${defaultPreset.name}」`,
    };
  }
  return {
    source: 'none',
    presetId: '',
    config: null,
    applySector: false,
    applyFilters: false,
    runRemote: false,
    statusText: '',
  };
}

export async function hydrateInitialScreenerView({
  explicitSector = '',
  draft = null,
  defaultPreset = null,
  urlOverrides = null,
  setActivePresetId,
  renderPresetSelect,
  setPresetStatus,
  applyConfig,
  renderFallback,
}) {
  const plan = resolveScreenerHydrationPlan({ explicitSector, draft, defaultPreset, urlOverrides });
  let outcome = { applied: false, listUpdated: false };
  if (plan.config) {
    setActivePresetId(plan.presetId);
    renderPresetSelect();
    outcome = (await applyConfig(plan.config, {
      applySector: plan.applySector,
      applyFilters: plan.applyFilters,
      runRemote: plan.runRemote,
      fromUrl: plan.source === 'url_overrides',
    })) || { applied: false, listUpdated: false };
    if (outcome.applied && plan.statusText) {
      setPresetStatus(plan.statusText);
    }
  }
  if (!outcome.listUpdated) {
    renderFallback();
  }
  return outcome;
}

export function presetButtonDisabledState(hasSelected, busy = false) {
  const locked = Boolean(busy);
  const noTarget = locked || !hasSelected;
  return {
    saveNew: locked,
    update: noTarget,
    setDefault: noTarget,
    remove: noTarget,
  };
}

export function resolveAppliedSectorId(currentSectorId, nextSectorId, availableSectorIds, { applySector = true } = {}) {
  if (!applySector) return currentSectorId || '';
  if (!nextSectorId) return '';
  return availableSectorIds.includes(nextSectorId) ? nextSectorId : '';
}

export function shouldReloadOverviewForVersion(currentSourceId, versionPayload) {
  return Boolean(
    versionPayload
    && typeof versionPayload.source_id === 'string'
    && versionPayload.source_id
    && versionPayload.source_id !== currentSourceId,
  );
}

export function createDebounced(fn, waitMs = 150) {
  let timerId = null;
  let lastArgs = null;
  return {
    call(...args) {
      lastArgs = args;
      if (timerId !== null) clearTimeout(timerId);
      timerId = setTimeout(() => {
        timerId = null;
        const callArgs = lastArgs;
        lastArgs = null;
        fn(...callArgs);
      }, waitMs);
    },
    cancel() {
      if (timerId !== null) {
        clearTimeout(timerId);
        timerId = null;
      }
      lastArgs = null;
    },
    flush() {
      if (timerId !== null) {
        clearTimeout(timerId);
        timerId = null;
        const callArgs = lastArgs;
        lastArgs = null;
        fn(...callArgs);
      }
    },
  };
}

const numericFields = [
  ['eff_pr', 'PR 強度（全納排混排）', 1, 99],
  ['equity_eff_pr', '純個股 PR（對照）', 1, 99],
  ['close', '收盤價', 0, null],
  ['pct_above_52w_low', '距 52 週低點漲幅 (%)', null, null],
  ['pct_below_52w_high', '距 52 週高點回落 (%)', null, null],
  ['sma200_change_1m', 'SMA200 近 1 個月變化 (%)', null, null],
  ['distance_sma50', '距 SMA50 (%)', null, null],
  ['distance_sma150', '距 SMA150 (%)', null, null],
  ['distance_sma200', '距 SMA200 (%)', null, null],
  ['return_1', '今日漲跌幅 (%)', null, null],
  ['return_5', '近 5 日漲幅 (%)', null, null],
  ['return_20', '近 20 日漲幅 (%)', null, null],
  ['return_60', '近 60 日漲幅 (%)', null, null],
  ['volume_ratio20', '成交量 / 前 20 日均量', 0, null],
  ['avg_turnover20', '近 20 日估計平均成交金額', 0, null],
  ['turnover126', '近 126 日估計成交金額合計', 0, null],
  ['market_cap', '市值（市場原幣）', 0, null],
  ['rsi14', 'RSI 14', 0, 100],
  ['macd', 'MACD (12,26)', null, null],
  ['macd_signal', 'MACD 訊號 (9)', null, null],
  ['macd_histogram', 'MACD 柱狀值', null, null],
  ['atr14', 'ATR 14', 0, null],
  ['atr14_pct', 'ATR14 波動率 (% 股價)', 0, null],
  ['sma50_slope', 'SMA50 單日變化 (%)', null, null],
  ['sma150_slope', 'SMA150 單日變化 (%)', null, null],
  ['sma200_slope', 'SMA200 單日變化 (%)', null, null],
];

const booleanFields = [
  ['sma200_rising_1m', 'SMA200 連續上升 1 個月（21 日）'],
  ['above_52w_low_25pct', '收盤較 52 週低點高至少 25%'],
  ['within_52w_high_25pct', '收盤距 52 週高點 25% 以內'],
  ['close_above_sma50', '收盤價 > SMA50'],
  ['close_above_sma150', '收盤價 > SMA150'],
  ['close_above_sma200', '收盤價 > SMA200'],
  ['sma50_above_sma150', 'SMA50 > SMA150'],
  ['sma50_above_sma200', 'SMA50 > SMA200'],
  ['sma150_above_sma200', 'SMA150 > SMA200'],
  ['aligned', '完整多頭排列'],
  ['rs_new_high', '近 63 日曾創 252 日 RS 新高'],
  ['rs_today_at_high', '今日 RS 觸及年高'],
  ['rs_today_breakout', '今日 RS 嚴格突破年高'],
  ['breakout_20', '收盤創 20 日新高'],
  ['breakout_60', '收盤創 60 日新高'],
  ['breakout_252', '收盤創 252 日新高'],
  ['sma50_cross_sma150', 'SMA50 今日向上穿越 SMA150'],
  ['sma50_cross_sma200', 'SMA50 今日向上穿越 SMA200'],
  ['sma150_cross_sma200', 'SMA150 今日向上穿越 SMA200'],
];

const FILTER_GROUPS = [
  {
    id: 'trend',
    title: '趨勢與均線（Trend Template）',
    open: true,
    keys: [
      'sma200_rising_1m', 'above_52w_low_25pct', 'within_52w_high_25pct', 'aligned',
      'close_above_sma50', 'close_above_sma150', 'close_above_sma200',
      'sma50_above_sma150', 'sma50_above_sma200', 'sma150_above_sma200',
      'sma50_cross_sma150', 'sma50_cross_sma200', 'sma150_cross_sma200',
      'pct_above_52w_low', 'pct_below_52w_high', 'sma200_change_1m',
      'distance_sma50', 'distance_sma150', 'distance_sma200',
      'sma50_slope', 'sma150_slope', 'sma200_slope',
    ],
  },
  {
    id: 'rs',
    title: '相對強弱 RS / PR',
    open: true,
    keys: ['pr_scope', 'eff_pr', 'equity_eff_pr', 'rs_new_high', 'rs_today_at_high', 'rs_today_breakout'],
  },
  {
    id: 'momentum',
    title: '漲跌幅與突破',
    open: false,
    keys: ['return_1', 'return_5', 'return_20', 'return_60', 'breakout_20', 'breakout_60', 'breakout_252'],
  },
  {
    id: 'liquidity',
    title: '價量、流動性與市值',
    open: false,
    keys: ['exchange', 'close', 'volume_ratio20', 'avg_turnover20', 'turnover126', 'market_cap', 'atr14', 'atr14_pct'],
  },
  {
    id: 'oscillators',
    title: '技術擺盪指標 RSI / MACD',
    open: false,
    keys: ['rsi14', 'macd', 'macd_signal', 'macd_histogram'],
  },
];

const UNIT_CHIPS_BY_MARKET = {
  TW: {
    market_cap: [['≥50億', 5e9], ['≥100億', 1e10], ['≥500億', 5e10]],
    avg_turnover20: [['≥1千萬', 1e7], ['≥5千萬', 5e7], ['≥1億', 1e8]],
  },
  US: {
    market_cap: [['≥3億$', 3e8], ['≥10億$', 1e9], ['≥100億$', 1e10]],
    avg_turnover20: [['≥500萬$', 5e6], ['≥2千萬$', 2e7], ['≥1億$', 1e8]],
  },
};

const KIND_BADGES = { etf: 'ETF', etv: 'ETV', ets: 'ETS', etn: 'ETN', fund: '基金', pfd: '特別股', sp: '結構債', emerging: '興櫃' };
const DENSITY_KEY = 'daily_stock_report_detail_density_v1';

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = String(text);
  return node;
}

function num(value, digits = 2) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return '—';
  const number = Number(value);
  if (number !== 0 && Math.abs(number) < 10 ** (-digits)) return formatPrice(number);
  return number.toLocaleString('zh-TW', { maximumFractionDigits: digits });
}

function option(value, text) {
  const node = el('option', null, text);
  node.value = value;
  return node;
}

function formatPrText(row) {
  if (!row) return '—';
  const prefix = row.pr === null && row.sample_pr !== null ? '樣本 ' : '';
  return row.eff_pr !== null && row.eff_pr !== undefined ? `${prefix}PR ${row.eff_pr}` : 'PR —';
}

function csrfToken() {
  return document.querySelector('input[name="csrfmiddlewaretoken"]')?.value || '';
}

class ScreenerError extends Error {}

async function fetchJson(url, options = {}) {
  const parsed = new URL(url, location.origin);
  if (parsed.origin !== location.origin) throw new ScreenerError('資料來源不合法。');
  const headers = { Accept: 'application/json', ...(options.headers || {}) };
  const method = (options.method || 'GET').toUpperCase();
  if (method !== 'GET' && method !== 'HEAD') {
    const token = csrfToken();
    if (token) headers['X-CSRFToken'] = token;
  }
  const resp = await fetch(parsed, {
    credentials: 'same-origin',
    cache: 'no-store',
    ...options,
    method,
    headers,
  });
  if (resp.status === 409) throw new ScreenerError('結果版本已更新，請按「重新整理資料」。');
  if (resp.redirected || !resp.headers.get('content-type')?.includes('application/json')) {
    throw new ScreenerError('登入狀態已失效，請重新登入。');
  }
  if (!resp.ok) {
    let body;
    try { body = await resp.json(); } catch {}
    const msg = (body?.error && typeof body.error === 'object' ? body.error.message : null) || body?.message;
    throw new ScreenerError(msg || '目前無法讀取資料，請稍後重試。');
  }
  return resp.json();
}

export function createContractionRequest(fetcher) {
  let active = null;
  function cancel() {
    active?.abort();
    active = null;
  }
  return {
    cancel,
    async run(url, market, sourceId) {
      cancel();
      const controller = new AbortController();
      active = controller;
      try {
        const result = await fetcher(url, {signal: controller.signal});
        if (controller.signal.aborted) return null;
        if (result?.source_id !== sourceId || result.market !== market || !result.matches ||
            typeof result.matches !== 'object' || Array.isArray(result.matches) || !Number.isInteger(result.known_count)) {
          throw new ScreenerError('波動資料與目前快照不符，請重新整理。');
        }
        return result;
      } catch (error) {
        if (controller.signal.aborted) return null;
        throw error;
      }
    },
  };
}

async function initialize() {
  const market = app.dataset.market;
  const draftKey = `daily_stock_report_screener_draft_v2:${app.dataset.draftScope}`;
  let overview = await fetchJson(app.dataset.overviewUrl);
  let stocks = overview.stocks || [];
  let sectors = overview.sectors || [];
  let sourceId = overview.source_id;
  let bars = 126;
  let currentChart = null;
  let activeAbort = null;
  let prefetchTimer = null;
  let refreshing = false;
  let hydrated = false;
  let presets = [];
  let watchlists = [];

  let savedDensity = 'compact';
  try {
    const rawDensity = localStorage.getItem(DENSITY_KEY);
    if (rawDensity === 'summary' || rawDensity === 'compact' || rawDensity === 'full') savedDensity = rawDensity;
  } catch {}

  const chartCache = new Map();
  const sectorPositions = new Map();
  const state = {
    kind: '',
    mode: 'all',
    sectorId: app.dataset.initialSector || '',
    sectorQuery: '',
    query: '',
    sortBy: 'strong_pr',
    filters: [],
    extraFilters: [],
    highDays: null,
    contraction: null,
    contractionResult: null,
    rangeLimit: null,
    widthResult: null,
    widthMessage: '',
    momentumInvalid: false,
    momentumMessage: '',
    limit: 150,
    filtered: [],
    upper: app.dataset.initialSymbol || stocks[0]?.symbol || '',
    lower: overview.benchmark || stocks[1]?.symbol || '',
    active: 'upper',
    lockLower: true,
    dual: true,
    scaleMode: 'linear',
    showVolume: true,
    touchPanLock: false,
    detailDensity: savedDensity,
    activePresetId: '',
    watchlistId: '',
    watchlistOnly: false,
    externalUrlActive: false,
    externalSymbols: null,
    externalExcludeSymbols: null,
    externalLabel: '',
    swing: null,
    swingMessage: '',
    rsCompare: null,
    rsCompareDraft: null,
    rsMessage: '',
    stockVisible: false,
  };

  const controller = createSyncChartController({
    stockCanvas: $('screener-stock-canvas'),
    subCanvas: $('screener-sub-canvas'),
    defaultBars: bars,
    onError: () => { $('screener-chart-status').textContent = '圖表繪製失敗，請重新整理資料。'; },
    onDrawFrame: ({ frame, view, activeDate, stockBar, benchmarkBar, rsValue, volumeSmaValue, benchVolumeSmaValue, overlays: frameOverlays, hasGaps }) => {
      const sVol = stockBar?.volume !== null && stockBar?.volume !== undefined
        ? `  量 ${formatVolume(stockBar.volume)}${volumeSmaValue !== null ? ` (均量20 ${formatVolume(volumeSmaValue)})` : ''}`
        : '';
      const bVol = benchmarkBar?.volume !== null && benchmarkBar?.volume !== undefined
        ? `  量 ${formatVolume(benchmarkBar.volume)}${benchVolumeSmaValue !== null ? ` (均量20 ${formatVolume(benchVolumeSmaValue)})` : ''}`
        : '';
      $('screener-stock-quote').textContent = stockBar
        ? `${activeDate}  ${stockBar.open === null ? '僅有收盤資料  ' : `開 ${formatPrice(stockBar.open)}  高 ${formatPrice(stockBar.high)}  低 ${formatPrice(stockBar.low)}  `}收 ${formatPrice(stockBar.close)}${sVol}  ${frameOverlays.filter(o => o.value !== null).map(o => `${o.label} ${formatPrice(o.value)}`).join(' · ')}`
        : `${activeDate}  當日無可用行情`;
      $('screener-sub-quote').textContent = $('subpane-mode').value === 'volume'
        ? (stockBar ? `${activeDate} 量 ${formatVolume(stockBar.volume)} · 均20 ${formatVolume(volumeSmaValue)}` : `${activeDate} 無成交量`)
        : (benchmarkBar ? `${state.lower} ${activeDate} 收 ${formatPrice(benchmarkBar.close)}${bVol}${rsValue !== null ? ` · RS ${num(rsValue, 4)}` : ''}` : `${state.lower} ${activeDate} 無行情`);
      $('screener-chart-status').textContent = `${frame[0].date} – ${frame.at(-1).date} · ${view.count} 個交易日 · ${state.scaleMode === 'log' ? '對數刻度' : '常態刻度'}${hasGaps ? ' · 缺日留空' : ''}`;
    },
  });

  function updateSourceSummary() {
    $('market-as-of').textContent = overview.as_of;
    $('market-stock-count').textContent = overview.stock_count;
    $('market-aligned-count').textContent = overview.aligned_count;
    $('market-rs-count').textContent = overview.rs_high_count;
    $('daily-update-state').textContent = overview.is_full_market_complete ? '完整結果' : '部分資料・樣本排名';
    $('source-note-text').textContent = `${overview.is_full_market_complete ? '完整結果。' : '部分行情或 PR 尚未齊備；樣本排名分開標示。'} 收盤資料，非盤中報價。 ${(overview.coverage_notes || []).join(' ')}`;
  }

  function bySymbol(symbol) {
    return stocks.find(s => s.symbol === symbol);
  }

  function rowName(symbol) {
    const row = bySymbol(symbol) || (overview.instruments || []).find(r => r.symbol === symbol);
    return row?.name || symbol;
  }

  function isValidInstrument(symbol) {
    return Boolean(symbol) && ((overview.instruments || stocks).some(s => s.symbol === symbol) || symbol === overview.benchmark);
  }

  function targetPane() {
    return state.lockLower ? 'upper' : state.active;
  }

  function captureConfig() {
    const rsSrc = state.rsCompare?.params || state.rsCompareDraft || null;
    return sanitizeScreenerDraft({
      kind: state.kind,
      mode: state.mode,
      sector_id: state.sectorId,
      sort_by: state.sortBy,
      pr_scope: $('filter-pr-scope')?.value || '',
      exchange: $('filter-exchange')?.value || '',
      pr_min_operator: $('pr-min-operator')?.value || 'gte',
      dual: state.dual,
      lock_lower: state.lockLower,
      lower_symbol: state.lower,
      scale_mode: state.scaleMode,
      show_volume: state.showVolume,
      bars,
      sub_mode: $('subpane-mode').value,
      filters: state.filters,
      high_days: state.highDays,
      contraction: state.contraction,
      range_limit: state.rangeLimit,
      rs_compare: rsSrc,
    });
  }

  function marketContextOptions() {
    return {
      defaultBenchmark: overview.benchmark || '',
      validSectorIds: new Set(sectors.map(s => s.sector_id)),
      validExchanges: new Set(stocks.map(s => s.exchange).filter(Boolean)),
      validSymbols: new Set([...(overview.instruments || stocks).map(s => s.symbol), overview.benchmark].filter(Boolean)),
    };
  }

  function saveLocalDraft() {
    if (!app.dataset.draftScope || !hydrated || state.externalUrlActive || state.momentumInvalid) return;
    try {
      let prevOverrides = {};
      try {
        const existing = JSON.parse(localStorage.getItem(draftKey) || '{}');
        if (existing?.marketOverrides && typeof existing.marketOverrides === 'object') {
          prevOverrides = existing.marketOverrides;
        }
      } catch {}
      const cfg = captureConfig();
      const marketOverrides = {
        ...prevOverrides,
        [market]: {
          sector_id: cfg.sector_id,
          exchange: cfg.exchange,
          lower_symbol: cfg.lower_symbol,
        },
      };
      localStorage.setItem(draftKey, JSON.stringify({
        savedAt: Date.now(),
        presetId: state.activePresetId || '',
        config: cfg,
        marketOverrides,
      }));
    } catch {
      // Ignore Safari private browsing / quota failures cleanly.
    }
  }

  function loadLocalDraft() {
    if (!app.dataset.draftScope) return null;
    try {
      const rawShared = localStorage.getItem(draftKey);
      if (rawShared) {
        const parsed = JSON.parse(rawShared);
        const baseConfig = sanitizeScreenerDraft(parsed?.config);
        if (baseConfig) {
          const override = parsed?.marketOverrides?.[market];
          const merged = override && typeof override === 'object'
            ? {
                ...baseConfig,
                sector_id: typeof override.sector_id === 'string' ? override.sector_id : '',
                exchange: typeof override.exchange === 'string' ? override.exchange : '',
                lower_symbol: typeof override.lower_symbol === 'string' ? override.lower_symbol : baseConfig.lower_symbol,
              }
            : { ...baseConfig, sector_id: '', exchange: '' };
          return {
            presetId: typeof parsed?.presetId === 'string' ? parsed.presetId : '',
            config: adaptConfigForMarket(merged, marketContextOptions()),
          };
        }
      }
      return null;
    } catch {
      return null;
    }
  }

  function mobileChart() {
    app.classList.remove('mobile-list');
    $('mobile-show-chart').classList.add('active');
    $('mobile-show-list').classList.remove('active');
    $('mobile-show-chart').setAttribute('aria-pressed', 'true');
    $('mobile-show-list').setAttribute('aria-pressed', 'false');
    if ($('dock-toggle-list')) $('dock-toggle-list').setAttribute('aria-pressed', 'false');
    requestAnimationFrame(() => controller.updateOptions({}));
  }

  function mobileList() {
    app.classList.add('mobile-list');
    $('mobile-show-chart').classList.remove('active');
    $('mobile-show-list').classList.add('active');
    $('mobile-show-chart').setAttribute('aria-pressed', 'false');
    $('mobile-show-list').setAttribute('aria-pressed', 'true');
    if ($('dock-toggle-list')) $('dock-toggle-list').setAttribute('aria-pressed', 'true');
  }

  function updatePaneHint() {
    $('active-pane-hint').textContent = state.lockLower
      ? '下方基準鎖定・清單切換上方標的'
      : `清單切換${state.active === 'upper' ? '上方' : '下方'}標的`;
  }

  function activate(pane, { skipSave = false } = {}) {
    state.active = pane;
    if (pane === 'lower' && state.lockLower) {
      state.lockLower = false;
      if ($('lock-lower-pane')) $('lock-lower-pane').checked = false;
    }
    for (const p of ['upper', 'lower']) {
      $(`${p}-pane`).classList.toggle('active-pane', p === pane);
      $(`activate-${p}`).classList.toggle('active', p === pane);
      $(`activate-${p}`).setAttribute('aria-pressed', String(p === pane));
    }
    updatePaneHint();
    syncActiveListItem();
    if (!skipSave) saveLocalDraft();
  }

  function setLockLower(locked, { skipSave = false } = {}) {
    state.lockLower = Boolean(locked);
    if ($('lock-lower-pane')) $('lock-lower-pane').checked = state.lockLower;
    if (state.lockLower && state.active === 'lower') {
      state.active = 'upper';
      for (const p of ['upper', 'lower']) {
        $(`${p}-pane`).classList.toggle('active-pane', p === 'upper');
        $(`activate-${p}`).classList.toggle('active', p === 'upper');
        $(`activate-${p}`).setAttribute('aria-pressed', String(p === 'upper'));
      }
    }
    updatePaneHint();
    if (!skipSave) saveLocalDraft();
  }

  function setDual(dual, { skipSave = false } = {}) {
    state.dual = dual;
    app.classList.toggle('single-pane', !dual);
    $('lower-pane').hidden = !dual;
    $('mode-single').classList.toggle('active', !dual);
    $('mode-dual').classList.toggle('active', dual);
    $('mode-single').setAttribute('aria-pressed', String(!dual));
    $('mode-dual').setAttribute('aria-pressed', String(dual));
    if (!dual) activate('upper', { skipSave: true });
    controller.updateOptions({ showSubPane: dual });
    if (!skipSave) saveLocalDraft();
  }

  function setScale(mode, { skipSave = false } = {}) {
    state.scaleMode = mode;
    $('scale-linear').classList.toggle('active', mode === 'linear');
    $('scale-log').classList.toggle('active', mode === 'log');
    $('scale-linear').setAttribute('aria-pressed', String(mode === 'linear'));
    $('scale-log').setAttribute('aria-pressed', String(mode === 'log'));
    controller.updateOptions({ scaleMode: mode });
    if (!skipSave) saveLocalDraft();
  }

  function setBarsRange(nextBars, { skipSave = false } = {}) {
    bars = nextBars;
    controller.setBars(bars);
    for (const b of document.querySelectorAll('#range-buttons [data-bars]')) {
      b.classList.toggle('active', Number(b.dataset.bars) === bars);
    }
    if (!skipSave) saveLocalDraft();
  }

  function overlays() {
    if (!currentChart) return [];
    return [[50, '#efb46c'], [150, '#85acf1'], [200, '#c19bea']]
      .filter(([n]) => $(`toggle-sma${n}`).checked)
      .map(([n, color]) => ({ label: `SMA${n}`, color, values: currentChart.smas[n], width: 1.4 }));
  }

  const widthRequest = createContractionRequest(fetchJson);
  const scheduleWidth = createDebounced(loadWidth, 220);
  const widthDefaults = {days: 5, max_pct: 5, offset: 1};
  const contractionRequest = createContractionRequest(fetchJson);
  const scheduleContraction = createDebounced(loadContraction, 220);
  const defaults = {metric: 'range', recent: 5, prior: 20, gap: 0, offset: 1, min_pct: 30};
  const highHelp = $('high-status').textContent;

  function restoreMomentum(cfg = {}) {
    $('high-days').value = cfg.high_days ?? '';
    $('contraction-on').checked = Boolean(cfg.contraction);
    for (const [key, value] of Object.entries(cfg.contraction || defaults)) {
      $(`contraction-${key}`).value = value;
    }
    $('width-on').checked = Boolean(cfg.range_limit);
    for (const [key, value] of Object.entries(cfg.range_limit || widthDefaults)) {
      $(`width-${key}`).value = value;
    }
    if (cfg.high_days || cfg.contraction || cfg.range_limit) $('momentum-panel').open = true;
    readMomentum(true);
  }

  function readWidth(force) {
    const enabled = $('width-on').checked;
    $('width-settings').hidden = !enabled;
    const rule = Object.fromEntries(Object.keys(widthDefaults).map(key => [key, $(`width-${key}`).valueAsNumber]));
    const invalid = enabled && !validRangeLimit(rule);
    const next = enabled && !invalid ? rule : null;
    const status = $('width-status');
    if (!force && !invalid && JSON.stringify(next) === JSON.stringify(state.rangeLimit)
        && !status.classList.contains('invalid')) return false;
    scheduleWidth.cancel();
    widthRequest.cancel();
    state.rangeLimit = next;
    state.widthResult = null;
    $('retry-width').hidden = true;
    status.classList.toggle('invalid', invalid);
    state.widthMessage = invalid
      ? '請填整數。區間至少 2 日，略過天數不可為負，合計最多 252 日。最大振幅為 1–100%。'
      : next ? '正在計算近期區間振幅…' : '';
    status.textContent = state.widthMessage;
    if (next) scheduleWidth.call();
    return invalid;
  }

  async function loadWidth() {
    const url = new URL(app.dataset.contractionUrl, location.origin);
    url.search = new URLSearchParams({market, source_id: sourceId, metric: 'width', ...state.rangeLimit});
    const status = $('width-status');
    try {
      const result = await widthRequest.run(url, market, sourceId);
      if (!result) return;
      const dates = result.recent_dates.length ? result.recent_dates.join(' 至 ') : '歷史不足';
      status.textContent = `區間 ${dates}。本次可判斷 ${result.known_count.toLocaleString()} / ${stocks.length.toLocaleString()} 檔。`;
      state.widthResult = result;
      state.widthMessage = '';
    } catch (error) {
      state.widthMessage = error instanceof ScreenerError ? error.message : '區間振幅讀取失敗，請重試。';
      status.textContent = state.widthMessage;
      status.classList.add('invalid');
      $('retry-width').hidden = false;
    }
    updateList({skipDraftSave: true});
  }

  function readMomentum(force = false) {
    const input = $('high-days');
    const days = input.value === '' ? null : input.valueAsNumber;
    const highError = !input.validity.valid;
    state.highDays = highError ? null : days;
    let highStatus = highHelp;
    if (highError) highStatus = '請輸入 2–1000 的整數，或清空取消。';
    else if (days !== null) {
      const known = stocks.filter(row => closeHigh(row, days) !== null).length;
      highStatus = `含今天，平高不算。本次可判斷 ${known.toLocaleString()} / ${stocks.length.toLocaleString()} 檔。`;
      if (!known) {
        const available = stocks.reduce((n, row) => Math.max(n, row.indicators?.close_valid_span ?? 0), 0);
        highStatus = `沒有標的具備完整 ${days} 日資料，本次最長連續有效收盤為 ${available} 日。`;
      }
      if (stocks.length && !stocks.some(row => Number.isInteger(row.indicators?.close_valid_span))) {
        highStatus = '此快照缺少自訂新高資料，請更新每日快照。';
      }
    }
    $('high-status').textContent = highStatus;
    $('high-status').classList.toggle('invalid', highError);
    for (const chip of $('momentum-panel').querySelectorAll('[data-high]')) {
      const selected = !highError && chip.dataset.high === input.value;
      chip.classList.toggle('active', selected);
      chip.setAttribute('aria-pressed', String(selected));
    }
    const enabled = $('contraction-on').checked;
    $('contraction-settings').hidden = !enabled;
    const rule = {};
    for (const key of Object.keys(defaults)) {
      const field = $(`contraction-${key}`);
      rule[key] = key === 'metric' ? field.value : field.valueAsNumber;
    }
    const invalid = enabled && !validContraction(rule);
    const widthInvalid = readWidth(force);
    state.momentumInvalid = invalid || highError || widthInvalid;
    const next = enabled && !invalid ? rule : null;
    const count = Number(days !== null || highError) + Number(enabled) + Number($('width-on').checked);
    $('momentum-badge').hidden = !count;
    $('momentum-badge').textContent = `${count} 項啟用`;
    $('contraction-help').textContent = rule.metric === 'range'
      ? '各日（最高 − 最低）÷ 收盤，取區間平均。缺少實際高低價的交易日不補值。'
      : rule.metric === 'true_range'
        ? '每天從昨收、最高價和最低價取最大值與最小值，兩者之差除以當日收盤，再分段平均。使用還原價，含跳空，未套用 ATR14 平滑。'
        : '計算每日還原收盤對數報酬的樣本標準差，未年化。每段需多一個前日收盤。';
    if (!force && !invalid && JSON.stringify(next) === JSON.stringify(state.contraction)
        && !$('contraction-status').classList.contains('invalid')) return;
    scheduleContraction.cancel();
    contractionRequest.cancel();
    state.contraction = next;
    state.contractionResult = null;
    $('retry-contraction').hidden = true;
    $('contraction-status').classList.toggle('invalid', invalid);
    state.momentumMessage = invalid
      ? '請填整數。兩段各至少 2 日，間隔及略過天數不可為負，合計最多 252 日。收縮幅度為 1–100%。'
      : next ? '正在計算波動收縮…' : '';
    $('contraction-status').textContent = state.momentumMessage;
    if (next) scheduleContraction.call();
  }

  async function loadContraction() {
    const url = new URL(app.dataset.contractionUrl, location.origin);
    url.search = new URLSearchParams({market, source_id: sourceId, ...state.contraction});
    try {
      const result = await contractionRequest.run(url, market, sourceId);
      if (!result) return;
      const dates = pair => pair.length ? pair.join(' 至 ') : '歷史不足';
      const windows = `前期 ${dates(result.prior_dates)}，近期 ${dates(result.recent_dates)}`;
      $('contraction-status').textContent = `${windows}。本次可判斷 ${result.known_count.toLocaleString()} / ${stocks.length.toLocaleString()} 檔。`;
      state.contractionResult = result;
      state.momentumMessage = '';
    } catch (error) {
      state.momentumMessage = error instanceof ScreenerError ? error.message : '波動資料讀取失敗，請重試。';
      $('contraction-status').textContent = state.momentumMessage;
      $('contraction-status').classList.add('invalid');
      $('retry-contraction').hidden = false;
    }
    updateList({skipDraftSave: true});
  }

  function buildControls() {
    const container = $('filter-fields');
    container.replaceChildren();
    const boolByKey = new Map(booleanFields);
    const numByKey = new Map(numericFields.map(item => [item[0], item]));
    const unitChips = UNIT_CHIPS_BY_MARKET[market] || UNIT_CHIPS_BY_MARKET.US;

    function createPrScopeField() {
      const rank = el('div', 'filter-field');
      const rl = el('label', null, 'PR 資料範圍');
      rl.htmlFor = 'filter-pr-scope';
      const rs = el('select');
      rs.id = 'filter-pr-scope';
      rs.append(option('', '不限'), option('formal', '正式市場 PR'), option('sample', '僅樣本 PR'), option('unknown', '缺少 PR'));
      rs.addEventListener('change', () => readFilters());
      rank.append(rl, rs);
      return rank;
    }

    function createExchangeField() {
      const exchange = el('div', 'filter-field');
      const xl = el('label', null, '交易所 / 板別');
      xl.htmlFor = 'filter-exchange';
      const xs = el('select');
      xs.id = 'filter-exchange';
      xs.append(option('', '不限'));
      for (const v of [...new Set(stocks.map(s => s.exchange).filter(Boolean))].sort()) xs.append(option(v, v));
      xs.addEventListener('change', () => readFilters());
      exchange.append(xl, xs);
      return exchange;
    }

    function createBooleanField(key, label) {
      const wrap = el('div', 'filter-field');
      const lab = el('label', null, label);
      lab.htmlFor = `condition-${key}`;
      const sel = el('select');
      sel.id = `condition-${key}`;
      sel.dataset.key = key;
      sel.dataset.kind = 'boolean';
      const yes = option('true', key.startsWith('breakout_') ? '符合（舊組合）' : '是 / 超過');
      if (key.startsWith('breakout_')) yes.hidden = true;
      sel.append(option('', '不限'), yes, option('false', '否 / 未超過'), option('unknown', '資料不足'));
      sel.addEventListener('change', () => readFilters());
      const known = stocks.filter(r => typeof screenerValue(r, key) === 'boolean').length;
      wrap.append(lab, sel, el('p', 'field-help', `可判斷 ${known.toLocaleString()} / ${stocks.length.toLocaleString()} 檔`));
      return wrap;
    }

    function createNumericField([key, label, min, max]) {
      const wrap = el('div', 'filter-field');
      const currency = ['close', 'avg_turnover20', 'turnover126', 'market_cap'].includes(key)
        ? (market === 'TW' ? '（TWD）' : '（USD）') : '';
      const lab = el('label', null, label + currency);
      lab.id = `label-${key}`;
      const range = el('div', 'filter-range');
      if (key === 'eff_pr') {
        const comparison = el('select');
        comparison.id = 'pr-min-operator';
        comparison.setAttribute('aria-label', 'PR 最低門檻比較方式');
        comparison.append(option('gte', '最低 PR ≥'), option('gt', '最低 PR >'));
        comparison.addEventListener('change', () => readFilters());
        wrap.append(comparison);
      }
      let gteInput = null;
      for (const [op, text] of [['gte', '最低'], ['lte', '最高']]) {
        const input = el('input');
        input.type = 'number';
        input.step = 'any';
        if (min !== null) input.min = min;
        if (max !== null) input.max = max;
        input.placeholder = text;
        input.setAttribute('aria-label', `${label} ${text}`);
        input.dataset.key = key;
        input.dataset.op = op;
        input.addEventListener('input', () => debouncedReadFilters.call());
        if (op === 'gte') gteInput = input;
        range.append(input);
      }
      const known = stocks.filter(r => typeof screenerValue(r, key) === 'number').length;
      wrap.append(lab, range);
      if (unitChips[key] && gteInput) {
        const chipRow = el('div', 'unit-chips');
        for (const [chipLabel, val] of unitChips[key]) {
          const btn = el('button', 'unit-chip-btn', chipLabel);
          btn.type = 'button';
          btn.addEventListener('click', () => {
            gteInput.value = String(val);
            readFilters();
          });
          chipRow.append(btn);
        }
        wrap.append(chipRow);
      }
      wrap.append(el('p', 'field-help', `可計算 ${known.toLocaleString()} / ${stocks.length.toLocaleString()} 檔${key.includes('turnover') ? ' · 收盤×量估算，非官方成交金額' : ''}`));
      if (key === 'eff_pr') wrap.prepend(lab);
      return wrap;
    }

    for (const group of FILTER_GROUPS) {
      const details = el('details', 'filter-group');
      details.dataset.group = group.id;
      if (group.open) details.open = true;
      const summary = el('summary');
      const badge = el('span', 'group-active-count', '');
      badge.hidden = true;
      summary.append(document.createTextNode(group.title), badge);
      const grid = el('div', 'advanced-filter-grid');
      for (const key of group.keys) {
        if (key === 'pr_scope') grid.append(createPrScopeField());
        else if (key === 'exchange') grid.append(createExchangeField());
        else if (boolByKey.has(key)) grid.append(createBooleanField(key, boolByKey.get(key)));
        else if (numByKey.has(key)) grid.append(createNumericField(numByKey.get(key)));
      }
      details.append(summary, grid);
      container.append(details);
    }
    syncFilterGroupBadges();
  }

  function syncFilterGroupBadges({ openActive = false } = {}) {
    const container = $('filter-fields');
    if (!container) return;
    for (const details of container.querySelectorAll('details.filter-group')) {
      let count = 0;
      for (const control of details.querySelectorAll('input,select')) {
        if (control.id === 'pr-min-operator') continue;
        if (control.value !== '') count++;
      }
      const badge = details.querySelector('.group-active-count');
      if (badge) {
        badge.textContent = count ? `${count} 項啟用` : '';
        badge.hidden = count === 0;
      }
      if (openActive && count > 0) details.open = true;
    }
  }

  function resetFilterControlsDom() {
    state.extraFilters = [];
    for (const control of $('filter-fields').querySelectorAll('input,select')) {
      control.value = control.id === 'pr-min-operator' ? 'gte' : '';
      if (control.dataset.key?.startsWith('breakout_')) control.querySelector('[value="true"]').hidden = true;
    }
    syncFilterGroupBadges();
  }

  function populateFilterControlsFromConfig(cfg) {
    resetFilterControlsDom();
    const partitioned = partitionConfigFiltersForDom(cfg, {
      booleanKeys: new Set(booleanFields.map(([k]) => k)),
      numericKeys: new Set(numericFields.map(([k]) => k)),
      validExchanges: new Set(stocks.map(s => s.exchange).filter(Boolean)),
    });
    state.extraFilters = partitioned.extraFilters;
    if (partitioned.prScope) $('filter-pr-scope').value = partitioned.prScope;
    if (partitioned.exchange) $('filter-exchange').value = partitioned.exchange;
    $('pr-min-operator').value = partitioned.prMinOperator;
    for (const [key, op] of Object.entries(partitioned.booleanSelects)) {
      const sel = $(`condition-${key}`);
      if (sel) {
        sel.value = op;
        if (key.startsWith('breakout_') && op === 'true') sel.querySelector('[value="true"]').hidden = false;
      }
    }
    for (const [slot, valStr] of Object.entries(partitioned.numericInputs)) {
      const [key, op] = slot.split(':');
      const input = $('filter-fields').querySelector(`input[data-key="${key}"][data-op="${op}"]`);
      if (input) input.value = valStr;
    }
    syncFilterGroupBadges({ openActive: true });
  }

  function readFilters({ skipDraftSave = false } = {}) {
    state.filters = [];
    for (const control of $('filter-fields').querySelectorAll('[data-key]')) {
      if (control.value === '') continue;
      state.filters.push({
        key: control.dataset.key,
        op: control.dataset.kind === 'boolean'
          ? control.value
          : (control.dataset.key === 'eff_pr' && control.dataset.op === 'gte' ? $('pr-min-operator').value : control.dataset.op),
        value: control.dataset.kind === 'boolean' ? undefined : Number(control.value),
      });
    }
    const scope = $('filter-pr-scope').value;
    if (scope === 'formal') state.filters.push({ key: 'pr', op: 'known' });
    if (scope === 'sample') state.filters.push({ key: 'pr', op: 'unknown' }, { key: 'sample_pr', op: 'known' });
    if (scope === 'unknown') state.filters.push({ key: 'eff_pr', op: 'unknown' });
    if ($('filter-exchange').value) state.filters.push({ key: 'exchange', op: 'eq', value: $('filter-exchange').value });
    if (state.extraFilters?.length) state.filters.push(...state.extraFilters);
    state.limit = 150;
    updateList({ skipDraftSave });
  }

  function refreshInstrumentOptions() {
    const list = $('instrument-options');
    list.replaceChildren();
    for (const row of (overview.instruments || stocks)) {
      list.append(option(row.symbol, row.name || row.symbol));
    }
    if (overview.benchmark && !stocks.some(s => s.symbol === overview.benchmark)) {
      list.append(option(overview.benchmark, `${overview.benchmark} · 市場基準`));
    }
  }

  function nodesAt(level) {
    return sectors.filter(s => s.level === level);
  }

  function renderHierarchy() {
    const selected = sectors.find(s => s.sector_id === state.sectorId);
    const ids = new Set([state.sectorId, ...(selected?.ancestor_ids || [])]);
    const sectorQ = state.sectorQuery || '';
    for (const [level, id, label] of [['major', 'sector-major', '所有大類'], ['middle', 'sector-middle', '所有中類'], ['small', 'sector-select', '所有小類']]) {
      const select = $(id);
      select.replaceChildren(option('', label));
      let pool = nodesAt(level);
      if (level === 'middle' && $('sector-major').value) {
        pool = pool.filter(s => s.parent_id === $('sector-major').value || (s.ancestor_ids || []).includes($('sector-major').value));
      }
      if (level === 'small' && $('sector-middle').value) {
        pool = pool.filter(s => s.parent_id === $('sector-middle').value || (s.ancestor_ids || []).includes($('sector-middle').value));
      }
      if (level === 'small' && !$('sector-middle').value && $('sector-major').value) {
        pool = pool.filter(s => (s.ancestor_ids || []).includes($('sector-major').value));
      }
      if (level === 'small' && !pool.length && !sectors.some(s => s.level)) pool = sectors;
      if (level === 'small' && sectorQ.trim()) {
        const matched = filterSectorOptions(pool, sectorQ);
        if (selected && selected.level === 'small' && !matched.some(s => s.sector_id === selected.sector_id)) {
          pool = [selected, ...matched];
        } else {
          pool = matched;
        }
      }
      for (const sec of pool) {
        select.append(option(sec.sector_id, `${sec.name} (${sec.member_count})`));
        if (ids.has(sec.sector_id)) select.value = sec.sector_id;
      }
    }
    const pills = $('sector-pills');
    pills.replaceChildren();
    const pillPool = sectorQ.trim()
      ? filterSectorOptions(sectors.filter(s => s.level === 'small' || !s.level), sectorQ).slice(0, 8)
      : sectors.filter(s => s.rank && (s.level === 'small' || !s.level)).slice(0, 6);
    for (const sec of pillPool) {
      const prefix = sec.rank ? `#${sec.rank} ` : '';
      const button = el('button', `sector-pill${sec.sector_id === state.sectorId ? ' active' : ''}`, `${prefix}${sec.name}`);
      button.type = 'button';
      button.addEventListener('click', () => setSector(sec.sector_id));
      pills.append(button);
    }
    $('list-heading').textContent = selected?.name || (state.sectorId && state.externalUrlActive ? '目前快照無此族群' : '全部標的');
  }

  function setSector(id) {
    const pane = targetPane();
    sectorPositions.set(state.sectorId, state[pane]);
    state.sectorId = id;
    state.limit = 150;
    const saved = sectorPositions.get(id);
    if (saved) state[pane] = saved;
    renderHierarchy();
    updateList();
  }

  function syncKindButtons() {
    const bar = $('kind-filters');
    if (!bar) return;
    const hasEtf = stocks.some(s => ['etf', 'etv', 'ets', 'etn'].includes(s.kind));
    const hasFundOther = stocks.some(s => ['fund', 'sp', 'pfd'].includes(s.kind));
    const hasEmg = stocks.some(s => s.kind === 'emerging');
    bar.hidden = !(hasEtf || hasFundOther || hasEmg);
    const etfBtn = bar.querySelector('[data-kind="etf"]');
    const fundBtn = bar.querySelector('[data-kind="fund_other"]');
    const emgBtn = bar.querySelector('[data-kind="emerging"]');
    if (etfBtn) etfBtn.hidden = !hasEtf;
    if (fundBtn) fundBtn.hidden = !hasFundOther;
    if (emgBtn) emgBtn.hidden = !hasEmg;
    const kindUnavailable = (state.kind === 'etf' && !hasEtf)
      || (state.kind === 'fund_other' && !hasFundOther)
      || (state.kind === 'emerging' && !hasEmg);
    if (!state.externalUrlActive && kindUnavailable) {
      state.kind = '';
    }
    for (const btn of bar.querySelectorAll('[data-kind]')) {
      const active = btn.dataset.kind === state.kind;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-pressed', String(active));
    }
  }

  function renderMeta() {
    const row = bySymbol(state.upper);
    state.stockVisible = Boolean(row);
    if (!row) {
      $('tv-link').removeAttribute('href');
      syncStarButtons();
    }
    $('upper-symbol').value = state.upper;
    $('lower-symbol').value = state.lower;
    const upperLabel = rowName(state.upper);
    const lowerLabel = rowName(state.lower);
    $('upper-name').textContent = upperLabel === state.upper ? '' : upperLabel;
    $('lower-name').textContent = lowerLabel === state.lower ? '' : lowerLabel;
    $('lower-name').hidden = lowerLabel === state.lower;
    const badge = KIND_BADGES[row?.kind] || '';
    const eqScope = row?.equity_pr == null ? '樣本' : '';
    const eqText = row?.equity_eff_pr !== null && row?.equity_eff_pr !== undefined ? ` · 純個股 ${eqScope}PR ${row.equity_eff_pr}` : '';
    const ret1 = row ? screenerValue(row, 'return_1') : null;
    const ret1Text = typeof ret1 === 'number' && Number.isFinite(ret1) ? ` (${formatPctChange(ret1)})` : '';
    const kindLabel = `${badge ? `${badge} · ` : ''}${formatPrText(row)}${eqText}`;
    const displayTitle = row ? `${row.symbol} ${row.name && row.name !== row.symbol ? row.name : ''}`.trim() : state.upper || '沒有符合條件的標的';
    $('active-stock-title').textContent = displayTitle;
    $('active-stock-subtitle').textContent = row ? `收盤 ${num(row.close)}${ret1Text} · ${kindLabel}` : '';
    if ($('sticky-stock-title')) $('sticky-stock-title').textContent = displayTitle;
    if ($('dock-stock-name')) $('dock-stock-name').textContent = displayTitle;
    const rsGain = state.rsCompare?.rs_gains?.[row?.symbol];
    const rsMeta = typeof rsGain === 'number' && Number.isFinite(rsGain) ? ` · ΔRS ${rsGain >= 0 ? '+' : ''}${num(rsGain, 1)}%` : '';
    if ($('sticky-stock-meta')) {
      $('sticky-stock-meta').textContent = row ? `收 ${num(row.close)}${ret1Text} · ${formatPrText(row)}${row.aligned ? ' · 多頭' : ''}${rsMeta}` : '';
    }
    $('screener-sub-title').textContent = `${state.lower} ${lowerLabel === state.lower ? '' : lowerLabel}`;
    $('active-metrics').replaceChildren();
    $('active-sectors').replaceChildren();
    syncDensityButtons();
    if (!row) {
      $('active-metrics').hidden = true;
      $('active-sectors').hidden = true;
      return;
    }

    if (state.detailDensity === 'summary') {
      $('active-metrics').hidden = true;
      $('active-sectors').hidden = true;
    } else if (state.detailDensity === 'compact') {
      $('active-metrics').hidden = false;
      $('active-sectors').hidden = false;

      if (row.aligned === true) {
        $('active-metrics').append(el('span', 'metric-tag tag-ok', '均線多頭 50/150/200✓'));
      } else {
        const maMarks = [50, 150, 200].map(p => {
          const v = screenerValue(row, `close_above_sma${p}`);
          return `${p}${v === true ? '✓' : v === false ? '✗' : '?'}`;
        }).join(' ');
        $('active-metrics').append(el('span', 'metric-tag tag-muted', `MA ${maMarks}`));
      }

      const m200Up = screenerValue(row, 'sma200_rising_1m');
      if (m200Up !== null) {
        $('active-metrics').append(el('span', `metric-tag ${m200Up ? 'tag-ok' : 'tag-muted'}`, m200Up ? 'MA200↑' : 'MA200平/降'));
      }

      const lo25 = screenerValue(row, 'above_52w_low_25pct'), pctLo = screenerValue(row, 'pct_above_52w_low');
      const hi25 = screenerValue(row, 'within_52w_high_25pct'), pctHi = screenerValue(row, 'pct_below_52w_high');
      if (typeof pctLo === 'number' || typeof pctHi === 'number') {
        const parts = [];
        if (typeof pctLo === 'number') parts.push(`低${pctLo >= 0 ? '+' : ''}${num(pctLo, 0)}%`);
        if (typeof pctHi === 'number') parts.push(`高-${num(pctHi, 1)}%`);
        const bothOk = lo25 === true && hi25 === true;
        $('active-metrics').append(el('span', `metric-tag ${bothOk ? 'tag-ok' : ''}`, `52W ${parts.join(' / ')}`));
      }

      if (screenerValue(row, 'rs_new_high') === true) {
        $('active-metrics').append(el('span', 'metric-tag tag-ok', `63 日內 RS 創年高 ${row.rs_high_date || ''}`));
      }
      const atrPct = screenerValue(row, 'atr14_pct');
      if (typeof atrPct === 'number' && Number.isFinite(atrPct)) {
        $('active-metrics').append(el('span', 'metric-tag', `ATR ${num(atrPct, 1)}%`));
      }
      if (state.rsCompare?.rs_gains && Object.hasOwn(state.rsCompare.rs_gains, row.symbol)) {
        const gain = state.rsCompare.rs_gains[row.symbol];
        $('active-metrics').append(el(
          'span',
          `metric-tag ${gain === null ? 'tag-muted' : gain > 0 ? 'tag-ok' : 'tag-muted'}`,
          gain === null ? 'ΔRS 不足' : `ΔRS ${gain >= 0 ? '+' : ''}${num(gain, 1)}%`,
        ));
      }

      const leafSectors = [];
      const seenLeafIds = new Set();
      for (const path of row.sector_paths || []) {
        if (path.small_id && !seenLeafIds.has(path.small_id)) {
          seenLeafIds.add(path.small_id);
          leafSectors.push({ id: path.small_id, name: path.small_name || path.small_id });
        }
      }
      if (!leafSectors.length) {
        for (let i = 0; i < (row.sector_ids || []).length; i++) {
          const sid = row.sector_ids[i];
          if (!seenLeafIds.has(sid)) {
            seenLeafIds.add(sid);
            leafSectors.push({ id: sid, name: row.sector_names?.[i] || sid });
          }
        }
      }
      for (const sec of leafSectors.slice(0, 3)) {
        const button = el('button', 'sector-chip-pill', sec.name);
        button.type = 'button';
        button.addEventListener('click', () => setSector(sec.id));
        $('active-sectors').append(button);
      }
      if (leafSectors.length > 3) {
        const moreBtn = el('button', 'sector-chip-pill sector-chip-more', `+${leafSectors.length - 3} 族群（展開）`);
        moreBtn.type = 'button';
        moreBtn.addEventListener('click', () => setDetailDensity('full'));
        $('active-sectors').append(moreBtn);
      }
    } else {
      $('active-metrics').hidden = false;
      $('active-sectors').hidden = false;
      for (const period of [50, 150, 200]) {
        const v = screenerValue(row, `close_above_sma${period}`);
        $('active-metrics').append(el('span', `metric-tag ${v === true ? 'tag-ok' : v === false ? 'tag-muted' : ''}`, `收盤 > MA${period} ${v === true ? '是' : v === false ? '否' : '不足'}`));
      }
      $('active-metrics').append(el('span', `metric-tag ${row.aligned ? 'tag-ok' : 'tag-muted'}`, row.aligned === true ? '均線多頭排列' : row.aligned === false ? '均線排列未符合' : '均線資料不足'));
      const m200Up = screenerValue(row, 'sma200_rising_1m');
      $('active-metrics').append(el('span', `metric-tag ${m200Up === true ? 'tag-ok' : m200Up === false ? 'tag-muted' : ''}`, `MA200 連升1M ${m200Up === true ? '是' : m200Up === false ? '否' : '不足'}`));
      const lo25 = screenerValue(row, 'above_52w_low_25pct'), pctLo = screenerValue(row, 'pct_above_52w_low');
      $('active-metrics').append(el('span', `metric-tag ${lo25 === true ? 'tag-ok' : lo25 === false ? 'tag-muted' : ''}`, `較 52W 低 ${lo25 === true ? '≥+25%' : lo25 === false ? '<+25%' : '不足'}${typeof pctLo === 'number' ? ` (${pctLo >= 0 ? '+' : ''}${num(pctLo, 1)}%)` : ''}`));
      const hi25 = screenerValue(row, 'within_52w_high_25pct'), pctHi = screenerValue(row, 'pct_below_52w_high');
      $('active-metrics').append(el('span', `metric-tag ${hi25 === true ? 'tag-ok' : hi25 === false ? 'tag-muted' : ''}`, `距 52W 高 ${hi25 === true ? '≤25%' : hi25 === false ? '>25%' : '不足'}${typeof pctHi === 'number' ? ` (-${num(pctHi, 1)}%)` : ''}`));
      const rs = screenerValue(row, 'rs_new_high');
      $('active-metrics').append(el('span', 'metric-tag', rs === true ? `63 日內 RS 曾創年高 ${row.rs_high_date || ''}` : rs === false ? '63 日內 RS 未創年高' : 'RS 歷史不足'));

      if (state.rsCompare?.rs_gains && Object.hasOwn(state.rsCompare.rs_gains, row.symbol)) {
        const gain = state.rsCompare.rs_gains[row.symbol];
        const chg = state.rsCompare.stock_changes?.[row.symbol];
        const cls = gain === null ? 'tag-muted' : gain > 0 ? 'tag-ok' : 'tag-muted';
        const label = gain === null
          ? '不足'
          : `${gain >= 0 ? '+' : ''}${num(gain, 2)}%${chg !== null && chg !== undefined ? ` · 股價 ${chg >= 0 ? '+' : ''}${num(chg, 1)}%` : ''}`;
        $('active-metrics').append(el('span', `metric-tag ${cls}`, `區間 ΔRS (${state.rsCompare.params.first}→${state.rsCompare.params.second}) ${label}`));
      }

      for (const path of row.sector_paths || []) {
        const button = el('button', 'sector-chip-btn', `${path.major_name} / ${path.middle_name} / ${path.small_name}`);
        button.type = 'button';
        button.addEventListener('click', () => setSector(path.small_id));
        $('active-sectors').append(button);
      }
      if (!row.sector_paths?.length) {
        for (let i = 0; i < (row.sector_ids || []).length; i++) {
          const button = el('button', 'sector-chip-btn', row.sector_names?.[i] || row.sector_ids[i]);
          button.type = 'button';
          button.addEventListener('click', () => setSector(row.sector_ids[i]));
          $('active-sectors').append(button);
        }
      }
    }
    $('tv-link').href = tradingViewUrl(market, row.symbol, row.exchange);
    syncStarButtons();
  }

  function syncDensityButtons() {
    const group = $('detail-density-group');
    if (!group) return;
    for (const btn of group.querySelectorAll('[data-density]')) {
      const active = btn.dataset.density === state.detailDensity;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-pressed', String(active));
    }
  }

  function setDetailDensity(mode) {
    if (!['summary', 'compact', 'full'].includes(mode)) return;
    state.detailDensity = mode;
    try { localStorage.setItem(DENSITY_KEY, mode); } catch {}
    if (state.stockVisible) renderMeta();
    else syncDensityButtons();
  }

  function activeWatchlist() {
    return watchlists.find(w => w.id === state.watchlistId) || watchlists.find(w => w.is_default) || watchlists[0] || null;
  }

  function activeWatchlistSymbols() {
    return new Set((activeWatchlist()?.items || []).map(item => item.symbol));
  }

  function syncStarButtons() {
    const starred = state.stockVisible && activeWatchlistSymbols().has(state.upper);
    $('toggle-watchlist-btn').disabled = !state.stockVisible;
    $('sticky-watchlist-btn').disabled = !state.stockVisible;
    if ($('toggle-watchlist-btn')) {
      $('toggle-watchlist-btn').classList.toggle('active', starred);
      $('toggle-watchlist-btn').setAttribute('aria-pressed', String(starred));
      $('toggle-watchlist-btn').textContent = starred ? '★ 已自選' : '☆ 自選';
    }
    if ($('sticky-watchlist-btn')) {
      $('sticky-watchlist-btn').classList.toggle('active', starred);
      $('sticky-watchlist-btn').setAttribute('aria-pressed', String(starred));
      $('sticky-watchlist-btn').textContent = starred ? '★' : '☆';
    }
  }

  function renderWatchlistControls() {
    const cur = activeWatchlist();
    if (cur) state.watchlistId = cur.id;
    for (const selId of ['screener-watchlist-select', 'panel-watchlist-select']) {
      const sel = $(selId);
      if (!sel) continue;
      sel.replaceChildren();
      if (!watchlists.length) {
        sel.append(option('', '我的自選（點 ☆ 自動建立）'));
      } else {
        for (const wl of watchlists) {
          sel.append(option(wl.id, `${wl.is_default ? '★ ' : ''}${wl.name} (${wl.item_count})`));
        }
        sel.value = cur ? cur.id : '';
      }
    }
    const onlyBtn = $('watchlist-only-btn');
    if (onlyBtn) {
      onlyBtn.textContent = `★ 自選 (${cur ? cur.item_count : 0})`;
      onlyBtn.classList.toggle('active', state.watchlistOnly);
      onlyBtn.setAttribute('aria-pressed', String(state.watchlistOnly));
    }
    if ($('screener-wl-rename')) $('screener-wl-rename').value = cur ? cur.name : '';
    if ($('screener-wl-save-name')) $('screener-wl-save-name').disabled = !cur;
    if ($('screener-wl-default')) $('screener-wl-default').disabled = !cur || Boolean(cur?.is_default);
    if ($('screener-wl-export')) $('screener-wl-export').disabled = !cur;
    if ($('screener-wl-delete')) $('screener-wl-delete').disabled = !cur;
    syncStarButtons();
  }

  function renderWatchlistPanel() {
    const container = $('screener-wl-items');
    if (!container) return;
    container.replaceChildren();
    const cur = activeWatchlist();
    if (!cur || !cur.items?.length) {
      container.append(el('p', 'list-empty', cur ? '此自選清單目前沒有標的，可在上方輸入代碼或直接點擊看盤的「☆ 自選」。' : '尚無自選清單；在上方輸入名稱新增，或瀏覽標的時按「☆ 自選」會自動建立。'));
      return;
    }
    for (const item of cur.items) {
      const rowMeta = bySymbol(item.symbol);
      const card = el('div', 'watchlist-item-row');
      const info = el('div', 'watchlist-item-info');
      info.append(
        el('strong', null, rowMeta?.name && rowMeta.name !== item.symbol ? `${item.symbol} ${rowMeta.name}` : item.symbol),
        el('span', 'muted', rowMeta ? `收 ${num(rowMeta.close)} · ${formatPrText(rowMeta)}` : '今日快照無資料'),
      );
      const noteInput = el('input', 'watchlist-note-input');
      noteInput.type = 'text';
      noteInput.maxLength = 240;
      noteInput.value = item.note || '';
      noteInput.placeholder = '備註…';
      noteInput.setAttribute('aria-label', `${item.symbol} 備註`);

      const actions = el('div', 'watchlist-item-actions');
      const saveBtn = el('button', 'quiet', '存備註');
      saveBtn.type = 'button';
      saveBtn.addEventListener('click', async () => {
        try {
          await fetchJson(`${app.dataset.watchlistsUrl}${cur.id}/items/${encodeURIComponent(item.symbol)}/`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ note: noteInput.value }),
          });
          await refreshWatchlists();
          if ($('screener-wl-status')) $('screener-wl-status').textContent = `已更新 ${item.symbol} 備註`;
        } catch (err) {
          if ($('screener-wl-status')) $('screener-wl-status').textContent = err.message;
        }
      });

      const viewBtn = el('button', 'quiet', '看圖');
      viewBtn.type = 'button';
      viewBtn.addEventListener('click', () => {
        selectSymbol(item.symbol, 'upper');
        toggleWatchlistPanel(false);
        if (matchMedia('(max-width: 800px)').matches) mobileChart();
      });

      const delBtn = el('button', 'quiet', '移除');
      delBtn.type = 'button';
      delBtn.addEventListener('click', async () => {
        try {
          await fetchJson(`${app.dataset.watchlistsUrl}${cur.id}/items/${encodeURIComponent(item.symbol)}/`, { method: 'DELETE' });
          await refreshWatchlists();
          if ($('screener-wl-status')) $('screener-wl-status').textContent = `已移除 ${item.symbol}`;
          if (state.watchlistOnly) updateList();
          else renderList();
        } catch (err) {
          if ($('screener-wl-status')) $('screener-wl-status').textContent = err.message;
        }
      });

      actions.append(saveBtn, viewBtn, delBtn);
      card.append(info, noteInput, actions);
      container.append(card);
    }
  }

  async function refreshWatchlists() {
    if (!app.dataset.watchlistsUrl) return;
    try {
      const data = await fetchJson(`${app.dataset.watchlistsUrl}?market=${encodeURIComponent(market)}`);
      watchlists = Array.isArray(data.watchlists) ? data.watchlists : [];
      if (!watchlists.some(w => w.id === state.watchlistId)) {
        state.watchlistId = (watchlists.find(w => w.is_default) || watchlists[0])?.id || '';
      }
      renderWatchlistControls();
      renderWatchlistPanel();
    } catch {
      // Non-fatal if offline/transient.
    }
  }

  async function ensureActiveWatchlist() {
    let cur = activeWatchlist();
    if (cur) return cur;
    const res = await fetchJson(app.dataset.watchlistsUrl, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ market, name: '我的自選', is_default: true }),
    });
    cur = res.watchlist;
    state.watchlistId = cur.id;
    await refreshWatchlists();
    return activeWatchlist() || cur;
  }

  async function toggleUpperWatchlistItem() {
    const sym = state.upper;
    if (!state.stockVisible || !sym || !app.dataset.watchlistsUrl) return;
    try {
      const cur = await ensureActiveWatchlist();
      const exists = (cur.items || []).some(i => i.symbol === sym);
      if (exists) {
        await fetchJson(`${app.dataset.watchlistsUrl}${cur.id}/items/${encodeURIComponent(sym)}/`, { method: 'DELETE' });
        await refreshWatchlists();
        $('screener-chart-status').textContent = `已將 ${sym} 移出「${cur.name}」`;
      } else {
        await fetchJson(`${app.dataset.watchlistsUrl}${cur.id}/items/`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ symbol: sym, note: '' }),
        });
        await refreshWatchlists();
        $('screener-chart-status').textContent = `已將 ${sym} 加入「${cur.name}」`;
      }
      if (state.watchlistOnly) updateList();
      else renderList();
    } catch (err) {
      $('screener-chart-status').textContent = err.message;
    }
  }

  function syncDockAndNav() {
    const target = state[targetPane()];
    const adj = adjacentSymbols(state.filtered, target);
    const hasPrev = Boolean(adj.prev);
    const hasNext = Boolean(adj.next);
    $('prev-stock').disabled = !hasPrev;
    $('next-stock').disabled = !hasNext;
    if ($('dock-prev-stock')) $('dock-prev-stock').disabled = !hasPrev;
    if ($('dock-next-stock')) $('dock-next-stock').disabled = !hasNext;
    const posText = adj.index >= 0 ? `${adj.index + 1} / ${adj.total}` : `0 / ${adj.total}`;
    if ($('dock-stock-pos')) $('dock-stock-pos').textContent = posText;
    if ($('sticky-stock-pos')) $('sticky-stock-pos').textContent = posText;
  }

  function syncActiveListItem() {
    const target = state[targetPane()];
    syncDockAndNav();
    const list = $('stock-list');
    let found = false;
    for (const item of list.querySelectorAll('.stock-item')) {
      const match = item.dataset.symbol === target;
      item.classList.toggle('active', match);
      item.setAttribute('aria-selected', String(match));
      if (match) found = true;
    }
    return found;
  }

  function renderList() {
    const target = state[targetPane()];
    $('filtered-count').textContent = `${state.filtered.length.toLocaleString()} 檔`;
    $('mobile-stock-count').textContent = state.filtered.length;
    syncDockAndNav();
    const list = $('stock-list');
    const scroll = list.scrollTop;
    list.replaceChildren();

    if (!state.filtered.length) {
      const empty = el('div', 'list-empty');
      empty.append(el('strong', null, momentumNotice() || '沒有符合條件的標的'),
        el('span', null, momentumNotice() ? '請查看篩選條件。' : '調整條件或查看資料不足的股票。'));
      list.append(empty);
    }
    const wlSet = activeWatchlistSymbols();
    for (const row of state.filtered.slice(0, state.limit)) {
      const active = row.symbol === target;
      const item = el('button', `stock-item${active ? ' active' : ''}`);
      item.type = 'button';
      item.dataset.symbol = row.symbol;
      item.setAttribute('role', 'option');
      item.setAttribute('aria-selected', String(active));

      const top = el('div', 'stock-item-top');
      const title = el('div');
      title.append(el('span', 'stock-item-title', row.symbol), el('span', 'stock-item-name', row.name || row.symbol));
      const badges = el('div', 'stock-item-badges');
      if (wlSet.has(row.symbol)) badges.append(el('span', 'mini-badge star', '★'));
      const badge = KIND_BADGES[row.kind];
      if (badge) badges.append(el('span', `mini-badge ${row.kind === 'emerging' ? 'emerging' : 'etf'}`, badge));
      const gain = state.rsCompare?.rs_gains?.[row.symbol];
      if (typeof gain === 'number' && Number.isFinite(gain)) {
        badges.append(el('span', `mini-badge ${gain >= 0 ? 'rs-gain-pos' : 'rs-gain-neg'}`, `ΔRS ${gain >= 0 ? '+' : ''}${num(gain, 1)}%`));
      }
      badges.append(el('span', 'mini-badge pr', formatPrText(row)));
      top.append(title, badges);

      const sub = el('div', 'stock-item-sub');
      const eqSub = row.equity_eff_pr !== null && row.equity_eff_pr !== undefined ? ` · 純股${row.equity_pr == null ? '樣本' : ''} ${row.equity_eff_pr}` : '';
      const vr20 = screenerValue(row, 'volume_ratio20');
      const vrSub = typeof vr20 === 'number' && Number.isFinite(vr20) && vr20 >= 1.5 ? ` · 量 ${num(vr20, 1)}x` : '';
      const rightSub = el('span', 'stock-item-quote-group');
      rightSub.append(el('span', 'stock-item-close', num(row.close)));
      const ret1 = screenerValue(row, 'return_1');
      if (typeof ret1 === 'number' && Number.isFinite(ret1)) {
        const chgCls = ret1 > 0 ? 'chg-up' : ret1 < 0 ? 'chg-down' : 'chg-flat';
        rightSub.append(el('span', `stock-item-chg ${chgCls}`, formatPctChange(ret1)));
      }
      sub.append(el('span', null, `${row.exchange || market}${eqSub}${vrSub}`), rightSub);
      item.append(top, sub);
      const evidence = state.contractionResult?.matches?.[row.symbol];
      const notes = [];
      if (state.highDays) notes.push(`${state.highDays} 日新高`);
      if (evidence) {
        const metric = {range: '均幅', true_range: '真實波幅', log_std: '標準差'}[state.contraction.metric];
        notes.push(`${metric} ${num(evidence.prior)}% → ${num(evidence.recent)}%（縮 ${num(evidence.reduction, 1)}%）`);
      }
      const width = state.widthResult?.matches?.[row.symbol];
      if (width) notes.push(`${state.rangeLimit.days} 日區間振幅 ${num(width.width)}%`);
      if ((width || evidence) && !row.indicators?.close_valid_span) notes.push('今日缺有效收盤');
      if (notes.length) item.append(el('span', 'stock-momentum', notes.join(' · ')));
      item.addEventListener('click', () => {
        selectSymbol(row.symbol);
        if (matchMedia('(max-width: 800px)').matches) mobileChart();
      });
      list.append(item);
    }
    list.scrollTop = scroll;
    $('list-more-wrap').hidden = state.limit >= state.filtered.length;
  }

  function renderExternalBanner() {
    const banner = $('external-filter-banner');
    if (!banner) return;
    banner.hidden = !state.externalUrlActive;
    if (!state.externalUrlActive) return;
    const tag = state.externalLabel ? `「${state.externalLabel}」` : '外部篩選連結';
    const scopeNote = state.externalSymbols ? `指定 ${state.externalSymbols.length} 檔 · ` : '';
    $('external-filter-text').textContent = `📌 正在檢視：${tag}（${scopeNote}目前符合 ${state.filtered.length.toLocaleString()} 檔，不覆蓋原草稿）`;
  }

  function momentumNotice() {
    return state.momentumInvalid ? '請修正動能選股參數' : state.momentumMessage || state.widthMessage || state.rsMessage || state.swingMessage;
  }

  function updateList({ skipDraftSave = false } = {}) {
    syncKindButtons();
    let pool = filterScreenerStocks(state.momentumInvalid ? [] : stocks, {
      highDays: state.highDays,
      widthMatches: state.rangeLimit ? (state.widthResult?.matches || {}) : null,
      contractionMatches: state.contraction ? (state.contractionResult?.matches || {}) : null,
      kind: state.kind,
      mode: state.mode,
      sectorId: state.sectorId,
      query: state.query,
      filters: state.filters,
      symbols: state.externalSymbols,
      excludeSymbols: state.externalExcludeSymbols,
    });
    if (state.watchlistOnly) {
      const wlSet = activeWatchlistSymbols();
      pool = pool.filter(r => wlSet.has(r.symbol));
    }
    if (state.rsMessage || state.swingMessage) pool = [];
    if (state.rsCompare) pool = pool.filter(r => state.rsCompare.matches?.[r.symbol] === true);
    if (state.swing) pool = pool.filter(r => state.swing[r.symbol] === true);
    state.filtered = sortScreenerStocks(pool, state.sortBy, state.rsCompare?.rs_gains || null, {
      fromUrl: state.externalUrlActive,
    });

    $('stock-sort').querySelector('[value="rs_gain_desc"]').disabled = !state.rsCompare;
    $('stock-sort').value = state.sortBy === 'rs_gain_desc' && !state.rsCompare ? 'strong_pr' : state.sortBy;
    for (const button of $('filter-presets').querySelectorAll('[data-mode]')) {
      button.classList.toggle('active', button.dataset.mode === state.mode);
      button.setAttribute('aria-pressed', String(button.dataset.mode === state.mode));
    }

    const count = state.filters.length + Number(state.highDays !== null) + Number(Boolean(state.contraction)) + Number(Boolean(state.rangeLimit))
      + (state.rsCompare || state.rsMessage ? 1 : 0) + (state.swing ? 1 : 0);
    $('filter-count').textContent = count;
    syncFilterGroupBadges();
    renderExternalBanner();
    $('filter-summary').textContent = momentumNotice() || (count
      ? `已啟用 ${count} 個條件，符合 ${state.filtered.length.toLocaleString()} 檔。條件缺少資料時不列為符合。`
      : '尚未啟用進階條件。');

    if (!state.filtered.length) {
      activeAbort?.abort();
      currentChart = null;
      const notice = momentumNotice() || '沒有符合條件的標的';
      controller.clear(notice);
      $('active-stock-title').textContent = notice;
      $('sticky-stock-title').textContent = notice;
      $('sticky-stock-meta').textContent = '';
      $('dock-stock-name').textContent = '—';
      $('upper-symbol').value = '';
      $('upper-name').textContent = '';
      $('tv-link').removeAttribute('href');
      state.stockVisible = false;
      syncStarButtons();
      $('active-stock-subtitle').textContent = '';
      $('active-metrics').replaceChildren();
      $('active-sectors').replaceChildren();
      $('screener-stock-quote').textContent = '';
      $('screener-sub-quote').textContent = '';
      $('screener-chart-status').textContent = '調整篩選條件後繼續瀏覽。';
      renderList();
      if (!skipDraftSave) saveLocalDraft();
      return;
    }

    const pane = targetPane();
    if (!state.filtered.some(r => r.symbol === state[pane])) {
      state[pane] = state.filtered[0].symbol;
    }
    renderList();
    renderMeta();
    loadChart();
    if (!skipDraftSave) saveLocalDraft();
  }

  function prefetchAdjacent(activeUpper, lower) {
    if (prefetchTimer) clearTimeout(prefetchTimer);
    prefetchTimer = setTimeout(() => {
      const adj = adjacentSymbols(state.filtered, activeUpper);
      for (const sym of [adj.next, adj.prev]) {
        if (!sym) continue;
        const key = `${sourceId}:${sym}:${lower}`;
        if (chartCache.has(key)) continue;
        const url = new URL(app.dataset.chartBaseUrl, location.origin);
        url.searchParams.set('symbol', sym);
        url.searchParams.set('benchmark', lower);
        url.searchParams.set('source_id', sourceId);
        fetchJson(url, { priority: 'low' })
          .then(payload => {
            if (chartCache.size > 60) chartCache.delete(chartCache.keys().next().value);
            chartCache.set(key, payload);
          })
          .catch(() => {});
      }
    }, 80);
  }

  async function loadChart() {
    if (!state.upper || !state.lower) return;
    activeAbort?.abort();
    const abort = new AbortController();
    activeAbort = abort;
    const upper = state.upper;
    const lower = state.lower;
    const key = `${sourceId}:${upper}:${lower}`;
    currentChart = null;
    controller.clear('讀取所選標的…');
    $('screener-chart-status').textContent = `正在讀取 ${upper} / ${lower}…`;
    try {
      let payload = chartCache.get(key);
      if (!payload) {
        const url = new URL(app.dataset.chartBaseUrl, location.origin);
        url.searchParams.set('symbol', upper);
        url.searchParams.set('benchmark', lower);
        url.searchParams.set('source_id', sourceId);
        payload = await fetchJson(url, { signal: abort.signal });
        if (chartCache.size > 60) chartCache.delete(chartCache.keys().next().value);
        chartCache.set(key, payload);
      }
      if (abort.signal.aborted || state.upper !== upper || state.lower !== lower) return;
      const sessions = payload.sessions;
      const stock = alignSeries(sessions, payload.stock.candles);
      const benchmark = alignSeries(sessions, payload.benchmark.candles);
      currentChart = {
        smas: { 50: computeSMA(stock, 50), 150: computeSMA(stock, 150), 200: computeSMA(stock, 200) },
        volSma: computeVolumeSMA(stock, 20),
        benchVolSma: computeVolumeSMA(benchmark, 20),
      };
      controller.setSeries({
        sessions,
        stock,
        benchmark,
        overlays: overlays(),
        rsLine: computeRSLine(stock, benchmark),
        volumeSma: currentChart.volSma,
        benchVolumeSma: currentChart.benchVolSma,
        subMode: $('subpane-mode').value,
        scaleMode: state.scaleMode,
        showVolume: state.showVolume,
        showSubPane: state.dual,
        touchPanLock: state.touchPanLock,
        hasGaps: stock.some(x => x === null) || benchmark.some(x => x === null),
        preserveBars: bars,
      });
      prefetchAdjacent(upper, lower);
    } catch (err) {
      if (err.name === 'AbortError') return;
      controller.clear('所選標的資料讀取失敗');
      $('screener-stock-quote').textContent = '';
      $('screener-sub-quote').textContent = '';
      $('screener-chart-status').textContent = err instanceof ScreenerError ? err.message : '圖表資料無法讀取，請重新整理資料。';
    }
  }

  function selectSymbol(symbol, explicitPane = null) {
    if (!isValidInstrument(symbol)) {
      activeAbort?.abort();
      currentChart = null;
      controller.clear('請選擇目前市場清單內的標的');
      $('screener-stock-quote').textContent = '';
      $('screener-sub-quote').textContent = '';
      $('screener-chart-status').textContent = '請選擇目前市場清單內的標的。';
      return;
    }
    const pane = explicitPane || targetPane();
    state[pane] = symbol;
    if (explicitPane === 'lower') saveLocalDraft();
    renderMeta();
    const matchedInDom = syncActiveListItem();
    if (!matchedInDom) renderList();
    loadChart();
    requestAnimationFrame(() => $('stock-list').querySelector('.active')?.scrollIntoView({ block: 'nearest' }));
  }

  function move(delta) {
    if (!state.filtered.length) return;
    const pane = targetPane();
    const adj = adjacentSymbols(state.filtered, state[pane]);
    const currentIndex = adj.index >= 0 ? adj.index : 0;
    const nextIndex = Math.max(0, Math.min(state.filtered.length - 1, currentIndex + delta));
    const row = state.filtered[nextIndex];
    if (!row || (adj.index >= 0 && nextIndex === currentIndex)) return;
    if (nextIndex >= state.limit) {
      state.limit = nextIndex + 1;
      renderList();
    }
    selectSymbol(row.symbol, pane);
  }

  function toggleFilters(force) {
    const show = force ?? $('filter-controls-panel').hidden;
    $('filter-controls-panel').hidden = !show;
    if (show && $('watchlist-manager-panel')) {
      $('watchlist-manager-panel').hidden = true;
      $('toggle-watchlist-panel')?.setAttribute('aria-expanded', 'false');
      $('mobile-show-watchlists')?.setAttribute('aria-expanded', 'false');
    }
    $('toggle-filters').setAttribute('aria-expanded', String(show));
    $('mobile-show-filters').setAttribute('aria-expanded', String(show));
    if (show) {
      if (app.classList.contains('mobile-list') || matchMedia('(max-width: 800px)').matches) mobileChart();
      $('filter-controls-panel').scrollIntoView({
        block: 'start',
        behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
      });
    }
  }

  function toggleWatchlistPanel(force) {
    const panel = $('watchlist-manager-panel');
    if (!panel) return;
    const show = force ?? panel.hidden;
    panel.hidden = !show;
    if (show) {
      $('filter-controls-panel').hidden = true;
      $('toggle-filters').setAttribute('aria-expanded', 'false');
      $('mobile-show-filters').setAttribute('aria-expanded', 'false');
    }
    $('toggle-watchlist-panel')?.setAttribute('aria-expanded', String(show));
    $('mobile-show-watchlists')?.setAttribute('aria-expanded', String(show));
    if (show) {
      if (app.classList.contains('mobile-list') || matchMedia('(max-width: 800px)').matches) mobileChart();
      renderWatchlistPanel();
      panel.scrollIntoView({
        block: 'start',
        behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
      });
    }
  }

  let rsAbort = null;
  async function applyRsCompare({ skipDraftSave = false } = {}) {
    const benchmark = $('rs-compare-benchmark').value.trim() || overview.benchmark || '';
    const first = $('rs-compare-first').value;
    const second = $('rs-compare-second').value;
    const minGain = $('rs-compare-min-gain').value.trim();
    const nonDecline = $('rs-compare-non-decline').checked;
    if (!first || !second) {
      $('rs-compare-status').textContent = '請選取兩個交易日（T1 與 T2）。';
      return false;
    }
    if (first >= second) {
      $('rs-compare-status').textContent = '比較日（T2）必須晚於起始日（T1）。';
      return false;
    }
    const url = new URL(app.dataset.rsCompareUrl, location.origin);
    url.searchParams.set('market', market);
    url.searchParams.set('source_id', sourceId);
    url.searchParams.set('benchmark', benchmark);
    url.searchParams.set('first', first);
    url.searchParams.set('second', second);
    if (minGain !== '') url.searchParams.set('min_gain_pct', minGain);
    if (nonDecline) url.searchParams.set('non_decline', '1');

    rsAbort?.abort();
    const controller = new AbortController();
    rsAbort = controller;
    $('apply-rs-compare').disabled = true;
    state.rsMessage = '正在比較兩日大盤相對 RS…';
    $('rs-compare-status').textContent = state.rsMessage;
    updateList({skipDraftSave: true});
    try {
      const result = await fetchJson(url, {signal: controller.signal});
      if (controller.signal.aborted) return false;
      if (result.source_id !== sourceId || result.market !== market) throw new ScreenerError('RS 快照已更新，請重新整理。');
      state.rsMessage = '';
      const minGainNum = minGain === '' ? null : Number(minGain);
      const params = {
        benchmark,
        first,
        second,
        min_gain_pct: minGainNum !== null && Number.isFinite(minGainNum) ? minGainNum : null,
        require_non_decline: nonDecline,
      };
      state.rsCompare = {
        params,
        matches: result.matches || {},
        rs_gains: result.rs_gains || {},
        stock_changes: result.stock_changes || {},
        benchmark_change_pct: result.benchmark_change_pct,
        status: result.status,
      };
      state.rsCompareDraft = params;
      const benchInfo = typeof result.benchmark_change_pct === 'number'
        ? ` · 基準 ${benchmark} ${result.benchmark_change_pct >= 0 ? '+' : ''}${num(result.benchmark_change_pct, 2)}%`
        : '';
      $('rs-compare-status').textContent = `已套用兩日 RS 比較 · 符合 ${result.match_count} / ${result.known_count} 檔可判斷標的${benchInfo}`;
      updateList({ skipDraftSave });
      return true;
    } catch (err) {
      if (controller.signal.aborted) return false;
      state.rsMessage = 'RS 比較未完成，請重試或取消比較。';
      $('rs-compare-status').textContent = err.message;
      updateList({skipDraftSave: true});
      return false;
    } finally {
      if (!controller.signal.aborted) $('apply-rs-compare').disabled = false;
    }
  }

  function clearRsCompare({ skipDraftSave = false } = {}) {
    rsAbort?.abort();
    $('apply-rs-compare').disabled = false;
    state.rsMessage = '';
    state.rsCompare = null;
    state.rsCompareDraft = null;
    $('rs-compare-first').value = '';
    $('rs-compare-second').value = '';
    $('rs-compare-min-gain').value = '';
    $('rs-compare-non-decline').checked = false;
    $('rs-compare-status').textContent = '尚未啟用。選取 T1 < T2 兩日期後即可篩選相對大盤轉強標的。';
    updateList({ skipDraftSave });
  }

  function renderPresetSelect() {
    const sel = $('preset-select');
    sel.replaceChildren(option('', '（目前：台美共用自動草稿）'));
    for (const preset of presets) {
      const tag = preset.market === 'ALL' ? '[共用] ' : `[${preset.market}] `;
      sel.append(option(preset.id, `${preset.is_default ? '★ 預設｜' : ''}${tag}${preset.name}`));
    }
    sel.value = presets.some(p => p.id === state.activePresetId) ? state.activePresetId : '';
    const hasSelected = Boolean(sel.value);
    const btnState = presetButtonDisabledState(hasSelected, false);
    $('save-new-preset').disabled = btnState.saveNew;
    $('update-preset').disabled = btnState.update;
    $('set-default-preset').disabled = btnState.setDefault;
    $('delete-preset').disabled = btnState.remove;
    const selectedPreset = presets.find(p => p.id === sel.value);
    if (selectedPreset) {
      $('preset-name').value = selectedPreset.name;
      if ($('preset-scope')) $('preset-scope').value = selectedPreset.market === 'ALL' ? 'ALL' : market;
    }
  }

  async function applyConfig(rawConfig, { applySector = true, applyFilters = true, runRemote = true, fromUrl = false } = {}) {
    const cfg = adaptConfigForMarket(rawConfig, { ...marketContextOptions(), preserveUrlFilters: fromUrl });
    if (!cfg) return { applied: false, listUpdated: false };
    setLockLower(cfg.lock_lower, { skipSave: true });
    if (cfg.lower_symbol && isValidInstrument(cfg.lower_symbol)) state.lower = cfg.lower_symbol;
    setDual(cfg.dual, { skipSave: true });
    setScale(cfg.scale_mode, { skipSave: true });
    state.showVolume = cfg.show_volume;
    $('toggle-volume').checked = cfg.show_volume;
    controller.updateOptions({ showVolume: cfg.show_volume });
    $('subpane-mode').value = cfg.sub_mode;
    controller.updateOptions({ subMode: cfg.sub_mode });
    setBarsRange(cfg.bars, { skipSave: true });

    if (applyFilters) {
      state.kind = cfg.kind;
      state.mode = cfg.mode;
      state.sortBy = cfg.sort_by;
      populateFilterControlsFromConfig(cfg);
      restoreMomentum(cfg);
      resetSwing();
      if (applySector) {
        const nextSector = fromUrl ? cfg.sector_id : resolveAppliedSectorId(
          state.sectorId,
          cfg.sector_id,
          sectors.map(s => s.sector_id),
          { applySector: true },
        );
        if (fromUrl || nextSector !== state.sectorId) {
          state.sectorId = nextSector;
          renderHierarchy();
        }
      }
      rsAbort?.abort();
      $('apply-rs-compare').disabled = false;
      state.rsCompare = null;
      state.rsMessage = cfg.rs_compare && runRemote ? '正在比較兩日大盤相對 RS…' : '';
      state.rsCompareDraft = cfg.rs_compare;
      if (cfg.rs_compare) {
        $('rs-compare-benchmark').value = cfg.rs_compare.benchmark || overview.benchmark || '';
        $('rs-compare-first').value = cfg.rs_compare.first || '';
        $('rs-compare-second').value = cfg.rs_compare.second || '';
        $('rs-compare-min-gain').value = cfg.rs_compare.min_gain_pct !== null && cfg.rs_compare.min_gain_pct !== undefined
          ? String(cfg.rs_compare.min_gain_pct)
          : '';
        $('rs-compare-non-decline').checked = Boolean(cfg.rs_compare.require_non_decline);
      } else {
        $('rs-compare-status').textContent = '尚未啟用兩日 RS 比較。';
        $('rs-compare-first').value = '';
        $('rs-compare-second').value = '';
        $('rs-compare-min-gain').value = '';
        $('rs-compare-non-decline').checked = false;
      }
      readFilters({ skipDraftSave: true });
      if (runRemote && cfg.rs_compare) {
        const ok = await applyRsCompare({ skipDraftSave: true });
        if (!ok && state.rsCompareDraft === cfg.rs_compare) {
          $('rs-compare-status').textContent += '（若跨市場日期為休市日，請微調 T1 / T2）';
        }
      }
      return { applied: true, listUpdated: true };
    }
    return { applied: true, listUpdated: false };
  }

  async function refreshPresets() {
    if (!app.dataset.presetsUrl) return;
    try {
      const data = await fetchJson(`${app.dataset.presetsUrl}?market=${encodeURIComponent(market)}&include_shared=1`);
      presets = Array.isArray(data.presets) ? data.presets : [];
      renderPresetSelect();
    } catch {
      // Non-fatal: localStorage draft still works offline.
    }
  }

  async function mutatePreset(actionFn, successMsg) {
    const locked = presetButtonDisabledState(false, true);
    $('save-new-preset').disabled = locked.saveNew;
    $('update-preset').disabled = locked.update;
    $('set-default-preset').disabled = locked.setDefault;
    $('delete-preset').disabled = locked.remove;
    $('preset-status').textContent = '正在同步條件組合…';
    try {
      await actionFn();
      await Promise.all([refreshPresets(), refreshWatchlists()]);
      saveLocalDraft();
      $('preset-status').textContent = successMsg;
    } catch (err) {
      $('preset-status').textContent = err.message;
    } finally {
      renderPresetSelect();
    }
  }

  let lastVersionCheckAt = Date.now();
  const debouncedReadFilters = createDebounced(() => readFilters(), 150);
  const debouncedSearch = createDebounced(() => {
    state.query = $('stock-search').value;
    state.limit = 150;
    updateList();
  }, 150);

  async function refresh(manual = false) {
    if (refreshing) return;
    refreshing = true;
    try {
      lastVersionCheckAt = Date.now();
      if (app.dataset.versionUrl) {
        const version = await fetchJson(app.dataset.versionUrl);
        if (!shouldReloadOverviewForVersion(sourceId, version)) {
          if (manual) $('screener-chart-status').textContent = `已核對最新結果 · 行情日 ${overview.as_of}`;
          return;
        }
      }
      const next = await fetchJson(app.dataset.overviewUrl);
      if (next.source_id !== sourceId) {
        overview = next;
        stocks = next.stocks || [];
        sectors = next.sectors || [];
        sourceId = next.source_id;
        chartCache.clear();
        readMomentum(true);
        rsAbort?.abort();
        $('apply-rs-compare').disabled = false;
        state.rsMessage = state.rsCompareDraft ? '正在比較兩日大盤相對 RS…' : '';
        if (state.swing || swingAbort) {
          resetSwing('行情版本已更新，請重算低點比較或取消。', {block: true});
        }
        state.rsCompare = null;
        const savedControls = [...$('filter-fields').querySelectorAll('input,select')].map(c => ({
          id: c.id, key: c.dataset.key, op: c.dataset.op, value: c.value,
        }));
        buildControls();
        if (state.externalUrlActive) {
          populateFilterControlsFromConfig({ filters: state.filters });
        } else {
          for (const saved of savedControls) {
            const control = saved.id
              ? $(saved.id)
              : [...$('filter-fields').querySelectorAll('input')].find(c => c.dataset.key === saved.key && c.dataset.op === saved.op);
            if (control) {
              control.value = saved.value;
              if (control.dataset.key?.startsWith('breakout_') && saved.value === 'true') {
                control.querySelector('[value="true"]').hidden = false;
              }
            }
          }
          syncFilterGroupBadges({ openActive: true });
        }
        refreshInstrumentOptions();
        renderHierarchy();
        updateSourceSummary();
        if (!stocks.some(s => s.symbol === state.upper)) state.upper = stocks[0]?.symbol || '';
        if (!(next.instruments || stocks).some(s => s.symbol === state.lower) && state.lower !== next.benchmark) {
          state.lower = next.benchmark;
        }
        readFilters({ skipDraftSave: true });
        if (state.rsCompareDraft) await applyRsCompare({ skipDraftSave: true });
      } else if (manual) {
        $('screener-chart-status').textContent = `已核對最新結果 · 行情日 ${overview.as_of}`;
      }
    } catch (err) {
      $('daily-update-state').textContent = '更新檢查失敗・保留原結果';
      if (manual) $('screener-chart-status').textContent = err.message;
    } finally {
      refreshing = false;
    }
  }

  // Hierarchy & filtering events
  for (const [id, level] of [['sector-major', 'major'], ['sector-middle', 'middle'], ['sector-select', 'small']]) {
    $(id).addEventListener('change', () => {
      let value = $(id).value;
      if (!value && level === 'small') value = $('sector-middle').value || $('sector-major').value;
      if (!value && level === 'middle') value = $('sector-major').value;
      setSector(value);
    });
  }
  $('clear-sector').addEventListener('click', () => {
    state.sectorQuery = '';
    if ($('sector-search')) $('sector-search').value = '';
    setSector('');
  });
  $('sector-search')?.addEventListener('input', () => {
    state.sectorQuery = $('sector-search').value;
    renderHierarchy();
  });
  $('kind-filters')?.addEventListener('click', event => {
    const button = event.target.closest('[data-kind]');
    if (button) { state.kind = button.dataset.kind; state.limit = 150; updateList(); }
  });
  $('filter-presets').addEventListener('click', event => {
    const button = event.target.closest('[data-mode]');
    if (button) { state.mode = button.dataset.mode; state.limit = 150; updateList(); }
  });
  $('stock-search').addEventListener('input', () => debouncedSearch.call());
  $('stock-sort').addEventListener('change', () => { state.sortBy = $('stock-sort').value; updateList(); });
  $('prev-stock').addEventListener('click', () => move(-1));
  $('next-stock').addEventListener('click', () => move(1));
  $('show-more-stocks').addEventListener('click', () => { state.limit += 150; renderList(); });

  // Pane activation & explicit lock-lower control (NO pointerdown on canvases)
  $('activate-upper').addEventListener('click', () => activate('upper'));
  $('activate-lower').addEventListener('click', () => activate('lower'));
  $('lock-lower-pane').addEventListener('change', () => setLockLower($('lock-lower-pane').checked));
  $('upper-symbol').addEventListener('change', () => {
    const sym = $('upper-symbol').value.trim();
    if (!sym) return;
    if (!state.lockLower) activate('upper');
    selectSymbol(sym, 'upper');
  });
  $('lower-symbol').addEventListener('change', () => {
    const sym = $('lower-symbol').value.trim();
    if (!sym) return;
    selectSymbol(sym, 'lower');
  });

  // Chart toolbar
  $('mode-single').addEventListener('click', () => setDual(false));
  $('mode-dual').addEventListener('click', () => setDual(true));
  $('scale-linear').addEventListener('click', () => setScale('linear'));
  $('scale-log').addEventListener('click', () => setScale('log'));
  for (const n of [50, 150, 200]) $(`toggle-sma${n}`).addEventListener('change', () => controller.updateOptions({ overlays: overlays() }));
  $('toggle-volume').addEventListener('change', () => {
    state.showVolume = $('toggle-volume').checked;
    controller.updateOptions({ showVolume: state.showVolume });
    saveLocalDraft();
  });
  $('subpane-mode').addEventListener('change', () => {
    controller.updateOptions({ subMode: $('subpane-mode').value });
    saveLocalDraft();
  });
  for (const button of document.querySelectorAll('#range-buttons [data-bars]')) {
    button.addEventListener('click', () => setBarsRange(Number(button.dataset.bars)));
  }
  $('toggle-touch-pan')?.addEventListener('click', () => {
    state.touchPanLock = !state.touchPanLock;
    app.classList.toggle('touch-pan-active', state.touchPanLock);
    $('toggle-touch-pan').classList.toggle('active', state.touchPanLock);
    $('toggle-touch-pan').setAttribute('aria-pressed', String(state.touchPanLock));
    $('toggle-touch-pan').textContent = state.touchPanLock ? 'K 線拖曳已鎖定' : '滑動捲頁優先';
    controller.updateOptions({ touchPanLock: state.touchPanLock });
  });
  $('screener-zoom-in').addEventListener('click', () => controller.zoomIn());
  $('screener-zoom-out').addEventListener('click', () => controller.zoomOut());
  $('screener-reset').addEventListener('click', () => controller.reset(bars));

  $('momentum-panel').addEventListener('input', () => {
    readMomentum();
    updateList();
  });
  $('momentum-panel').addEventListener('click', event => {
    const chip = event.target.closest('[data-high]');
    if (chip) {
      $('high-days').value = chip.dataset.high;
      readMomentum();
      updateList();
    }
  });
  $('retry-width').addEventListener('click', () => {
    readWidth(true);
    updateList();
  });
  $('retry-contraction').addEventListener('click', () => {
    readMomentum(true);
    updateList();
  });

  // Filter drawer, clear, and mobile dock
  $('toggle-filters').addEventListener('click', () => toggleFilters());
  $('clear-filters').addEventListener('click', () => {
    restoreMomentum();
    resetFilterControlsDom();
    state.kind = '';
    state.mode = 'all';
    state.sortBy = 'strong_pr';
    resetSwing();
    clearRsCompare({ skipDraftSave: true });
    readFilters();
    $('preset-status').textContent = '已重設條件（已暫存草稿）。';
  });
  $('mobile-show-chart').addEventListener('click', mobileChart);
  $('mobile-show-list').addEventListener('click', mobileList);
  $('mobile-show-watchlists')?.addEventListener('click', () => toggleWatchlistPanel());
  $('mobile-show-filters').addEventListener('click', () => toggleFilters(app.classList.contains('mobile-list') ? true : undefined));
  $('toggle-watchlist-btn')?.addEventListener('click', () => toggleUpperWatchlistItem());
  $('sticky-watchlist-btn')?.addEventListener('click', () => toggleUpperWatchlistItem());
  $('toggle-watchlist-panel')?.addEventListener('click', () => toggleWatchlistPanel());
  $('watchlist-only-btn')?.addEventListener('click', () => {
    state.watchlistOnly = !state.watchlistOnly;
    renderWatchlistControls();
    updateList({ skipDraftSave: true });
  });
  for (const selId of ['screener-watchlist-select', 'panel-watchlist-select']) {
    $(selId)?.addEventListener('change', () => {
      state.watchlistId = $(selId).value;
      renderWatchlistControls();
      renderWatchlistPanel();
      if (state.watchlistOnly) updateList({ skipDraftSave: true });
      else renderList();
    });
  }
  $('screener-wl-create')?.addEventListener('click', async () => {
    const name = $('screener-wl-new-name').value.trim();
    if (!name) { $('screener-wl-status').textContent = '請輸入新清單名稱。'; return; }
    try {
      const res = await fetchJson(app.dataset.watchlistsUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ market, name, is_default: watchlists.length === 0 }),
      });
      state.watchlistId = res.watchlist?.id || '';
      $('screener-wl-new-name').value = '';
      await refreshWatchlists();
      $('screener-wl-status').textContent = `已建立自選清單「${name}」`;
      if (state.watchlistOnly) updateList({ skipDraftSave: true });
      else renderList();
    } catch (err) {
      $('screener-wl-status').textContent = err.message;
    }
  });
  $('screener-wl-save-name')?.addEventListener('click', async () => {
    const cur = activeWatchlist();
    if (!cur) return;
    const name = $('screener-wl-rename').value.trim();
    if (!name) return;
    try {
      await fetchJson(`${app.dataset.watchlistsUrl}${cur.id}/`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, is_default: Boolean(cur.is_default) }),
      });
      await refreshWatchlists();
      $('screener-wl-status').textContent = `已更名為「${name}」`;
    } catch (err) {
      $('screener-wl-status').textContent = err.message;
    }
  });
  $('screener-wl-default')?.addEventListener('click', async () => {
    const cur = activeWatchlist();
    if (!cur) return;
    try {
      await fetchJson(`${app.dataset.watchlistsUrl}${cur.id}/`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: cur.name, is_default: true }),
      });
      await refreshWatchlists();
      $('screener-wl-status').textContent = `已將「${cur.name}」設為預設清單`;
    } catch (err) {
      $('screener-wl-status').textContent = err.message;
    }
  });
  $('screener-wl-export')?.addEventListener('click', async () => {
    const cur = activeWatchlist();
    if (!cur) return;
    const btn = $('screener-wl-export');
    btn.disabled = true;
    try {
      await downloadWatchlistCsv(app.dataset.watchlistsUrl, cur);
      $('screener-wl-status').textContent = `已匯出「${cur.name}」CSV（${(cur.items || []).length} 檔）`;
    } catch (err) {
      $('screener-wl-status').textContent = err.message;
    } finally {
      btn.disabled = !activeWatchlist();
    }
  });
  $('screener-wl-delete')?.addEventListener('click', async () => {
    const cur = activeWatchlist();
    if (!cur) return;
    try {
      await fetchJson(`${app.dataset.watchlistsUrl}${cur.id}/`, { method: 'DELETE' });
      state.watchlistId = '';
      await refreshWatchlists();
      $('screener-wl-status').textContent = `已刪除「${cur.name}」`;
      if (state.watchlistOnly) updateList({ skipDraftSave: true });
      else renderList();
    } catch (err) {
      $('screener-wl-status').textContent = err.message;
    }
  });
  $('screener-wl-add-btn')?.addEventListener('click', async () => {
    const symbol = $('screener-wl-add-sym').value.trim().toUpperCase();
    const note = $('screener-wl-add-note').value.trim();
    if (!symbol) { $('screener-wl-status').textContent = '請輸入股票代碼。'; return; }
    try {
      const cur = await ensureActiveWatchlist();
      await fetchJson(`${app.dataset.watchlistsUrl}${cur.id}/items/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ symbol, note }),
      });
      $('screener-wl-add-sym').value = '';
      $('screener-wl-add-note').value = '';
      await refreshWatchlists();
      $('screener-wl-status').textContent = `已將 ${symbol} 加入「${cur.name}」`;
      if (state.watchlistOnly) updateList({ skipDraftSave: true });
      else renderList();
    } catch (err) {
      $('screener-wl-status').textContent = err.message;
    }
  });
  $('dock-prev-stock')?.addEventListener('click', () => move(-1));
  $('dock-next-stock')?.addEventListener('click', () => move(1));
  $('dock-toggle-list')?.addEventListener('click', () => {
    if (app.classList.contains('mobile-list')) mobileChart();
    else mobileList();
  });
  $('dock-toggle-filters')?.addEventListener('click', () => toggleFilters(true));
  $('sticky-scroll-top')?.addEventListener('click', () => {
    $('upper-pane')?.scrollIntoView({
      block: 'start',
      behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
    });
  });

  // Two-date RS compare and legacy swing lows
  $('apply-rs-compare').addEventListener('click', () => applyRsCompare());
  $('clear-rs-compare').addEventListener('click', () => clearRsCompare());

  let swingAbort = null;
  function resetSwing(message = '尚未啟用低點條件。', {block = false} = {}) {
    swingAbort?.abort();
    swingAbort = null;
    state.swing = null;
    state.swingMessage = block ? message : '';
    $('apply-swing').disabled = false;
    $('swing-status').textContent = message;
  }

  $('apply-swing').addEventListener('click', async () => {
    const url = new URL(app.dataset.lowUrl, location.origin);
    url.searchParams.set('market', market);
    url.searchParams.set('source_id', sourceId);
    for (const key of ['benchmark', 'first', 'second', 'left', 'right', 'radius']) {
      url.searchParams.set(key, $(`swing-${key}`).value);
    }
    resetSwing('正在計算已確認低點…', {block: true});
    const request = new AbortController();
    swingAbort = request;
    $('apply-swing').disabled = true;
    updateList({skipDraftSave: true});
    try {
      const result = await fetchJson(url, {signal: request.signal});
      if (request.signal.aborted) return;
      if (result.source_id !== sourceId) throw new ScreenerError('行情版本已更新，請重算。');
      state.swingMessage = '';
      state.swing = result.matches;
      const known = Object.values(result.matches || {}).filter(v => v !== null).length;
      $('swing-status').textContent = `已啟用低點比較 · 可判斷 ${known} / ${stocks.length} 檔${result.status === 'incomplete' ? ' · 部分日期窗口尚未完成或資料不足' : ''}`;
      updateList();
    } catch (err) {
      if (!request.signal.aborted) {
        resetSwing(err.message, {block: true});
        updateList({skipDraftSave: true});
      }
    } finally {
      if (swingAbort === request) {
        swingAbort = null;
        $('apply-swing').disabled = false;
      }
    }
  });
  $('clear-swing').addEventListener('click', () => {
    resetSwing();
    updateList();
  });

  // Saved presets bar events
  $('preset-select').addEventListener('change', async () => {
    const id = $('preset-select').value;
    state.activePresetId = id;
    renderPresetSelect();
    if (!id) {
      $('preset-name').value = '';
      $('preset-status').textContent = '已切換回自動草稿。';
      saveLocalDraft();
      return;
    }
    const preset = presets.find(p => p.id === id);
    if (!preset) return;
    $('preset-status').textContent = `已載入「${preset.name}」`;
    await applyConfig(preset.config, { applySector: true, applyFilters: true, runRemote: true });
    saveLocalDraft();
  });

  $('detail-density-group')?.addEventListener('click', event => {
    const btn = event.target.closest('[data-density]');
    if (btn) setDetailDensity(btn.dataset.density);
  });

  $('save-new-preset').addEventListener('click', async () => {
    if (state.momentumInvalid) {
      $('preset-status').textContent = '請先修正動能選股參數。';
      return;
    }
    const name = $('preset-name').value.trim();
    if (!name) {
      $('preset-status').textContent = '請先輸入條件組合名稱。';
      $('preset-name').focus();
      return;
    }
    const targetMarket = $('preset-scope')?.value === market ? market : 'ALL';
    await mutatePreset(async () => {
      const res = await fetchJson(app.dataset.presetsUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ market: targetMarket, name, config: captureConfig(), is_default: false }),
      });
      state.activePresetId = res.preset?.id || '';
    }, `已儲存${targetMarket === 'ALL' ? '台美共用' : `${targetMarket} 專用`}條件組合「${name}」`);
  });

  $('update-preset').addEventListener('click', async () => {
    if (state.momentumInvalid) {
      $('preset-status').textContent = '請先修正動能選股參數。';
      return;
    }
    if (!state.activePresetId) return;
    const current = presets.find(p => p.id === state.activePresetId);
    if (!current) return;
    const name = $('preset-name').value.trim() || current.name;
    const detailUrl = `${app.dataset.presetsUrl}${state.activePresetId}/`;
    await mutatePreset(async () => {
      await fetchJson(detailUrl, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, config: captureConfig(), is_default: Boolean(current.is_default) }),
      });
    }, `已更新條件組合「${name}」`);
  });

  $('set-default-preset').addEventListener('click', async () => {
    if (!state.activePresetId) return;
    const current = presets.find(p => p.id === state.activePresetId);
    if (!current) return;
    const detailUrl = `${app.dataset.presetsUrl}${state.activePresetId}/`;
    const targetName = current.name || '';
    await mutatePreset(async () => {
      await fetchJson(detailUrl, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: current.name, config: current.config, is_default: true }),
      });
    }, `已將「${targetName}」設為${current.market === 'ALL' ? '台美共用' : ` ${market} `}預設條件`);
  });

  $('delete-preset').addEventListener('click', async () => {
    if (!state.activePresetId) return;
    const deletingId = state.activePresetId;
    const detailUrl = `${app.dataset.presetsUrl}${deletingId}/`;
    await mutatePreset(async () => {
      await fetchJson(detailUrl, { method: 'DELETE' });
      if (state.activePresetId === deletingId) state.activePresetId = '';
      $('preset-name').value = '';
    }, '已刪除條件組合');
  });

  $('refresh-data').addEventListener('click', () => refresh(true));
  const timer = setInterval(() => { if (!document.hidden) refresh(); }, 300000);
  const onVisibilityChange = () => {
    if (!document.hidden && Date.now() - lastVersionCheckAt >= 60000) refresh();
  };
  document.addEventListener('visibilitychange', onVisibilityChange);
  window.addEventListener('pagehide', () => {
    clearInterval(timer);
    document.removeEventListener('visibilitychange', onVisibilityChange);
    debouncedReadFilters.cancel();
    debouncedSearch.cancel();
    scheduleContraction.cancel();
    contractionRequest.cancel();
    scheduleWidth.cancel();
    widthRequest.cancel();
    rsAbort?.abort();
    swingAbort?.abort();
    if (prefetchTimer) clearTimeout(prefetchTimer);
    activeAbort?.abort();
    controller.destroy();
  }, { once: true });

  document.addEventListener('keydown', event => {
    if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey || event.target.closest('input,select,textarea,[contenteditable]')) return;
    if (['ArrowDown', 'j', 'J'].includes(event.key)) { event.preventDefault(); move(1); }
    else if (['ArrowUp', 'k', 'K'].includes(event.key)) { event.preventDefault(); move(-1); }
  });

  updateSourceSummary();
  buildControls();
  restoreMomentum();
  refreshInstrumentOptions();
  renderHierarchy();
  updatePaneHint();

  await Promise.all([refreshPresets(), refreshWatchlists()]);
  const urlParams = new URLSearchParams(location.search);
  const explicitSector = urlParams.get('sector');
  const explicitSymbol = urlParams.get('symbol');
  const urlOverrides = parseScreenerUrlOverrides(location.search);
  if (urlOverrides?.hasExternalOverrides) {
    state.externalUrlActive = true;
    state.externalSymbols = urlOverrides.symbols;
    state.externalExcludeSymbols = urlOverrides.excludeSymbols || null;
    state.externalLabel = urlOverrides.invalidSymbols ? '代碼格式有誤' : (urlOverrides.label || '');
  }
  const draft = loadLocalDraft();
  const defaultPreset = presets.find(p => p.is_default && p.market === market) || presets.find(p => p.is_default);
  await hydrateInitialScreenerView({
    explicitSector,
    draft,
    defaultPreset,
    urlOverrides,
    setActivePresetId: id => { state.activePresetId = id; },
    renderPresetSelect,
    setPresetStatus: msg => { $('preset-status').textContent = msg; },
    applyConfig,
    renderFallback: () => {
      renderMeta();
      updateList({ skipDraftSave: true });
    },
  });
  $('clear-external-filter')?.addEventListener('click', async () => {
    debouncedReadFilters.cancel();
    debouncedSearch.cancel();
    state.externalUrlActive = false;
    state.externalSymbols = null;
    state.externalExcludeSymbols = null;
    state.externalLabel = '';
    state.query = '';
    $('stock-search').value = '';
    try {
      const cleanUrl = new URL(location.href);
      cleanUrl.search = '';
      cleanUrl.searchParams.set('market', market);
      history.replaceState(null, '', cleanUrl.toString());
    } catch {}
    const restoredDraft = loadLocalDraft();
    const fallbackPreset = presets.find(p => p.is_default && p.market === market) || presets.find(p => p.is_default);
    await hydrateInitialScreenerView({
      explicitSector: '',
      draft: restoredDraft,
      defaultPreset: fallbackPreset,
      urlOverrides: null,
      setActivePresetId: id => { state.activePresetId = id; },
      renderPresetSelect,
      setPresetStatus: msg => { $('preset-status').textContent = msg; },
      applyConfig,
      renderFallback: () => {
        resetFilterControlsDom();
        restoreMomentum();
        state.sectorId = '';
        state.mode = 'all';
        state.kind = '';
        state.sortBy = 'strong_pr';
        state.filters = [];
        $('preset-status').textContent = '已結束外部連結檢視。';
        renderHierarchy();
        clearRsCompare({ skipDraftSave: true });
      },
    });
  });
  const allowExplicitSymbol = !state.externalUrlActive || state.filtered.some(row => row.symbol === explicitSymbol);
  if (explicitSymbol && allowExplicitSymbol && isValidInstrument(explicitSymbol) && state.upper !== explicitSymbol) {
    selectSymbol(explicitSymbol, 'upper');
  }
  hydrated = true;
}

if (app) {
  initialize().catch(err => {
    $('screener-chart-status').textContent = err instanceof ScreenerError ? err.message : '看盤資料初始化失敗，請重新整理。';
    $('stock-list').replaceChildren(el('p', 'list-empty', '資料尚未就緒，請稍後重新整理。'));
  });
}
