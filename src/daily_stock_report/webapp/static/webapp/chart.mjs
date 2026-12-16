import { alignSeries, formatPrice } from './chart-model.mjs?v=20261216b';
import { createSyncChartController } from './chart-renderer.mjs?v=20261216b';

const root = document.getElementById('sync-chart');
const status = document.getElementById('chart-status');
const stockQuote = document.getElementById('stock-quote');
const benchmarkQuote = document.getElementById('benchmark-quote');

class ChartUserError extends Error {}

function showError(error) {
  if (!status) return;
  status.textContent = error instanceof ChartUserError
    ? error.message
    : '圖表暫時無法顯示，請重新登入或整理頁面確認資料。';
}

function formatQuote(date, bar) {
  return bar
    ? bar.open === null ? `${date}　收 ${formatPrice(bar.close)}（僅收盤）` : `${date}　開 ${formatPrice(bar.open)}　高 ${formatPrice(bar.high)}　低 ${formatPrice(bar.low)}　收 ${formatPrice(bar.close)}`
    : `${date}　該日沒有可繪製行情`;
}

async function initialize() {
  const url = new URL(root.dataset.apiUrl, window.location.origin);
  if (url.origin !== window.location.origin) throw new ChartUserError('圖表來源必須在同一網站。');
  const response = await fetch(url, { credentials: 'same-origin', headers: { Accept: 'application/json' } });
  if (response.status === 409) throw new ChartUserError('資料已更新，請重新整理圖表。');
  if (response.redirected || !response.headers.get('content-type')?.includes('application/json')) {
    throw new ChartUserError('請重新登入後查看圖表。');
  }
  if (!response.ok) throw new ChartUserError('目前資料尚未就緒，無法顯示圖表。');
  const payload = await response.json();
  if (payload.chart_version !== '1') throw new ChartUserError('圖表資料版本不支援。');

  const sessions = payload.sessions;
  const stock = alignSeries(sessions, payload.stock.candles);
  const benchmark = alignSeries(sessions, payload.benchmark.candles);
  const hasGaps =
    payload.coverage.stock_missing_sessions.length + payload.coverage.benchmark_missing_sessions.length > 0;

  const controller = createSyncChartController({
    stockCanvas: document.getElementById('stock-canvas'),
    subCanvas: document.getElementById('benchmark-canvas'),
    defaultBars: 80,
    onError: showError,
    onDrawFrame: ({ frame, view, activeDate, stockBar, benchmarkBar, hasGaps: gaps }) => {
      stockQuote.textContent = formatQuote(activeDate, stockBar);
      benchmarkQuote.textContent = formatQuote(activeDate, benchmarkBar);
      status.textContent = `${frame[0].date} – ${frame.at(-1).date} · ${view.count}個交易日${gaps ? ' · 部分行情缺漏，已留空' : ''}`;
    },
  });

  controller.setSeries({ sessions, stock, benchmark, subMode: 'benchmark', hasGaps });

  document.getElementById('chart-zoom-in').addEventListener('click', () => controller.zoomIn());
  document.getElementById('chart-zoom-out').addEventListener('click', () => controller.zoomOut());
  document.getElementById('chart-reset').addEventListener('click', () => controller.reset(80));
}

if (root) initialize().catch(showError);
