/* Shared interactive synchronized two-pane Canvas renderer (CSP-strict, zero inline styling). */
import { makeViewport, pan, zoom, indexAt, visibleEntries, formatPrice } from './chart-model.mjs';

const DEFAULT_MARGIN = { left: 68, right: 18, top: 12, bottom: 28 };

function canvasGeometry(canvas) {
  if (!canvas) return {width:0,height:0,plotWidth:1,plotHeight:1};
  const box = canvas.getBoundingClientRect();
  return {
    width: box.width,
    height: box.height,
    plotWidth: Math.max(1, box.width - DEFAULT_MARGIN.left - DEFAULT_MARGIN.right),
    plotHeight: Math.max(1, box.height - DEFAULT_MARGIN.top - DEFAULT_MARGIN.bottom),
  };
}

function pointerRatio(canvas, event) {
  const box = canvas.getBoundingClientRect();
  const g = canvasGeometry(canvas);
  return Math.max(0, Math.min(1, (event.clientX - box.left - DEFAULT_MARGIN.left) / g.plotWidth));
}

function prepareContext(canvas, onError) {
  const g = canvasGeometry(canvas);
  if (g.width < 1 || g.height < 1) return null;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = Math.round(g.width * dpr);
  canvas.height = Math.round(g.height * dpr);
  const ctx = canvas.getContext('2d');
  if (!ctx) {
    if (onError) onError(new Error('瀏覽器無法建立 Canvas 圖表。'));
    return null;
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, g.width, g.height);
  ctx.fillStyle = '#111c28';
  ctx.fillRect(0, 0, g.width, g.height);
  ctx.font = '11px system-ui, -apple-system, sans-serif';
  return { ctx, g };
}

function drawGridAndYLabels(ctx, g, low, high, fmt = formatPrice) {
  const yOf = val => DEFAULT_MARGIN.top + ((high - val) / (high - low)) * g.plotHeight;
  ctx.lineWidth = 1;
  for (let tick = 0; tick <= 4; tick++) {
    const val = low + ((high - low) * tick) / 4;
    const py = yOf(val);
    ctx.strokeStyle = '#263746';
    ctx.beginPath();
    ctx.moveTo(DEFAULT_MARGIN.left, py);
    ctx.lineTo(g.width - DEFAULT_MARGIN.right, py);
    ctx.stroke();
    ctx.fillStyle = '#8fa5b8';
    ctx.textAlign = 'right';
    ctx.fillText(fmt(val), DEFAULT_MARGIN.left - 8, py + 4);
  }
  return yOf;
}

function drawXLabelsAndCrosshair(ctx, g, frame, view, xOf, hover) {
  ctx.fillStyle = '#8fa5b8';
  const count = view.count;
  for (const offset of new Set([0, Math.floor((count - 1) / 2), count - 1])) {
    if (!frame[offset]) continue;
    ctx.textAlign = offset === 0 ? 'left' : offset === count - 1 ? 'right' : 'center';
    const px = offset === 0 ? DEFAULT_MARGIN.left : offset === count - 1 ? g.width - DEFAULT_MARGIN.right : xOf(view.first + offset);
    ctx.fillText(frame[offset].date, px, g.height - 8);
  }
  if (hover !== null && hover >= view.first && hover < view.first + view.count) {
    ctx.strokeStyle = '#adc4d8';
    ctx.lineWidth = 1;
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(xOf(hover), DEFAULT_MARGIN.top);
    ctx.lineTo(xOf(hover), DEFAULT_MARGIN.top + g.plotHeight);
    ctx.stroke();
    ctx.setLineDash([]);
  }
}

function drawCandles(ctx, frame, key, xOf, yOf, step, { upColor, downColor }) {
  const width = Math.max(0.6, Math.min(step * 0.65, 12));
  ctx.lineWidth = 1;
  for (const entry of frame) {
    const bar = entry[key];
    if (!bar) continue;
    ctx.fillStyle = ctx.strokeStyle = bar.close >= bar.open ? upColor : downColor;
    const px = xOf(entry.index);
    ctx.beginPath();
    ctx.moveTo(px, yOf(bar.high));
    ctx.lineTo(px, yOf(bar.low));
    ctx.stroke();
    ctx.fillRect(px - width / 2, Math.min(yOf(bar.open), yOf(bar.close)), width, Math.max(1, Math.abs(yOf(bar.open) - yOf(bar.close))));
  }
}

