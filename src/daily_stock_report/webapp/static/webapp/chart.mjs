import {alignSeries, makeViewport, pan, zoom, indexAt, visibleEntries, formatPrice} from './chart-model.mjs';

const root=document.getElementById('sync-chart');
const status=document.getElementById('chart-status');
const margin={left:64,right:16,top:12,bottom:30};
class ChartUserError extends Error {}
function showError(error) {
  status.textContent=error instanceof ChartUserError?error.message:'圖表暫時無法顯示，請重新登入或整理頁面確認資料。';
}

async function initialize() {
  const url=new URL(root.dataset.apiUrl,window.location.origin);
  if (url.origin!==window.location.origin) throw new ChartUserError('圖表來源必須在同一網站。');
  const response=await fetch(url,{credentials:'same-origin',headers:{Accept:'application/json'}});
  if (response.status===409) throw new ChartUserError('資料已更新，請重新整理圖表。');
  if (response.redirected || !response.headers.get('content-type')?.includes('application/json'))
    throw new ChartUserError('請重新登入後查看圖表。');
  if (!response.ok) throw new ChartUserError('目前資料尚未就緒，無法顯示圖表。');
  const payload=await response.json();
  if (payload.chart_version!=='1') throw new ChartUserError('圖表資料版本不支援。');
  const sessions=payload.sessions;
  const stock=alignSeries(sessions,payload.stock.candles);
  const benchmark=alignSeries(sessions,payload.benchmark.candles);
  let view=makeViewport(sessions.length),hover=null,drag=null,scheduled=false;
  const panes=[
    {canvas:document.getElementById('stock-canvas'),key:'stock',quote:document.getElementById('stock-quote')},
    {canvas:document.getElementById('benchmark-canvas'),key:'benchmark',quote:document.getElementById('benchmark-quote')},
  ];
  const hasGaps=payload.coverage.stock_missing_sessions.length+payload.coverage.benchmark_missing_sessions.length>0;

  function schedule() {
    if (scheduled) return;
    scheduled=true;
    requestAnimationFrame(()=>{scheduled=false;try {draw();} catch(error) {showError(error);}});
  }

  function geometry(canvas) {
    const box=canvas.getBoundingClientRect();
    return {width:box.width,height:box.height,plotWidth:Math.max(1,box.width-margin.left-margin.right),
            plotHeight:Math.max(1,box.height-margin.top-margin.bottom)};
  }

  function ratio(canvas,event) {
    const box=canvas.getBoundingClientRect(),g=geometry(canvas);
    return Math.max(0,Math.min(1,(event.clientX-box.left-margin.left)/g.plotWidth));
  }

  function drawPane(pane,frame) {
    const {canvas,key,quote}=pane,g=geometry(canvas);
    if (g.width<1 || g.height<1) return;
    const dpr=Math.min(window.devicePixelRatio||1,2);
    canvas.width=Math.round(g.width*dpr);canvas.height=Math.round(g.height*dpr);
    const context=canvas.getContext('2d');
    if (!context) throw new ChartUserError('瀏覽器無法建立Canvas圖表。');
    context.setTransform(dpr,0,0,dpr,0,0);
    context.clearRect(0,0,g.width,g.height);
    context.fillStyle='#ffffff';context.fillRect(0,0,g.width,g.height);
    context.font='11px system-ui';
    const values=frame.map(row=>row[key]).filter(Boolean);
    const selectedIndex=hover!==null && hover>=view.first && hover<view.first+view.count?hover:view.first+view.count-1;
    const selected=(key==='stock'?stock:benchmark)[selectedIndex];
    quote.textContent=selected?`${sessions[selectedIndex]}　開 ${formatPrice(selected.open)}　高 ${formatPrice(selected.high)}　低 ${formatPrice(selected.low)}　收 ${formatPrice(selected.close)}`:
      `${sessions[selectedIndex]}　該日沒有可繪製行情`;
    if (values.length===0) {
      context.fillStyle='#637b6f';context.textAlign='center';
      context.fillText('此範圍沒有可繪製行情',g.width/2,g.height/2);
      return;
    }
    let low=Math.min(...values.map(row=>row.low)),high=Math.max(...values.map(row=>row.high));
    const padding=high>low?(high-low)*.06:high*.01;
    low-=Math.min(padding,low*.1);high+=padding;
    const y=price=>margin.top+(high-price)/(high-low)*g.plotHeight;
    const step=g.plotWidth/view.count;
    const x=index=>margin.left+(index-view.first+.5)*step;
    context.lineWidth=1;
    for (let tick=0;tick<=4;tick++) {
      const price=low+(high-low)*tick/4,py=y(price);
      context.strokeStyle='#e5ece7';context.beginPath();context.moveTo(margin.left,py);context.lineTo(g.width-margin.right,py);context.stroke();
      context.fillStyle='#60756a';context.textAlign='right';context.fillText(formatPrice(price),margin.left-8,py+4);
    }
    for (const entry of frame) {
      const bar=entry[key];if (!bar) continue;
      context.fillStyle=context.strokeStyle=bar.close>=bar.open?'#c34b4b':'#17765a';
      const px=x(entry.index),width=Math.max(.5,Math.min(step*.65,12));
      context.beginPath();context.moveTo(px,y(bar.high));context.lineTo(px,y(bar.low));context.stroke();
      context.fillRect(px-width/2,Math.min(y(bar.open),y(bar.close)),width,Math.max(1,Math.abs(y(bar.open)-y(bar.close))));
    }
    context.fillStyle='#60756a';
    for (const offset of new Set([0,Math.floor((view.count-1)/2),view.count-1])) {
      context.textAlign=offset===0?'left':offset===view.count-1?'right':'center';
      const px=offset===0?margin.left:offset===view.count-1?g.width-margin.right:x(view.first+offset);
      context.fillText(frame[offset].date,px,g.height-8);
    }
    if (hover!==null && hover>=view.first && hover<view.first+view.count) {
      context.strokeStyle='#6e887c';context.setLineDash([4,4]);context.beginPath();
      context.moveTo(x(hover),margin.top);context.lineTo(x(hover),margin.top+g.plotHeight);context.stroke();context.setLineDash([]);
    }
  }

  function draw() {
    const frame=visibleEntries(sessions,stock,benchmark,view);
    for (const pane of panes) drawPane(pane,frame);
    status.textContent=`${frame[0].date} – ${frame.at(-1).date} · ${view.count}個交易日${hasGaps?' · 部分行情缺漏，已留空':''}`;
  }

  for (const {canvas} of panes) {
    canvas.addEventListener('wheel',event=>{
      if (event.ctrlKey || event.metaKey || event.deltaY===0) return;
      event.preventDefault();view=zoom(view,event.deltaY<0?.8:1.25,ratio(canvas,event));schedule();
    },{passive:false});
    canvas.addEventListener('pointerdown',event=>{
      if (event.button!==0) return;
      drag={id:event.pointerId,x:event.clientX,view};canvas.setPointerCapture(event.pointerId);
    });
    canvas.addEventListener('pointermove',event=>{
      if (drag?.id===event.pointerId) {
        const delta=Math.round((event.clientX-drag.x)/(geometry(canvas).plotWidth/drag.view.count));
        view=pan(drag.view,-delta);
      }
      hover=indexAt(view,ratio(canvas,event));schedule();
    });
    for (const type of ['pointerup','pointercancel']) canvas.addEventListener(type,event=>{
      if (drag?.id===event.pointerId) drag=null;
      if (canvas.hasPointerCapture(event.pointerId)) canvas.releasePointerCapture(event.pointerId);
    });
    canvas.addEventListener('pointerleave',()=>{if (!drag) {hover=null;schedule();}});
    canvas.addEventListener('keydown',event=>{
      if (event.ctrlKey || event.metaKey) return;
      if (event.key==='ArrowLeft') view=pan(view,-Math.max(1,Math.round(view.count/10)));
      else if (event.key==='ArrowRight') view=pan(view,Math.max(1,Math.round(view.count/10)));
      else if (['+','='].includes(event.key)) view=zoom(view,.8);
      else if (event.key==='-') view=zoom(view,1.25);
      else if (event.key==='Home') view=makeViewport(sessions.length);
      else return;
      event.preventDefault();hover=null;schedule();
    });
  }
  document.getElementById('chart-zoom-in').addEventListener('click',()=>{view=zoom(view,.8);hover=null;schedule();});
  document.getElementById('chart-zoom-out').addEventListener('click',()=>{view=zoom(view,1.25);hover=null;schedule();});
  document.getElementById('chart-reset').addEventListener('click',()=>{view=makeViewport(sessions.length);hover=null;schedule();});
  if (typeof ResizeObserver!=='undefined') {
    const observer=new ResizeObserver(schedule);for (const {canvas} of panes) observer.observe(canvas);
  } else window.addEventListener('resize',schedule);
  schedule();
}

if (root) initialize().catch(showError);
