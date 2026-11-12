/* Pure chart state: both panes consume the same calendar and viewport. */
const clamp = (value, low, high) => Math.max(low, Math.min(high, value));
const priceFormat=new Intl.NumberFormat('zh-TW',{maximumFractionDigits:6});

export function formatPrice(value) {
  if (!Number.isFinite(value)) throw new RangeError('Invalid display price');
  return value!==0 && Math.abs(value)<.000001?value.toExponential(4):priceFormat.format(value);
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
