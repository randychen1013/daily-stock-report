/* Dedicated personal Watchlist maintenance page. */
import { downloadWatchlistCsv, formatPrice } from './chart-model.mjs?v=20261218c';

const root = typeof document !== 'undefined' ? document.getElementById('watchlist-page') : null;
const $ = id => document.getElementById(id);

export function formatWatchlistItemQuote(rowMeta) {
  if (!rowMeta) return '今日快照無資料或未上市';
  const hasClose = rowMeta.close !== null && rowMeta.close !== undefined && Number.isFinite(Number(rowMeta.close));
  const closeText = hasClose ? formatPrice(Number(rowMeta.close)) : '—';
  const prText = rowMeta.eff_pr ?? '—';
  return `收盤 ${closeText} · PR ${prText}${rowMeta.aligned ? ' · 多頭排列' : ''}`;
}

export async function hydrateWatchlistPage({ loadSnapshotMeta, reloadLists, renderItems }) {
  let listsReady = false;
  const metaPromise = Promise.resolve(loadSnapshotMeta()).then(() => {
    if (listsReady) renderItems();
  });
  const listPromise = Promise.resolve(reloadLists()).then(() => {
    listsReady = true;
  });
  await Promise.all([metaPromise, listPromise]);
}

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = String(text);
  return node;
}

function csrfToken() {
  return document.querySelector('input[name="csrfmiddlewaretoken"]')?.value || '';
}

async function fetchJson(url, options = {}) {
  const parsed = new URL(url, location.origin);
  if (parsed.origin !== location.origin) throw new Error('不允許跨網域請求。');
  const method = (options.method || 'GET').toUpperCase();
  const headers = { Accept: 'application/json', ...(options.headers || {}) };
  if (method !== 'GET' && method !== 'HEAD') {
    const token = csrfToken();
    if (token) headers['X-CSRFToken'] = token;
  }
  const resp = await fetch(parsed, { credentials: 'same-origin', cache: 'no-store', ...options, method, headers });
  if (resp.redirected || !resp.headers.get('content-type')?.includes('application/json')) {
    throw new Error('登入狀態已失效，請重新整理登入。');
  }
  const body = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const msg = (body?.error && typeof body.error === 'object' ? body.error.message : null) || body?.message;
    throw new Error(msg || '操作失敗，請稍後重試。');
  }
  return body;
}

