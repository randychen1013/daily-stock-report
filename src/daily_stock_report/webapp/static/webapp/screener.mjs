/* Fast stock screener cockpit: fine sector pills, keyboard rapid scanning, synchronized K-line + SMA + RS Line. */
import {
  alignSeries,
  computeRSLine,
  computeSMA,
  filterScreenerStocks,
  formatPrice,
  sortScreenerStocks,
  tradingViewUrl,
} from './chart-model.mjs';
import { createSyncChartController } from './chart-renderer.mjs';

const app = document.getElementById('screener-app');
const PAGE_BATCH = 150;

class ScreenerError extends Error {}

function formatBadgeNum(value, decimals = 2) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return '—';
  return Number(value).toFixed(decimals).replace(/\.00$/, '');
}

async function fetchJson(url, signal) {
  const parsed = new URL(url, window.location.origin);
  if (parsed.origin !== window.location.origin) throw new ScreenerError('來源網址不合法。');
  const resp = await fetch(parsed, {
    credentials: 'same-origin',
    headers: { Accept: 'application/json' },
    signal,
  });
  if (resp.status === 409) throw new ScreenerError('資料快照已更新，請重新整理頁面。');
  if (resp.redirected || !resp.headers.get('content-type')?.includes('application/json')) {
    throw new ScreenerError('登入狀態已失效，請重新登入。');
  }
  if (!resp.ok) throw new ScreenerError('目前無法讀取看盤資料，請確認本機每日資料是否已產生。');
  return resp.json();
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

async function initializeScreener() {
  const market = app.dataset.market;
  const overviewUrl = app.dataset.overviewUrl;
  const chartBaseUrl = app.dataset.chartBaseUrl;
  const initialSymbol = app.dataset.initialSymbol || '';
  const initialSector = app.dataset.initialSector || '';

  const sectorSelect = document.getElementById('sector-select');
  const sectorPills = document.getElementById('sector-pills');
  const filterPresets = document.getElementById('filter-presets');
  const searchInput = document.getElementById('stock-search');
  const sortSelect = document.getElementById('stock-sort');
  const filteredCountEl = document.getElementById('filtered-count');
  const stockListEl = document.getElementById('stock-list');
  const listMoreWrap = document.getElementById('list-more-wrap');
  const showMoreBtn = document.getElementById('show-more-stocks');
  const prevBtn = document.getElementById('prev-stock');
  const nextBtn = document.getElementById('next-stock');

  const titleEl = document.getElementById('active-stock-title');
  const subtitleEl = document.getElementById('active-stock-subtitle');
  const tvLinkEl = document.getElementById('tv-link');
  const metricsEl = document.getElementById('active-metrics');
  const activeSectorsEl = document.getElementById('active-sectors');
  const chartStatusEl = document.getElementById('screener-chart-status');
  const stockQuoteEl = document.getElementById('screener-stock-quote');
  const subQuoteEl = document.getElementById('screener-sub-quote');
  const subTitleEl = document.getElementById('screener-sub-title');

  const toggleSma50 = document.getElementById('toggle-sma50');
  const toggleSma150 = document.getElementById('toggle-sma150');
  const toggleSma200 = document.getElementById('toggle-sma200');
  const subPaneModeEl = document.getElementById('subpane-mode');
  const rangeBtns = Array.from(document.querySelectorAll('#range-buttons .range-btn'));

  const chartCache = new Map();
  let activeAbort = null;
  let currentBars = 126;
  let currentChartData = null;

  const overview = await fetchJson(overviewUrl);
  const allStocks = overview.stocks || [];
  const allSectors = overview.sectors || [];
  const benchmarkSymbol = overview.benchmark || '';
  const sourceId = overview.source_id;

  const state = {
    mode: overview.strong_count > 0 ? 'strong' : (overview.aligned_count > 0 ? 'aligned' : 'all'),
    sectorId: initialSector,
    query: '',
    sortBy: 'strong_pr',
    limit: PAGE_BATCH,
    filtered: [],
    selectedSymbol: initialSymbol,
  };

  const controller = createSyncChartController({
    stockCanvas: document.getElementById('screener-stock-canvas'),
    subCanvas: document.getElementById('screener-sub-canvas'),
    defaultBars: currentBars,
    onError: err => {
      chartStatusEl.textContent = err instanceof ScreenerError ? err.message : '圖表繪製失敗，請重新整理。';
    },
    onDrawFrame: ({ frame, view, activeDate, stockBar, benchmarkBar, rsValue, overlays, hasGaps }) => {
      if (stockBar) {
        const maParts = overlays
          .filter(o => o.value !== null && Number.isFinite(o.value))
          .map(o => `${o.label} ${formatPrice(o.value)}`)
          .join(' · ');
        stockQuoteEl.textContent =
          `${activeDate}  開 ${formatPrice(stockBar.open)}  高 ${formatPrice(stockBar.high)}  低 ${formatPrice(stockBar.low)}  收 ${formatPrice(stockBar.close)}` +
          (maParts ? `  (${maParts})` : '');
      } else {
        stockQuoteEl.textContent = `${activeDate}  當日無交易行情`;
      }
      const bText = benchmarkBar ? `${benchmarkSymbol} 收 ${formatPrice(benchmarkBar.close)}` : `${benchmarkSymbol} —`;
      const rsText = rsValue !== null && Number.isFinite(rsValue) ? `RS相對比 ${formatBadgeNum(rsValue, 4)}` : 'RS相對比 —';
      subQuoteEl.textContent = `${activeDate}  ${bText} · ${rsText}`;
      chartStatusEl.textContent = `${frame[0].date} – ${frame.at(-1).date}（${view.count}日）${hasGaps ? ' · 部分停牌或未上市日留空' : ''}`;
    },
  });

  function buildActiveOverlays(computedSMAs) {
    const out = [];
    if (toggleSma50.checked) out.push({ label: 'SMA50', color: '#e67e22', width: 1.5, values: computedSMAs.sma50 });
    if (toggleSma150.checked) out.push({ label: 'SMA150', color: '#2563eb', width: 1.5, values: computedSMAs.sma150 });
    if (toggleSma200.checked) out.push({ label: 'SMA200', color: '#7c3aed', width: 1.7, values: computedSMAs.sma200 });
    return out;
  }

  function renderSectorControls() {
    sectorSelect.innerHTML = '';
    const allOpt = el('option', null, `全部族群（${allStocks.length} 檔）`);
    allOpt.value = '';
    sectorSelect.appendChild(allOpt);
    for (const sec of allSectors) {
      const rankPrefix = sec.rank ? `#${sec.rank} ` : '';
      const strongTag = sec.strong_count > 0 ? ` · ★${sec.strong_count}強` : '';
      const opt = el('option', null, `${rankPrefix}${sec.name}（${sec.member_count}檔${strongTag} · 分數${sec.composite_score}）`);
      opt.value = sec.sector_id;
      sectorSelect.appendChild(opt);
    }
    sectorSelect.value = state.sectorId;

    sectorPills.innerHTML = '';
    const allPill = el('button', `sector-pill${state.sectorId === '' ? ' active' : ''}`, `全部族群 (${allStocks.length})`);
    allPill.type = 'button';
    allPill.dataset.sectorId = '';
    sectorPills.appendChild(allPill);

    for (const sec of allSectors) {
      const rankPrefix = sec.rank ? `#${sec.rank} ` : '';
      const strongTag = sec.strong_count > 0 ? ` ★${sec.strong_count}` : '';
      const pill = el('button', `sector-pill${state.sectorId === sec.sector_id ? ' active' : ''}`, `${rankPrefix}${sec.name}${strongTag} (${sec.member_count})`);
      pill.type = 'button';
      pill.dataset.sectorId = sec.sector_id;
      pill.title = `均PR ${sec.avg_pr} · 綜合分數 ${sec.composite_score} · 強勢 ${sec.strong_count} / ${sec.active_count} 檔`;
      sectorPills.appendChild(pill);
    }
  }

  function updatePresetLabels() {
    const basePool = state.sectorId
      ? allStocks.filter(s => Array.isArray(s.sector_ids) && s.sector_ids.includes(state.sectorId))
      : allStocks;
    const counts = {
      strong: basePool.filter(s => s.strong_match).length,
      rs_high: basePool.filter(s => s.rs_new_high).length,
      aligned: basePool.filter(s => s.aligned).length,
      all: basePool.length,
    };
    const labels = {
      strong: `強勢精選 (${counts.strong})`,
      rs_high: `RS創高 (${counts.rs_high})`,
      aligned: `均線多頭 (${counts.aligned})`,
      all: `全部 (${counts.all})`,
    };
    for (const btn of filterPresets.querySelectorAll('.pill-btn')) {
      const m = btn.dataset.mode;
      btn.textContent = labels[m] || m;
      btn.classList.toggle('active', m === state.mode);
    }
  }

  function renderActiveStockMeta(row) {
    if (!row) {
      titleEl.textContent = '查無符合條件的股票';
      subtitleEl.textContent = '請切換篩選模式、族群分類或清除搜尋關鍵字。';
      metricsEl.innerHTML = '';
      activeSectorsEl.innerHTML = '';
      return;
    }
    const displayName = row.name && row.name !== row.symbol ? `${row.symbol} ${row.name}` : row.symbol;
    titleEl.textContent = displayName;
    subtitleEl.textContent = `${row.exchange || market} · 收盤 ${formatBadgeNum(row.close)} · PR ${row.eff_pr ?? '—'}${row.pr === null && row.sample_pr !== null ? '（樣本PR）' : ''}`;
    tvLinkEl.href = tradingViewUrl(market, row.symbol, row.exchange);

    metricsEl.innerHTML = '';
    const badges = [
      { label: row.strong_match ? '★ 強勢入選' : '觀察追蹤', cls: row.strong_match ? 'tag-strong' : 'tag-neutral' },
      { label: row.aligned ? '均線多頭排列' : '均線未完全多頭', cls: row.aligned ? 'tag-ok' : 'tag-muted' },
      { label: row.rs_new_high ? `RS創3M新高 (${row.rs_high_date || '確認'})` : 'RS未創3M新高', cls: row.rs_new_high ? 'tag-ok' : 'tag-muted' },
      { label: `SMA50 ${formatBadgeNum(row.sma50)}`, cls: 'tag-info' },
      { label: `SMA150 ${formatBadgeNum(row.sma150)}`, cls: 'tag-info' },
      { label: `SMA200 ${formatBadgeNum(row.sma200)}`, cls: 'tag-info' },
    ];
    for (const b of badges) metricsEl.appendChild(el('span', `metric-tag ${b.cls}`, b.label));

    activeSectorsEl.innerHTML = '';
    const ids = row.sector_ids || [];
    const names = row.sector_names || [];
    for (let i = 0; i < ids.length; i++) {
      const btn = el('button', 'sector-chip-btn', names[i] || ids[i]);
      btn.type = 'button';
      btn.title = '點擊切換至該族群分類';
      btn.addEventListener('click', () => setSector(ids[i]));
      activeSectorsEl.appendChild(btn);
    }
  }

  function renderStockList() {
    stockListEl.innerHTML = '';
    const list = state.filtered;
    const shown = list.slice(0, state.limit);
    const activeIdx = list.findIndex(r => r.symbol === state.selectedSymbol);
    filteredCountEl.textContent = list.length > 0
      ? `第 ${activeIdx >= 0 ? activeIdx + 1 : 0} / ${list.length} 檔`
      : '0 檔符合';
    prevBtn.disabled = list.length === 0 || activeIdx <= 0;
    nextBtn.disabled = list.length === 0 || activeIdx >= list.length - 1;

    for (const row of shown) {
      const item = el('button', `stock-item${row.symbol === state.selectedSymbol ? ' active' : ''}`);
      item.type = 'button';
      item.setAttribute('role', 'option');
      item.setAttribute('aria-selected', row.symbol === state.selectedSymbol ? 'true' : 'false');
      item.dataset.symbol = row.symbol;

      const topRow = el('div', 'stock-item-top');
      const left = el('span', 'stock-item-title');
      left.appendChild(el('strong', null, row.symbol));
      if (row.name && row.name !== row.symbol) left.appendChild(el('span', 'stock-item-name', ` ${row.name}`));
      topRow.appendChild(left);

      const right = el('span', 'stock-item-badges');
      if (row.strong_match) right.appendChild(el('span', 'mini-badge strong', '★強'));
      if (row.rs_new_high && !row.strong_match) right.appendChild(el('span', 'mini-badge rs', 'RS↑'));
      if (row.eff_pr !== null && row.eff_pr !== undefined) right.appendChild(el('span', 'mini-badge pr', `PR ${row.eff_pr}`));
      topRow.appendChild(right);

      const subRow = el('div', 'stock-item-sub');
      const secText = (row.sector_names || []).slice(0, 2).join(' · ') || '未分類';
      subRow.appendChild(el('span', 'muted', `${secText}${row.exchange ? ` · ${row.exchange}` : ''}`));
      subRow.appendChild(el('span', 'stock-item-close', formatBadgeNum(row.close)));

      item.appendChild(topRow);
      item.appendChild(subRow);
      item.addEventListener('click', () => selectStock(row.symbol));
      stockListEl.appendChild(item);
    }

    if (list.length > shown.length) {
      listMoreWrap.hidden = false;
      showMoreBtn.textContent = `顯示更多（已顯示 ${shown.length} / ${list.length} 檔）`;
    } else {
      listMoreWrap.hidden = true;
    }
  }

  function applyFilterAndSort({ keepSelection = true } = {}) {
    updatePresetLabels();
    const filtered = filterScreenerStocks(allStocks, {
      mode: state.mode,
      sectorId: state.sectorId,
      query: state.query,
    });
    state.filtered = sortScreenerStocks(filtered, state.sortBy);
    state.limit = PAGE_BATCH;

    let targetSym = state.selectedSymbol;
    if (!keepSelection || !state.filtered.some(r => r.symbol === targetSym)) {
      targetSym = state.filtered[0]?.symbol || '';
    }
    if (targetSym && state.filtered.findIndex(r => r.symbol === targetSym) >= state.limit) {
      state.limit = state.filtered.findIndex(r => r.symbol === targetSym) + 50;
    }
    renderStockList();
    if (targetSym) selectStock(targetSym, { fromFilter: true });
    else renderActiveStockMeta(null);
  }

  async function selectStock(symbol, { scrollIntoView = false } = {}) {
    state.selectedSymbol = symbol;
    const idx = state.filtered.findIndex(r => r.symbol === symbol);
    if (idx >= state.limit) {
      state.limit = idx + 50;
    }
    renderStockList();
    if (scrollIntoView) {
      const activeEl = stockListEl.querySelector(`.stock-item[data-symbol="${CSS.escape(symbol)}"]`);
      if (activeEl) activeEl.scrollIntoView({ block: 'nearest' });
    }

    const row = allStocks.find(r => r.symbol === symbol) || null;
    renderActiveStockMeta(row);

    const cacheKey = `${sourceId}:${symbol}`;
    chartStatusEl.textContent = `載入 ${symbol} 還原日K線…`;
    if (activeAbort) activeAbort.abort();
    const abort = new AbortController();
    activeAbort = abort;

    try {
      let payload = chartCache.get(cacheKey);
      if (!payload) {
        const params = new URLSearchParams({ symbol, source_id: sourceId });
        if (benchmarkSymbol) params.set('benchmark', benchmarkSymbol);
        payload = await fetchJson(`${chartBaseUrl}?${params.toString()}`, abort.signal);
        if (chartCache.size >= 40) {
          const oldest = chartCache.keys().next().value;
          chartCache.delete(oldest);
        }
        chartCache.set(cacheKey, payload);
      }
      if (state.selectedSymbol !== symbol) return;
      if (payload.stock_meta && (!row || !row.name)) renderActiveStockMeta(payload.stock_meta);

      const sessions = payload.sessions;
      const stock = alignSeries(sessions, payload.stock.candles);
      const benchmark = alignSeries(sessions, payload.benchmark.candles);
      const smas = {
        sma50: computeSMA(stock, 50),
        sma150: computeSMA(stock, 150),
        sma200: computeSMA(stock, 200),
      };
      const rsLine = computeRSLine(stock, benchmark);
      const hasGaps =
        (payload.coverage?.stock_missing_sessions?.length || 0) +
        (payload.coverage?.benchmark_missing_sessions?.length || 0) > 0;
      currentChartData = { sessions, stock, benchmark, smas, rsLine, hasGaps };
      controller.setSeries({
        sessions,
        stock,
        benchmark,
        overlays: buildActiveOverlays(smas),
        rsLine,
        subMode: subPaneModeEl.value,
        hasGaps,
        preserveBars: currentBars,
      });
    } catch (err) {
      if (err?.name === 'AbortError') return;
      chartStatusEl.textContent = err instanceof ScreenerError ? err.message : '無法取得該檔 K線資料。';
    }
  }

  function stepStock(delta) {
    const list = state.filtered;
    if (list.length === 0) return;
    const cur = list.findIndex(r => r.symbol === state.selectedSymbol);
    const next = cur < 0 ? 0 : Math.max(0, Math.min(list.length - 1, cur + delta));
    if (next !== cur || cur < 0) selectStock(list[next].symbol, { scrollIntoView: true });
  }

  function setSector(sectorId) {
    state.sectorId = sectorId || '';
    // When clicking into a specific sector that has 0 strong_match, automatically show aligned/all so it's never blank!
    if (state.sectorId && state.mode === 'strong') {
      const hasStrong = allStocks.some(s => s.strong_match && s.sector_ids?.includes(state.sectorId));
      if (!hasStrong) state.mode = 'all';
    }
    renderSectorControls();
    applyFilterAndSort({ keepSelection: false });
  }

  sectorSelect.addEventListener('change', () => setSector(sectorSelect.value));
  sectorPills.addEventListener('click', event => {
    const btn = event.target.closest('.sector-pill');
    if (btn) setSector(btn.dataset.sectorId || '');
  });
  filterPresets.addEventListener('click', event => {
    const btn = event.target.closest('.pill-btn');
    if (!btn) return;
    state.mode = btn.dataset.mode;
    applyFilterAndSort({ keepSelection: true });
  });
  searchInput.addEventListener('input', () => {
    state.query = searchInput.value;
    applyFilterAndSort({ keepSelection: true });
  });
  sortSelect.addEventListener('change', () => {
    state.sortBy = sortSelect.value;
    applyFilterAndSort({ keepSelection: true });
  });
  showMoreBtn.addEventListener('click', () => {
    state.limit += PAGE_BATCH;
    renderStockList();
  });
  prevBtn.addEventListener('click', () => stepStock(-1));
  nextBtn.addEventListener('click', () => stepStock(1));

  for (const checkbox of [toggleSma50, toggleSma150, toggleSma200]) {
    checkbox.addEventListener('change', () => {
      if (currentChartData) controller.updateOptions({ overlays: buildActiveOverlays(currentChartData.smas) });
    });
  }
  subPaneModeEl.addEventListener('change', () => {
    const mode = subPaneModeEl.value;
    subTitleEl.firstChild.textContent =
      mode === 'rs'
        ? 'RS Line 相對強度（個股 ÷ 大盤基準） '
        : mode === 'benchmark'
        ? `大盤基準 K線（${benchmarkSymbol}） `
        : `大盤基準 (${benchmarkSymbol}) ＋ RS 相對強度線 `;
    controller.updateOptions({ subMode: mode });
  });
  for (const btn of rangeBtns) {
    btn.addEventListener('click', () => {
      currentBars = Number(btn.dataset.bars) || 126;
      for (const b of rangeBtns) b.classList.toggle('active', b === btn);
      controller.setBars(currentBars);
    });
  }
  document.getElementById('screener-zoom-in').addEventListener('click', () => controller.zoomIn());
  document.getElementById('screener-zoom-out').addEventListener('click', () => controller.zoomOut());
  document.getElementById('screener-reset').addEventListener('click', () => controller.reset(currentBars));

  document.addEventListener('keydown', event => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const tag = event.target?.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
    if (event.key === 'ArrowDown' || event.key === 'j' || event.key === 'J') {
      event.preventDefault();
      stepStock(1);
    } else if (event.key === 'ArrowUp' || event.key === 'k' || event.key === 'K') {
      event.preventDefault();
      stepStock(-1);
    }
  });

  renderSectorControls();
  applyFilterAndSort({ keepSelection: Boolean(initialSymbol) });
}

if (app) {
  initializeScreener().catch(err => {
    const status = document.getElementById('screener-chart-status');
    const title = document.getElementById('active-stock-title');
    const msg = err instanceof ScreenerError ? err.message : '初始化看盤介面失敗，請重新整理。';
    if (status) status.textContent = msg;
    if (title) title.textContent = msg;
  });
}
