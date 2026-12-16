/* Shared interactive synchronized two-pane Canvas renderer (CSP-strict, zero inline styling). */
import { makeViewport, pan, zoom, indexAt, visibleEntries, formatPrice, formatVolume } from './chart-model.mjs?v=20261216b';

function chartMargins(width) {
  if (width > 0 && width < 520) return { left: 48, right: 8, top: 10, bottom: 22 };
  return { left: 58, right: 14, top: 12, bottom: 26 };
}

function formatAxisTick(value) {
  if (!Number.isFinite(value)) return '';
  const abs = Math.abs(value);
  if (abs >= 10000) return value.toLocaleString('zh-TW', { maximumFractionDigits: 0 });
  if (abs >= 100) return value.toLocaleString('zh-TW', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  if (abs >= 1) return value.toLocaleString('zh-TW', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  if (abs >= 0.01) return value.toLocaleString('zh-TW', { maximumFractionDigits: 4 });
  if (abs >= 0.0001) return Number(value.toPrecision(3)).toString();
  return formatPrice(value);
}

function canvasGeometry(canvas) {
  if (!canvas) return { width: 0, height: 0, plotWidth: 1, plotHeight: 1, margin: chartMargins(0) };
  const box = canvas.getBoundingClientRect();
  const margin = chartMargins(box.width);
  return {
    width: box.width,
    height: box.height,
    margin,
    plotWidth: Math.max(1, box.width - margin.left - margin.right),
    plotHeight: Math.max(1, box.height - margin.top - margin.bottom),
  };
}

function pointerRatio(canvas, event) {
  const box = canvas.getBoundingClientRect();
  const g = canvasGeometry(canvas);
  return Math.max(0, Math.min(1, (event.clientX - box.left - g.margin.left) / g.plotWidth));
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
  ctx.font = g.width < 520 ? '10px system-ui, -apple-system, sans-serif' : '11px system-ui, -apple-system, sans-serif';
  return { ctx, g };
}

function drawGridAndYLabels(ctx, g, low, high, fmt = formatAxisTick, { scaleMode = 'linear', top = g.margin.top, height = g.plotHeight, ticks = 4 } = {}) {
  const m = g.margin;
  const useLog = scaleMode === 'log' && low > 0 && high > 0;
  const lLow = useLog ? Math.log10(low) : low;
  const lHigh = useLog ? Math.log10(high) : high;
  const span = lHigh - lLow || 1;
  const yOf = val => {
    const v = useLog ? Math.log10(Math.max(val, 1e-9)) : val;
    return top + ((lHigh - v) / span) * height;
  };
  ctx.lineWidth = 1;
  for (let tick = 0; tick <= ticks; tick++) {
    const val = useLog ? 10 ** (lLow + (span * tick) / ticks) : low + ((high - low) * tick) / ticks;
    const py = yOf(val);
    ctx.strokeStyle = '#263746';
    ctx.beginPath();
    ctx.moveTo(m.left, py);
    ctx.lineTo(g.width - m.right, py);
    ctx.stroke();
    ctx.fillStyle = '#8fa5b8';
    ctx.textAlign = 'right';
    ctx.fillText(fmt(val), m.left - 5, py + 3.5);
  }
  return yOf;
}

function drawVolumeZone(ctx, g, frame, key, volSma, xOf, step, top, height) {
  const m = g.margin;
  const vols = frame.map(e => e[key]?.volume).filter(v => typeof v === 'number' && Number.isFinite(v) && v >= 0);
  if (!vols.length) return;
  const maxVol = Math.max(...vols, 1) * 1.08;
  const bottom = top + height;
  const yVol = v => bottom - (Math.max(0, v) / maxVol) * height;
  ctx.strokeStyle = '#1f3142';
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(m.left, top - 2);
  ctx.lineTo(g.width - m.right, top - 2);
  ctx.stroke();
  // Place peak volume inside the volume pane top-left so narrow screens preserve candle width.
  ctx.fillStyle = '#8fa5b8';
  ctx.textAlign = 'left';
  ctx.fillText(`量 ${formatVolume(maxVol / 1.08)}`, m.left + 4, top + 10);
  const width = Math.max(0.8, Math.min(step * 0.65, 12));
  ctx.save();
  ctx.globalAlpha = 0.58;
  for (const entry of frame) {
    const bar = entry[key];
    if (!bar || typeof bar.volume !== 'number' || !Number.isFinite(bar.volume)) continue;
    ctx.fillStyle = bar.open === null ? '#9eb2c7' : bar.close >= bar.open ? '#c34b4b' : '#17765a';
    const px = xOf(entry.index);
    const py = yVol(bar.volume);
    ctx.fillRect(px - width / 2, py, width, Math.max(1, bottom - py));
  }
  ctx.restore();
  if (volSma) {
    drawPolyline(ctx, frame, volSma, xOf, yVol, '#f59e0b', 1.3);
  }
}

function drawXLabelsAndCrosshair(ctx, g, frame, view, xOf, hover) {
  const m = g.margin;
  ctx.fillStyle = '#8fa5b8';
  const count = view.count;
  for (const offset of new Set([0, Math.floor((count - 1) / 2), count - 1])) {
    if (!frame[offset]) continue;
    ctx.textAlign = offset === 0 ? 'left' : offset === count - 1 ? 'right' : 'center';
    const px = offset === 0 ? m.left : offset === count - 1 ? g.width - m.right : xOf(view.first + offset);
    ctx.fillText(frame[offset].date, px, g.height - 7);
  }
  if (hover !== null && hover >= view.first && hover < view.first + view.count) {
    ctx.strokeStyle = '#adc4d8';
    ctx.lineWidth = 1;
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(xOf(hover), m.top);
    ctx.lineTo(xOf(hover), m.top + g.plotHeight);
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
    const px = xOf(entry.index);
    if (bar.open === null) {
      ctx.fillStyle = '#9eb2c7';
      ctx.fillRect(px - 1.5, yOf(bar.close) - 1.5, 3, 3);
      continue;
    }
    ctx.fillStyle = ctx.strokeStyle = bar.close >= bar.open ? upColor : downColor;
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

function paddedBounds(vals, scaleMode = 'linear') {
  if (scaleMode === 'log') {
    const pos = vals.filter(v => v > 0);
    if (pos.length) {
      const lLow = Math.log10(Math.min(...pos));
      const lHigh = Math.log10(Math.max(...pos));
      const pad = lHigh > lLow ? (lHigh - lLow) * 0.06 : 0.02;
      return { low: 10 ** (lLow - pad), high: 10 ** (lHigh + pad) };
    }
  }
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
  let touchPanLock = false;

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
    const xOf = index => g.margin.left + (index - view.first + 0.5) * step;

    const allPrices = [];
    for (const entry of frame) {
      const bar = entry.stock;
      if (bar) allPrices.push(bar.low ?? bar.close, bar.high ?? bar.close);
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
    const scaleMode = state.scaleMode || 'linear';
    const hasVol = state.showVolume !== false && frame.some(e => typeof e.stock?.volume === 'number' && e.stock.volume > 0);
    const priceHeight = hasVol ? g.plotHeight * 0.74 : g.plotHeight;
    const { low, high } = paddedBounds(allPrices, scaleMode);
    const yOf = drawGridAndYLabels(ctx, g, low, high, formatAxisTick, { scaleMode, top: g.margin.top, height: priceHeight, ticks: hasVol ? 3 : 4 });
    drawCandles(ctx, frame, 'stock', xOf, yOf, step, { upColor: '#c34b4b', downColor: '#17765a' });
    for (const ov of state.overlays) {
      drawPolyline(ctx, frame, ov.values, xOf, yOf, ov.color, ov.width || 1.6);
    }
    if (hasVol) {
      drawVolumeZone(ctx, g, frame, 'stock', state.volumeSma, xOf, step, g.margin.top + g.plotHeight * 0.77, g.plotHeight * 0.23);
    }
    drawXLabelsAndCrosshair(ctx, g, frame, view, xOf, hover);
  }

  function drawSubPane(frame) {
    const surface = prepareContext(subCanvas, onError);
    if (!surface) return;
    const { ctx, g } = surface;
    const step = g.plotWidth / view.count;
    const xOf = index => g.margin.left + (index - view.first + 0.5) * step;
    const mode = state.subMode || 'benchmark';
    const scaleMode = state.scaleMode || 'linear';

    if (mode === 'volume') {
      const vols = frame.map(r => r.stock?.volume).filter(v => typeof v === 'number' && Number.isFinite(v) && v >= 0);
      if (!vols.length) {
        ctx.fillStyle = '#a3b5c4';
        ctx.textAlign = 'center';
        ctx.fillText('此範圍沒有可繪製成交量資料', g.width / 2, g.height / 2);
        return;
      }
      const maxVol = Math.max(...vols, 1) * 1.08;
      const yVol = drawGridAndYLabels(ctx, g, 0, maxVol, formatVolume, { scaleMode: 'linear', top: g.margin.top, height: g.plotHeight, ticks: 4 });
      const bottom = g.margin.top + g.plotHeight;
      const width = Math.max(0.8, Math.min(step * 0.65, 12));
      ctx.save();
      ctx.globalAlpha = 0.72;
      for (const entry of frame) {
        const bar = entry.stock;
        if (!bar || typeof bar.volume !== 'number' || !Number.isFinite(bar.volume)) continue;
        ctx.fillStyle = bar.open === null ? '#9eb2c7' : bar.close >= bar.open ? '#c34b4b' : '#17765a';
        const px = xOf(entry.index);
        const py = yVol(bar.volume);
        ctx.fillRect(px - width / 2, py, width, Math.max(1, bottom - py));
      }
      ctx.restore();
      if (state.volumeSma) drawPolyline(ctx, frame, state.volumeSma, xOf, yVol, '#f59e0b', 1.6);
      drawXLabelsAndCrosshair(ctx, g, frame, view, xOf, hover);
      return;
    }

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
      const hasVol = state.showVolume !== false && frame.some(e => typeof e.benchmark?.volume === 'number' && e.benchmark.volume > 0);
      const priceHeight = hasVol ? g.plotHeight * 0.74 : g.plotHeight;
      const { low, high } = paddedBounds(benchBars.flatMap(b => [b.low ?? b.close, b.high ?? b.close]), scaleMode);
      const yOf = drawGridAndYLabels(ctx, g, low, high, formatAxisTick, { scaleMode, top: g.margin.top, height: priceHeight, ticks: hasVol ? 3 : 4 });
      drawCandles(ctx, frame, 'benchmark', xOf, yOf, step, { upColor: '#c34b4b', downColor: '#17765a' });
      if (hasVol) {
        drawVolumeZone(ctx, g, frame, 'benchmark', state.benchVolumeSma, xOf, step, g.margin.top + g.plotHeight * 0.77, g.plotHeight * 0.23);
      }
    } else if (mode === 'rs' && hasRs) {
      const { low, high } = paddedBounds(rsVals, scaleMode);
      const yOf = drawGridAndYLabels(ctx, g, low, high, formatAxisTick, { scaleMode });
      drawPolyline(ctx, frame, state.rsLine, xOf, yOf, '#0f766e', 2.0);
    } else if (hasBench || hasRs) {
      // RS + muted benchmark overlay in same pane (distinct independent Y scales, clearly labeled)
      if (hasBench) {
        const bBounds = paddedBounds(benchBars.flatMap(b => [b.low ?? b.close, b.high ?? b.close]), scaleMode);
        const useLog = scaleMode === 'log' && bBounds.low > 0 && bBounds.high > 0;
        const lLow = useLog ? Math.log10(bBounds.low) : bBounds.low;
        const lHigh = useLog ? Math.log10(bBounds.high) : bBounds.high;
        const yBench = val => g.margin.top + ((lHigh - (useLog ? Math.log10(Math.max(val, 1e-9)) : val)) / (lHigh - lLow)) * g.plotHeight;
        drawCandles(ctx, frame, 'benchmark', xOf, yBench, step, { upColor: '#d99b9b', downColor: '#8ebdae' });
      }
      if (hasRs) {
        const rBounds = paddedBounds(rsVals, scaleMode);
        const yRs = drawGridAndYLabels(ctx, g, rBounds.low, rBounds.high, formatAxisTick, { scaleMode });
        drawPolyline(ctx, frame, state.rsLine, xOf, yRs, '#0f766e', 2.2);
      } else if (hasBench) {
        const bBounds = paddedBounds(benchBars.flatMap(b => [b.low ?? b.close, b.high ?? b.close]), scaleMode);
        drawGridAndYLabels(ctx, g, bBounds.low, bBounds.high, formatAxisTick, { scaleMode });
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
        volumeSmaValue: state.volumeSma ? state.volumeSma[activeIndex] : null,
        benchVolumeSmaValue: state.benchVolumeSma ? state.benchVolumeSma[activeIndex] : null,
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
      if (!view || (event.button !== undefined && event.button !== 0)) return;
      const isTouch = event.pointerType === 'touch';
      const id = event.pointerId ?? 'mouse';
      drag = {
        id,
        x: event.clientX ?? 0,
        y: event.clientY ?? 0,
        view,
        isTouch,
        activePan: !isTouch || touchPanLock,
        moved: false,
      };
      if (drag.activePan && canvas.setPointerCapture && event.pointerId !== undefined) {
        canvas.setPointerCapture(event.pointerId);
      }
    };
    const onMove = event => {
      if (!view) return;
      const id = event.pointerId ?? 'mouse';
      if (drag?.id === id) {
        if (drag.isTouch && !drag.activePan) {
          const dx = (event.clientX ?? 0) - drag.x;
          const dy = (event.clientY ?? 0) - drag.y;
          if (Math.hypot(dx, dy) < 8) return;
          drag.moved = true;
          if (Math.abs(dy) >= Math.abs(dx)) {
            drag = null;
            return;
          }
          if (Math.abs(dx) > 10 && Math.abs(dx) > Math.abs(dy) * 1.4) {
            drag.activePan = true;
            if (canvas.setPointerCapture && event.pointerId !== undefined) {
              canvas.setPointerCapture(event.pointerId);
            }
          } else {
            return;
          }
        }
        if (drag?.activePan) {
          drag.moved = true;
          const delta = Math.round(((event.clientX ?? 0) - drag.x) / (canvasGeometry(canvas).plotWidth / drag.view.count));
          view = pan(drag.view, -delta);
          hover = indexAt(view, pointerRatio(canvas, event));
          schedule();
          return;
        }
      }
      if (event.pointerType === 'touch') return;
      hover = indexAt(view, pointerRatio(canvas, event));
      schedule();
    };
    const onUp = event => {
      const id = event.pointerId ?? 'mouse';
      if (drag?.id === id) {
        const dist = Math.hypot(((event.clientX ?? drag.x) - drag.x), ((event.clientY ?? drag.y) - drag.y));
        if (drag.isTouch && !drag.moved && dist < 8) {
          hover = indexAt(view, pointerRatio(canvas, event));
          schedule();
        }
        drag = null;
      }
      if (canvas.hasPointerCapture?.(id)) canvas.releasePointerCapture(id);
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
    setSeries({ sessions, stock, benchmark, overlays = [], rsLine = null, volumeSma = null, benchVolumeSma = null, subMode = 'benchmark', scaleMode = 'linear', showVolume = true, hasGaps = false, preserveBars = null, showSubPane = true, touchPanLock: nextTouchPanLock }) {
      const targetBars = preserveBars ?? (view ? view.count : defaultBars);
      if (nextTouchPanLock !== undefined) touchPanLock = Boolean(nextTouchPanLock);
      state = { sessions, stock, benchmark, overlays, rsLine, volumeSma, benchVolumeSma, subMode, scaleMode, showVolume, hasGaps, showSubPane };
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
    updateOptions({ overlays, subMode, scaleMode, showVolume, showSubPane, touchPanLock: nextTouchPanLock }) {
      if (nextTouchPanLock !== undefined) touchPanLock = Boolean(nextTouchPanLock);
      if (!state) return;
      if (overlays !== undefined) state = { ...state, overlays };
      if (subMode !== undefined) state = { ...state, subMode };
      if (scaleMode !== undefined) state = { ...state, scaleMode };
      if (showVolume !== undefined) state = { ...state, showVolume };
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