async function initialize() {
  const market = root.dataset.market;
  const watchlistsUrl = root.dataset.watchlistsUrl;
  const screenerUrl = root.dataset.screenerUrl;
  let lists = [];
  let activeId = '';
  const stockMeta = new Map();

  async function loadSnapshotMeta() {
    try {
      const data = await fetchJson(root.dataset.overviewUrl);
      const datalist = $('wl-instrument-options');
      datalist.replaceChildren();
      for (const row of data.stocks || []) {
        stockMeta.set(row.symbol, row);
        const opt = document.createElement('option');
        opt.value = row.symbol;
        opt.textContent = row.name || row.symbol;
        datalist.append(opt);
      }
    } catch {
      // Snapshot metadata is optional for maintaining watchlist items.
    }
  }

  function activeList() {
    return lists.find(l => l.id === activeId) || lists[0] || null;
  }

  function renderSelect() {
    const sel = $('wl-page-select');
    sel.replaceChildren();
    if (!lists.length) {
      const opt = document.createElement('option');
      opt.value = '';
      opt.textContent = '（尚未建立此市場的自選清單）';
      sel.append(opt);
      activeId = '';
    } else {
      if (!lists.some(l => l.id === activeId)) activeId = (lists.find(l => l.is_default) || lists[0]).id;
      for (const wl of lists) {
        const opt = document.createElement('option');
        opt.value = wl.id;
        opt.textContent = `${wl.is_default ? '★ 預設｜' : ''}${wl.name} (${wl.item_count} 檔)`;
        sel.append(opt);
      }
      sel.value = activeId;
    }
    const cur = activeList();
    $('wl-page-rename-input').value = cur ? cur.name : '';
    $('wl-page-rename-btn').disabled = !cur;
    $('wl-page-default-btn').disabled = !cur || Boolean(cur?.is_default);
    if ($('wl-page-export-btn')) $('wl-page-export-btn').disabled = !cur;
    $('wl-page-delete-btn').disabled = !cur;
    $('wl-page-add-btn').disabled = false;
  }

  function renderItems() {
    const container = $('wl-page-items');
    container.replaceChildren();
    const cur = activeList();
    $('wl-page-items-heading').textContent = cur ? `${cur.name} · 標的清單` : '標的清單';
    if (!cur || !cur.items.length) {
      $('wl-page-items-count').textContent = '0 檔';
      container.append(el('p', 'list-empty', cur ? '此清單目前沒有標的，請上方輸入代碼或回看盤頁點「☆ 加入自選」。' : '請先建立一個自選清單。'));
      return;
    }
    $('wl-page-items-count').textContent = `${cur.items.length} 檔`;
    for (const item of cur.items) {
      const rowMeta = stockMeta.get(item.symbol);
      const card = el('div', 'watchlist-item-row');

      const info = el('div', 'watchlist-item-info');
      const title = el('strong', null, rowMeta?.name && rowMeta.name !== item.symbol ? `${item.symbol} ${rowMeta.name}` : item.symbol);
      const quoteText = formatWatchlistItemQuote(rowMeta);
      info.append(title, el('span', 'muted', quoteText));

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
        saveBtn.disabled = true;
        try {
          await fetchJson(`${watchlistsUrl}${cur.id}/items/${encodeURIComponent(item.symbol)}/`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ note: noteInput.value }),
          });
          await reloadLists(`已更新 ${item.symbol} 備註`);
        } catch (err) {
          $('wl-page-status').textContent = err.message;
        } finally {
          saveBtn.disabled = false;
        }
      });

      const chartLink = el('a', 'quiet', '看圖');
      chartLink.href = `${screenerUrl}?market=${encodeURIComponent(market)}&symbol=${encodeURIComponent(item.symbol)}`;

      const removeBtn = el('button', 'quiet', '移除');
      removeBtn.type = 'button';
      removeBtn.addEventListener('click', async () => {
        removeBtn.disabled = true;
        try {
          await fetchJson(`${watchlistsUrl}${cur.id}/items/${encodeURIComponent(item.symbol)}/`, { method: 'DELETE' });
          await reloadLists(`已從「${cur.name}」移除 ${item.symbol}`);
        } catch (err) {
          $('wl-page-status').textContent = err.message;
        } finally {
          removeBtn.disabled = false;
        }
      });

      actions.append(saveBtn, chartLink, removeBtn);
      card.append(info, noteInput, actions);
      container.append(card);
    }
  }

  async function reloadLists(statusMsg = '') {
    const data = await fetchJson(`${watchlistsUrl}?market=${encodeURIComponent(market)}`);
    lists = Array.isArray(data.watchlists) ? data.watchlists : [];
    renderSelect();
    renderItems();
    if (statusMsg) $('wl-page-status').textContent = statusMsg;
    else $('wl-page-status').textContent = `已同步 ${market} 自選清單（共 ${lists.length} 組）。`;
  }

  $('wl-page-select').addEventListener('change', () => {
    activeId = $('wl-page-select').value;
    renderSelect();
    renderItems();
  });

  $('wl-page-create-btn').addEventListener('click', async () => {
    const name = $('wl-page-new-name').value.trim();
    if (!name) { $('wl-page-status').textContent = '請輸入新清單名稱。'; return; }
    try {
      const res = await fetchJson(watchlistsUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ market, name, is_default: $('wl-page-new-default').checked }),
      });
      activeId = res.watchlist?.id || '';
      $('wl-page-new-name').value = '';
      await reloadLists(`已建立「${name}」`);
    } catch (err) {
      $('wl-page-status').textContent = err.message;
    }
  });

  $('wl-page-rename-btn').addEventListener('click', async () => {
    const cur = activeList();
    if (!cur) return;
    const name = $('wl-page-rename-input').value.trim();
    if (!name) return;
    try {
      await fetchJson(`${watchlistsUrl}${cur.id}/`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, is_default: Boolean(cur.is_default) }),
      });
      await reloadLists(`已重新命名為「${name}」`);
    } catch (err) {
      $('wl-page-status').textContent = err.message;
    }
  });

  $('wl-page-default-btn').addEventListener('click', async () => {
    const cur = activeList();
    if (!cur) return;
    try {
      await fetchJson(`${watchlistsUrl}${cur.id}/`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: cur.name, is_default: true }),
      });
      await reloadLists(`已將「${cur.name}」設為 ${market} 預設清單`);
    } catch (err) {
      $('wl-page-status').textContent = err.message;
    }
  });

  $('wl-page-export-btn')?.addEventListener('click', async () => {
    const cur = activeList();
    if (!cur) return;
    const btn = $('wl-page-export-btn');
    btn.disabled = true;
    try {
      await downloadWatchlistCsv(watchlistsUrl, cur);
      $('wl-page-status').textContent = `已匯出「${cur.name}」CSV（${cur.items.length} 檔）`;
    } catch (err) {
      $('wl-page-status').textContent = err.message;
    } finally {
      btn.disabled = !activeList();
    }
  });

  $('wl-page-delete-btn').addEventListener('click', async () => {
    const cur = activeList();
    if (!cur) return;
    try {
      await fetchJson(`${watchlistsUrl}${cur.id}/`, { method: 'DELETE' });
      activeId = '';
      await reloadLists(`已刪除清單「${cur.name}」`);
    } catch (err) {
      $('wl-page-status').textContent = err.message;
    }
  });

  $('wl-page-add-btn').addEventListener('click', async () => {
    const symbol = $('wl-page-add-symbol').value.trim().toUpperCase();
    const note = $('wl-page-add-note').value.trim();
    if (!symbol) { $('wl-page-status').textContent = '請輸入要加入的股票代碼。'; return; }
    try {
      let cur = activeList();
      if (!cur) {
        const created = await fetchJson(watchlistsUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ market, name: '我的自選', is_default: true }),
        });
        cur = created.watchlist;
        activeId = cur.id;
      }
      await fetchJson(`${watchlistsUrl}${cur.id}/items/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ symbol, note }),
      });
      $('wl-page-add-symbol').value = '';
      $('wl-page-add-note').value = '';
      await reloadLists(`已將 ${symbol} 加入「${cur.name}」`);
    } catch (err) {
      $('wl-page-status').textContent = err.message;
    }
  });

  await hydrateWatchlistPage({ loadSnapshotMeta, reloadLists, renderItems });
}

if (root) {
  initialize().catch(err => {
    $('wl-page-status').textContent = err.message || '讀取自選清單失敗。';
  });
}