function drawPolyline(ctx, frame, values, xOf, yOf, color, lineWidth = 1.6) {
  ctx.save();
  ctx.strokeStyle = color;
  ctx.lineWidth = lineWidth;
  let drawing = false;
  ctx.beginPath();
  for (const entry of frame) {
    const v = values[entry.index];
    if (v === null || !Number.isFinite(v)) {
      if (drawing) {
        ctx.stroke();
        ctx.beginPath();
        drawing = false;
      }
      continue;
    }
    const px = xOf(entry.index);
    const py = yOf(v);
    if (!drawing) {
      ctx.moveTo(px, py);
      drawing = true;
    } else {
      ctx.lineTo(px, py);
    }
  }
  if (drawing) ctx.stroke();
  ctx.restore();
}

function paddedBounds(vals) {
  let low = Math.min(...vals);
  let high = Math.max(...vals);
  const padding = high > low ? (high - low) * 0.06 : high * 0.01 || 1;
  low -= Math.min(padding, low * 0.1);
  high += padding;
  if (high <= low) high = low + 1;
  return { low, high };
}

export function createSyncChartController({
  stockCanvas,
  subCanvas,
  defaultBars = 80,
  onDrawFrame = null,
  onError = null,
}) {
  let state = null; // { sessions, stock, benchmark, overlays, rsLine, subMode, hasGaps }
  let view = null;
  let hover = null;
  let drag = null;
  let scheduled = false;

  function schedule() {
    if (scheduled || !state || !view) return;
    scheduled = true;
    requestAnimationFrame(() => {
      scheduled = false;
      try {
        draw();
      } catch (err) {
        if (onError) onError(err);
      }
    });
  }

  function drawStockPane(frame) {
    const surface = prepareContext(stockCanvas, onError);
    if (!surface) return;
    const { ctx, g } = surface;
    const step = g.plotWidth / view.count;
    const xOf = index => DEFAULT_MARGIN.left + (index - view.first + 0.5) * step;

    const allPrices = [];
    for (const entry of frame) {
      const bar = entry.stock;
      if (bar) allPrices.push(bar.low, bar.high);
      for (const ov of state.overlays) {
        const val = ov.values[entry.index];
        if (val !== null && Number.isFinite(val)) allPrices.push(val);
      }
    }
    if (allPrices.length === 0) {
      ctx.fillStyle = '#a3b5c4';
      ctx.textAlign = 'center';
      ctx.fillText('此範圍沒有可繪製行情', g.width / 2, g.height / 2);
      return;
    }
    const { low, high } = paddedBounds(allPrices);
    const yOf = drawGridAndYLabels(ctx, g, low, high, formatPrice);
    drawCandles(ctx, frame, 'stock', xOf, yOf, step, { upColor: '#c34b4b', downColor: '#17765a' });
    for (const ov of state.overlays) {
      drawPolyline(ctx, frame, ov.values, xOf, yOf, ov.color, ov.width || 1.6);
    }
    drawXLabelsAndCrosshair(ctx, g, frame, view, xOf, hover);
  }

  function drawSubPane(frame) {
    const surface = prepareContext(subCanvas, onError);
    if (!surface) return;
    const { ctx, g } = surface;
    const step = g.plotWidth / view.count;
    const xOf = index => DEFAULT_MARGIN.left + (index - view.first + 0.5) * step;
    const mode = state.subMode || 'benchmark';

    const benchBars = frame.map(r => r.benchmark).filter(Boolean);
    const rsVals = state.rsLine ? frame.map(r => state.rsLine[r.index]).filter(v => v !== null && Number.isFinite(v)) : [];

    const hasBench = mode !== 'rs' && benchBars.length > 0;
    const hasRs = mode !== 'benchmark' && rsVals.length > 0;

    if (!hasBench && !hasRs) {
      ctx.fillStyle = '#a3b5c4';
      ctx.textAlign = 'center';
      ctx.fillText('此範圍沒有可繪製副圖資料', g.width / 2, g.height / 2);
      return;
    }

    if (mode === 'benchmark' && hasBench) {
      const { low, high } = paddedBounds(benchBars.flatMap(b => [b.low, b.high]));
      const yOf = drawGridAndYLabels(ctx, g, low, high, formatPrice);
      drawCandles(ctx, frame, 'benchmark', xOf, yOf, step, { upColor: '#c34b4b', downColor: '#17765a' });
    } else if (mode === 'rs' && hasRs) {
      const { low, high } = paddedBounds(rsVals);
      const yOf = drawGridAndYLabels(ctx, g, low, high, v => formatPrice(v));
      drawPolyline(ctx, frame, state.rsLine, xOf, yOf, '#0f766e', 2.0);
    } else if (hasBench || hasRs) {
      // RS + muted benchmark overlay in same pane (distinct independent Y scales, clearly labeled)
      if (hasBench) {
        const bBounds = paddedBounds(benchBars.flatMap(b => [b.low, b.high]));
        const yBench = val => DEFAULT_MARGIN.top + ((bBounds.high - val) / (bBounds.high - bBounds.low)) * g.plotHeight;
        drawCandles(ctx, frame, 'benchmark', xOf, yBench, step, { upColor: '#d99b9b', downColor: '#8ebdae' });
      }
      if (hasRs) {
        const rBounds = paddedBounds(rsVals);
        const yRs = drawGridAndYLabels(ctx, g, rBounds.low, rBounds.high, v => formatPrice(v));
        drawPolyline(ctx, frame, state.rsLine, xOf, yRs, '#0f766e', 2.2);
      } else if (hasBench) {
        const bBounds = paddedBounds(benchBars.flatMap(b => [b.low, b.high]));
        drawGridAndYLabels(ctx, g, bBounds.low, bBounds.high, formatPrice);
      }
    }
    drawXLabelsAndCrosshair(ctx, g, frame, view, xOf, hover);
  }

  function draw() {
    if (!state || !view) return;
    const frame = visibleEntries(state.sessions, state.stock, state.benchmark, view);
    drawStockPane(frame);
    if (state.showSubPane !== false) drawSubPane(frame);
    const activeIndex = hover !== null && hover >= view.first && hover < view.first + view.count ? hover : view.first + view.count - 1;
    if (onDrawFrame) {
      onDrawFrame({
        frame,
        view,
        activeIndex,
        activeDate: state.sessions[activeIndex],
        stockBar: state.stock[activeIndex],
        benchmarkBar: state.benchmark[activeIndex],
        rsValue: state.rsLine ? state.rsLine[activeIndex] : null,
        overlays: state.overlays.map(ov => ({ label: ov.label, color: ov.color, value: ov.values[activeIndex] })),
        hasGaps: state.hasGaps,
      });
    }
  }

  const canvases = [stockCanvas, subCanvas].filter(Boolean);
  const cleanupListeners = [];

  for (const canvas of canvases) {
    const onWheel = event => {
      if (!view || event.ctrlKey || event.metaKey || event.deltaY === 0) return;
      event.preventDefault();
      view = zoom(view, event.deltaY < 0 ? 0.8 : 1.25, pointerRatio(canvas, event));
      schedule();
    };
    const onDown = event => {
      if (!view || event.button !== 0) return;
      drag = { id: event.pointerId, x: event.clientX, view };
      canvas.setPointerCapture(event.pointerId);
    };
    const onMove = event => {
      if (!view) return;
      if (drag?.id === event.pointerId) {
        const delta = Math.round((event.clientX - drag.x) / (canvasGeometry(canvas).plotWidth / drag.view.count));
        view = pan(drag.view, -delta);
      }
      hover = indexAt(view, pointerRatio(canvas, event));
      schedule();
    };
    const onUp = event => {
      if (drag?.id === event.pointerId) drag = null;
      if (canvas.hasPointerCapture(event.pointerId)) canvas.releasePointerCapture(event.pointerId);
    };
    const onLeave = () => {
      if (!drag) {
        hover = null;
        schedule();
      }
    };
    const onKey = event => {
      if (!view || !state || event.ctrlKey || event.metaKey) return;
      if (event.key === 'ArrowLeft') view = pan(view, -Math.max(1, Math.round(view.count / 10)));
      else if (event.key === 'ArrowRight') view = pan(view, Math.max(1, Math.round(view.count / 10)));
      else if (event.key === '+' || event.key === '=') view = zoom(view, 0.8);
      else if (event.key === '-') view = zoom(view, 1.25);
      else if (event.key === 'Home') view = makeViewport(state.sessions.length, defaultBars);
      else return;
      event.preventDefault();
      hover = null;
      schedule();
    };

    canvas.addEventListener('wheel', onWheel, { passive: false });
    canvas.addEventListener('pointerdown', onDown);
    canvas.addEventListener('pointermove', onMove);
    canvas.addEventListener('pointerup', onUp);
    canvas.addEventListener('pointercancel', onUp);
    canvas.addEventListener('pointerleave', onLeave);
    canvas.addEventListener('keydown', onKey);
    cleanupListeners.push(() => {
      canvas.removeEventListener('wheel', onWheel);
      canvas.removeEventListener('pointerdown', onDown);
      canvas.removeEventListener('pointermove', onMove);
      canvas.removeEventListener('pointerup', onUp);
      canvas.removeEventListener('pointercancel', onUp);
      canvas.removeEventListener('pointerleave', onLeave);
      canvas.removeEventListener('keydown', onKey);
    });
  }

  let observer = null;
  if (typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(schedule);
    for (const c of canvases) observer.observe(c);
  } else {
    window.addEventListener('resize', schedule);
  }

  return {
    setSeries({ sessions, stock, benchmark, overlays = [], rsLine = null, subMode = 'benchmark', hasGaps = false, preserveBars = null, showSubPane = true }) {
      const targetBars = preserveBars ?? (view ? view.count : defaultBars);
      state = { sessions, stock, benchmark, overlays, rsLine, subMode, hasGaps, showSubPane };
      view = makeViewport(sessions.length, Math.min(sessions.length, Math.max(10, targetBars)));
      hover = null;
      drag = null;
      schedule();
    },
    clear(message = '選擇標的以查看走勢') {
      state = null; view = null; hover = null; drag = null;
      for (const canvas of canvases) {
        const surface = prepareContext(canvas, onError);
        if (!surface) continue;
        surface.ctx.fillStyle = '#a3b5c4';
        surface.ctx.textAlign = 'center';
        surface.ctx.fillText(message, surface.g.width / 2, surface.g.height / 2);
      }
    },
    updateOptions({ overlays, subMode, showSubPane }) {
      if (!state) return;
      if (overlays !== undefined) state = { ...state, overlays };
      if (subMode !== undefined) state = { ...state, subMode };
      if (showSubPane !== undefined) state = { ...state, showSubPane };
      schedule();
    },
    setBars(bars) {
      if (!state) return;
      view = makeViewport(state.sessions.length, Math.min(state.sessions.length, Math.max(10, bars)));
      hover = null;
      schedule();
    },
    zoomIn() {
      if (!view) return;
      view = zoom(view, 0.8);
      hover = null;
      schedule();
    },
    zoomOut() {
      if (!view) return;
      view = zoom(view, 1.25);
      hover = null;
      schedule();
    },
    reset(bars = defaultBars) {
      if (!state) return;
      view = makeViewport(state.sessions.length, Math.min(state.sessions.length, bars));
      hover = null;
      schedule();
    },
    destroy() {
      for (const fn of cleanupListeners) fn();
      if (observer) observer.disconnect();
      else window.removeEventListener('resize', schedule);
    },
  };
}
