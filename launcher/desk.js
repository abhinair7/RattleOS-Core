// The RattleOS desktop: windows, and the business apps in them. Records reach the page only as text, never as HTML.
'use strict';
// The key works only while this RattleOS runs, and only this address can read it. Kept so that a tab opened again still works.
if (location.hash.length > 1) { localStorage.setItem('token', location.hash.slice(1)); history.replaceState(null, '', location.pathname); }
const token = localStorage.getItem('token') || ''; sessionStorage.setItem('token', token); // AI setup and the monitor read it there.
const  $ = id => document.getElementById(id), calm = matchMedia('(prefers-reduced-motion:reduce)').matches;
let S = {}, layer = 10, room = 1;

function h(tag, props, ...inside) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else if (k === 'class') e.className = v; else if (k in e && k !== 'list') e[k] = v; else e.setAttribute(k, v);
  }
  e.append(...inside.flat().filter(x => x != null && x !== false)); return e;
}
const SVG = 'http://www.w3.org/2000/svg';
const icon = path => { const s = document.createElementNS(SVG, 'svg'), p = document.createElementNS(SVG, 'path'); s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('aria-hidden', 'true'); p.setAttribute('d', path); s.append(p); return s; };
const tile = app => h('img', { class: 'thing', src: `/art/icons/${Object.keys(APPS).find(id => APPS[id] === app)}.jpg`, alt: '', draggable: false });
// A photograph that shows the kind of machine or part, found by its name.
const KINDS = [['machines', 'mill', /mill|machining cent/i], ['machines', 'lathe', /lathe|turn/i], ['machines', 'laser', /laser|cutter/i], ['machines', 'clean', /clean/i], ['machines', 'oven', /oven|autoclave|cur(e|ing)|furnace/i], ['machines', 'printer', /print|additive/i], ['machines', 'tester', /test|vacuum|chamber/i],
  ['goods', 'tracker', /tracker|camera/i], ['goods', 'wheel', /wheel|gyro/i], ['goods', 'radio', /radio|transceiver|transmitter/i], ['goods', 'sun', /sensor/i], ['goods', 'battery', /batter|cell/i], ['goods', 'panel', /panel|solar/i], ['goods', 'magnet', /magnet|torque/i], ['goods', 'harness', /harness|cable|wir/i], ['goods', 'blanket', /blanket|insulation|foil/i], ['goods', 'computer', /computer|board|controller/i], ['goods', 'ring', /ring|flange|adapter/i], ['goods', 'antenna', /antenna|dish/i]];
const photo = (folder, words) => { const found = KINDS.find(([f, , like]) => f === folder && like.test(words)); return found ? `/art/${folder}/${found[1]}.jpg` : null; };
async function api(path, body) {
  const r = await fetch(path, { method: body ? 'POST' : 'GET', headers: { 'X-Token': token }, body: body && JSON.stringify(body) }).catch(() => { throw Error('RattleOS isn\'t running any more. Start it again, then reload this page.'); });
  if (r.status === 403) { locked(); throw Error('This page needs the link that RattleOS printed when it started.'); }
  const data = await r.json(); if (!r.ok) throw Error(data.error); return data;
}
let toastTimer;
function toast(text, bad) { $('toast').textContent = text; $('toast').className = bad ? 'bad' : ''; $('toast').hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(() => $('toast').hidden = true, bad ? 8000 : 3500); }
const money = v => new Intl.NumberFormat(undefined, { style: 'currency', currency: S.company.currency }).format(v / 100);
const day = d => new Date(d + 'T00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: d.slice(0, 4) == new Date().getFullYear() ? undefined : 'numeric' });
const mark = (kind, text, more = '') => h('span', { class: `mark ${kind} ${more}` }, text);
async function refresh() { S = await api('/api/desk'); if (S.company) { for (const w of open.values()) w.update(); tray(); } return S; }
// Do one thing to the records, say what happened and show it everywhere.
async function act(name, args) { try { const r = await api('/api/desk/do', { name, arguments: args }); await refresh(); toast(r.done); return true; } catch (e) { toast(e.message, true); return false; } }
// A name that opens the app it belongs to, at that record.
const see = (app, text, find = text) => h('button', { class: 'see', type: 'button', title: `Open in ${APPS[app].name}`, onclick: e => { e.stopPropagation(); launch(app, { find }); } }, text);
const button = (text, go, kind = 'small') => h('button', { class: 'do ' + kind, type: 'button', onclick: async e => { const b = e.currentTarget; b.disabled = true; try { await go(); } finally { b.disabled = false; } } }, text);

/* Windows */
const open = new Map();
const LINES = { min: 'M5 13h14', max: 'M6 6h12v12H6z', close: 'M6 6l12 12M18 6L6 18' };
function launch(id, go) {
  $('menu').hidden = true; $('start').setAttribute('aria-expanded', 'false'); spread(false);
  let w = open.get(id); const app = APPS[id]; seekShut(); if (w && w.room !== room) enter(w.room);
  if (!w) {
    const el = h('section', { class: 'win', 'aria-label': app.name, tabIndex: -1 }), stage = $('windows').getBoundingClientRect(), n = open.size % 5;
    const width = Math.min(app.size[0], stage.width - 24), height = Math.min(app.size[1], stage.height - 24);
    Object.assign(el.style, { width: width + 'px', height: height + 'px', left: Math.max(12, Math.min((stage.width - width) / 2 + n * 24, stage.width - width - 12)) + 'px', top: Math.max(12, Math.min((stage.height - height) / 3 + n * 24, stage.height - height - 12)) + 'px' });
    const head = h('header', {}, h('h2', {}, app.bare ? '' : app.name), TOLD.includes(id) && id !== 'assistant' && h('button', { class: 'ai', title: 'AI and connections for this app', onclick: () => manual ? launch('connections') : beside(w) }, manual ? 'Connections' : 'AI'), h('button', { title: 'Minimize', 'aria-label': 'Minimize', onclick: () => away(id) }, icon(LINES.min)), h('button', { class: 'size', title: 'Maximize', 'aria-label': 'Maximize', onclick: () => fill(el) }, icon(LINES.max)), h('button', { title: 'Close', 'aria-label': 'Close', onclick: () => shut(id) }, icon(LINES.close)));
    el.append(head, h('div', { class: 'grip' })); w = { el, id, room, update: () => {} }; open.set(id, w);
    const parts = app.make(w); el.insertBefore(h('div', { class: 'parts' }, parts.show), el.lastChild); w.update = parts.update || w.update; w.go = parts.go;
    drag(head, el, false); drag(el.lastChild, el, true); head.ondblclick = e => e.target.closest('button') || fill(el);
    el.addEventListener('pointerdown', () => { if ($('windows').classList.contains('spread')) spread(false); front(id); }, true); $('windows').append(el); if (app.full) fill(el); w.update();
  }
  w.el.classList.remove('away'); front(id); w.el.focus({ preventScroll: true }); if (go && w.go) w.go(go); dock();
}
function front(id) { for (const w of open.values()) w.el.classList.toggle('front', w.id === id); const w = open.get(id); if (w) w.el.style.zIndex = ++layer; dock(); }
const last = () => [...open.values()].filter(w => w.room === room && !w.el.classList.contains('away')).sort((a, b) => b.el.style.zIndex - a.el.style.zIndex)[0];
function away(id) { open.get(id).el.classList.add('away'); front(last()?.id); }
function shut(id) { const w = open.get(id); w.closed?.(); open.delete(id); w.el.remove(); front(last()?.id); }
function place(el, l, t, w, hh) { Object.assign(el.style, { left: l + 'px', top: t + 'px', width: w + 'px', height: hh + 'px' }); }
function fill(el, side) {
  const b = $('windows').getBoundingClientRect(), now = [el.offsetLeft, el.offsetTop, el.offsetWidth, el.offsetHeight];
  el.classList.remove('full'); if (el.was && !side) { place(el, ...el.was); el.was = null; return; }
  el.was ||= now; if (side === 'left') place(el, 0, 0, b.width / 2, b.height); else if (side === 'right') place(el, b.width / 2, 0, b.width / 2, b.height); else { place(el, 0, 0, b.width, b.height); el.classList.add('full'); }
}
addEventListener('resize', () => { for (const w of open.values()) if (w.el.classList.contains('full')) { const b = $('windows').getBoundingClientRect(); place(w.el, 0, 0, b.width, b.height); } });
function drag(handle, el, size) {
  handle.addEventListener('pointerdown', e => {
    if (e.target.closest('button') || e.button) return; handle.setPointerCapture(e.pointerId); const x = e.clientX, y = e.clientY; let l = el.offsetLeft, t = el.offsetTop, w = el.offsetWidth, hh = el.offsetHeight, moved = false;
    const b = $('windows').getBoundingClientRect();
    const move = m => { if (!moved && Math.hypot(m.clientX - x, m.clientY - y) < 4) return;
      if (!moved) { moved = true; el.classList.add('moving'); el.classList.remove('full'); if (el.was && !size) { [, , w, hh] = el.was; el.was = null; l = x - w / 2; el.style.width = w + 'px'; el.style.height = hh + 'px'; } }
      if (size) { el.style.width = Math.max(340, w + m.clientX - x) + 'px'; el.style.height = Math.max(240, hh + m.clientY - y) + 'px'; }
      else { el.style.left = Math.min(Math.max(l + m.clientX - x, 90 - w), b.width - 90) + 'px'; el.style.top = Math.min(Math.max(t + m.clientY - y, 0), b.height - 56) + 'px'; } };
    const done = m => { handle.removeEventListener('pointermove', move); el.classList.remove('moving'); if (!moved || size) return; if (m.clientX < 8) fill(el, 'left'); else if (m.clientX > innerWidth - 8) fill(el, 'right'); else if (m.clientY < 5) fill(el, 'all'); };
    handle.addEventListener('pointermove', move); handle.addEventListener('lostpointercapture', done, { once: true });
  });
}
// Three desktops, each with its own windows.
function enter(n) { if (n === room) return; spread(false); room = n; for (const w of open.values()) w.el.hidden = w.room !== n; front(last()?.id); }
function rooms() { $('rooms').replaceChildren(...[1, 2, 3].map(n => h('button', { title: `Desktop ${n} (Ctrl+Alt+${n})`, 'aria-label': `Desktop ${n}`, 'aria-pressed': String(n === room), class: [...open.values()].some(w => w.room === n) ? 'used' : '', onclick: () => enter(n) }, n))); }
// Every open window at once.
function spread(on) {
  const box = $('windows'), all = [...open.values()].filter(w => w.room === room).map(w => w.el); box.classList.toggle('spread', on && all.length > 0); if (!on) return;
  if (!all.length) return toast('No windows are open.'); all.forEach(el => el.classList.remove('away'));
  const b = box.getBoundingClientRect(), across = all.length < 4 ? all.length : Math.ceil(all.length / 2), down = Math.ceil(all.length / across), wide = b.width * .86 / across, high = b.height * .92 / down;
  all.forEach((el, i) => { const r = Math.floor(i / across), inRow = Math.min(across, all.length - r * across), at = i % across - (inRow - 1) / 2, s = Math.min(.8, wide * .92 / el.offsetWidth, high * .9 / el.offsetHeight);
    for (const [k, v] of Object.entries({ sx: b.width / 2 + at * wide - el.offsetLeft - el.offsetWidth / 2 + 'px', sy: b.height / 2 + (r - (down - 1) / 2) * high - el.offsetTop - el.offsetHeight / 2 + 'px', ss: s })) el.style.setProperty('--' + k, v); });
}

/* Pieces that the apps share */
// `columns` is [heading, cell, class]. The arrow keys move between rows, and Enter does what a double click does.
function grid(columns, rows, enter, more = '') {
  const go = (e, r) => { const at = e.currentTarget; if (e.target !== at) return; const to = { ArrowDown: at.nextSibling, ArrowUp: at.previousSibling, Home: at.parentNode.firstChild, End: at.parentNode.lastChild }[e.key]; if (to) { e.preventDefault(); at.tabIndex = -1; to.tabIndex = 0; to.focus(); } else if (e.key === 'Enter' && enter) { e.preventDefault(); enter(r); } };
  return h('table', { class: more }, h('thead', {}, h('tr', {}, columns.map(([t, , c]) => h('th', { class: c, scope: 'col' }, t)))), h('tbody', {}, rows.map((r, i) => h('tr', { tabIndex: i ? -1 : 0, onkeydown: e => go(e, r), ondblclick: e => enter && !e.target.closest('button,input') && enter(r) }, columns.map(([, cell, c]) => h('td', { class: c }, cell(r)))))));
}
const many = (n, one, more = one + 's') => `${n.toLocaleString()} ${n === 1 ? one : more}`;
const span = minutes => { const n = Math.max(0, Math.round(minutes)); return n < 60 ? `${n} min` : n < 2880 ? `${Math.floor(n / 60)} h ${String(n % 60).padStart(2, '0')}` : `${Math.floor(n / 1440)} days`; };
const ago = when => (Date.now() - new Date(when)) / 60000;
async function copy(text) { try { await navigator.clipboard.writeText(text); toast('Copied.'); } catch { toast('The browser didn’t allow copying. Select the text instead.', true); } }
function save(name, text) { const a = h('a', { href: URL.createObjectURL(new Blob([text], { type: 'text/plain' })), download: name }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000); }
function sheet(w, title, fields, go, text, extra) {
  const error = h('p', { class: 'error', role: 'alert', hidden: true }), inputs = {};
  const form = h('form', { onsubmit: async e => { e.preventDefault(); const b = form.querySelector('.main'); b.disabled = true; error.hidden = true; try { const values = Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.value.trim()]).filter(([, v]) => v)); const done = await go(values, extra); box.remove(); await refresh(); if (done?.done) toast(done.done); } catch (x) { error.textContent = x.message; error.hidden = false; b.disabled = false; } } },
    h('h3', {}, title), fields.map(([key, label, props = {}]) => h('label', {}, label, inputs[key] = props.choices ? h('select', {}, props.choices.map(c => h('option', { value: c }, c))) : h('input', { ...props, autocomplete: 'off' }))), extra?.show, error,
    h('div', { class: 'ends' }, h('button', { class: 'do', type: 'button', onclick: () => box.remove() }, 'Cancel'), h('button', { class: 'do main' }, text)));
  const box = h('div', { class: 'sheet', onkeydown: e => e.key === 'Escape' && box.remove() }, form); w.el.append(box); form.querySelector('input,select')?.focus();
}
const call = (name, args) => api('/api/desk/do', { name, arguments: args });
// A list with a search box. `columns` is [heading, cell, class].
function list(w, rows, search, columns, nothing, tools = [], filters) {
  const body = h('div', { class: 'body' }), box = h('input', { type: 'search', placeholder: 'Search', 'aria-label': 'Search', oninput: () => update() });
  const pick = filters && h('select', { 'aria-label': 'Show', onchange: () => update() }, Object.keys(filters).map(k => h('option', {}, k)));
  function update() {
    const words = box.value.toLowerCase().trim(), found = rows().filter(r => (!pick || filters[pick.value](r)) && (/^#\d+$/.test(words) ? r.id === +words.slice(1) : search(r).toLowerCase().includes(words))), y = body.scrollTop;
    body.replaceChildren(found.length ? grid(columns, found, null, 'stack') : h('p', { class: 'none' }, words || rows().length ? 'Nothing matches.' : nothing)); body.scrollTop = y;
  }
  return { show: [h('div', { class: 'tools' }, box, pick, tools), body], update, go: k => { if (k.find) { if (pick) pick.selectedIndex = 0; box.value = k.find; update(); } else if (pick && filters[k]) { pick.value = k; box.value = ''; update(); } } };
}
function load(kind, columns) {
  const pick = h('input', { type: 'file', accept: '.csv,text/csv', onchange: async () => { try { const r = await api('/api/desk/load', { kind, text: await pick.files[0].text() }); await refresh(); toast(r.done); } catch (e) { toast(e.message, true); } pick.value = ''; } });
  return h('button', { class: 'do', type: 'button', title: `A CSV file whose first row names its columns: ${columns}`, onclick: () => pick.click() }, 'Import');
}
function orderForm(w, customer) {
  const names = h('datalist', { id: 'goods' }, S.products.map(p => h('option', { value: p.name }, `${money(p.price)}, ${p.stock} in stock`))), rows = h('div', { style: 'display:grid;gap:8px' });
  const add = () => { const row = h('div', { class: 'line' }, h('input', { placeholder: 'Product', 'aria-label': 'Product', list: 'goods', required: true }), h('input', { type: 'number', min: 1, value: 1, 'aria-label': 'Quantity' }), h('button', { class: 'do small', type: 'button', 'aria-label': 'Remove', onclick: () => rows.children.length > 1 && row.remove() }, '×')); rows.append(row); }; add();
  const people = h('datalist', { id: 'people' }, S.customers.map(c => h('option', { value: c.name })));
  sheet(w, 'New order', [['customer', 'Customer', { required: true, list: 'people', value: customer || '' }]], v => call('create_order', { ...v, lines: [...rows.children].map(r => ({ product: r.children[0].value, quantity: r.children[1].value })) }), 'Create order', { show: [names, people, rows, h('button', { class: 'plain', type: 'button', onclick: add }, 'Add another product')] });
}
function invoicePaper(i) {
  const o = S.orders.find(o => o.id === i.order);
  $('paper').replaceChildren(h('header', {}, h('div', {}, h('h1', {}, S.company.name)), h('div', { style: 'text-align:right' }, h('b', {}, `Invoice ${i.id}`), h('br'), `Date ${day(i.day)}`, h('br'), `Due ${day(i.due)}`)), h('p', {}, h('b', {}, i.customer), h('br'), i.contact, h('br'), i.email), h('table', {}, h('thead', {}, h('tr', {}, ['Product', 'Quantity', 'Price', 'Amount'].map((t, n) => h('th', { class: n ? 'num' : '' }, t)))), h('tbody', {}, o.lines.map(l => h('tr', {}, h('td', {}, l.product), h('td', { class: 'num' }, l.quantity), h('td', { class: 'num' }, money(l.price)), h('td', { class: 'num' }, money(l.price * l.quantity)))))), h('p', { class: 'sum' }, i.tax ? [`Tax ${money(i.tax)}`, h('br')] : null, h('b', {}, `Total ${money(i.total)}`), i.paid ? [h('br'), `Paid ${day(i.paid)}`] : null)); window.print();
}
const ORDER = { open: ['', 'To ship'], shipped: ['dim', 'Shipped'], cancelled: ['dim', 'Cancelled'] }, BILL = { paid: ['dim', 'Paid'], due: ['', 'Due'], overdue: ['bad', 'Overdue'] };

/* The apps */
const APPS = {
  overview: { name: 'Overview', size: [1100, 700], full: true, icon: 'M4 19V11M10 19V5M16 19v-6M21 19H3', make: overview },
  solve: { name: 'Solve', size: [960, 720], icon: 'M9 18h6M10 21h4M12 3a6 6 0 0 0-3.600 10.800c.7.5 1.100 1.300 1.100 2.200h5c0-.9.4-1.700 1.100-2.200A6 6 0 0 0 12 3z', make: solver },
  production: { name: 'Production', size: [1180, 760], full: true, icon: 'M3 20V10l5 3.500V10l5 3.500V10l5 3.500V20zM18 13V4h3v16M7 17h2M12 17h2', make: production },
  customers: { name: 'Customers', size: [900, 600], icon: 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20c.3-4 3-6 6.500-6s6.200 2 6.500 6M16 4.500a3.500 3.500 0 0 1 0 6.500M18 14.500c2 .8 3.300 2.600 3.500 5.500', make: w => list(w, () => S.customers, c => `${c.name} ${c.contact} ${c.email}`, [
    ['Customer', c => [c.name, h('small', {}, c.contact)], 'main'], ['Email', c => c.email, 'hide'], ['Phone', c => c.phone, 'hide'], ['Orders', c => c.orders ? see('orders', c.orders, c.name) : 0, 'num hide'], ['Owes', c => c.owes ? see('invoices', money(c.owes), c.name) : '–', 'num'], ['', c => button('New order', () => orderForm(w, c.name)), 'acts']], 'No customers yet. Add one, or import a CSV file.',
    [load('customers', 'name, contact, email, phone'), button('Add customer', () => sheet(w, 'Add a customer', [['name', 'Company name', { required: true }], ['contact', 'Person'], ['email', 'Email', { type: 'email' }], ['phone', 'Phone']], v => call('add_customer', v), 'Add'), 'main')]) },
  orders: { name: 'Orders', size: [920, 600], icon: 'M3 7.500l9-4.500 9 4.500v9L12 21l-9-4.500zM3 7.500l9 4.500 9-4.500M12 12v9', make: w => list(w, () => S.orders, o => `${o.id} ${o.customer} ${o.lines.map(l => l.product).join(' ')}`, [
    ['Order', o => o.id, 'id'], ['Customer', o => [see('customers', o.customer), h('small', {}, o.lines.map(l => `${l.quantity} × ${l.product}`).join(', '))], 'main'], ['Date', o => day(o.day), 'date hide'], ['Status', o => mark(...ORDER[o.status])], ['Total', o => money(o.total), 'num'],
    ['', o => [o.status === 'open' && !o.invoice && button('Cancel', () => act('cancel_order', { order: o.id })), o.status === 'open' && button('Ship', () => act('ship_order', { order: o.id })), o.status !== 'cancelled' && (o.invoice ? see('invoices', `Invoice ${o.invoice}`, `#${o.invoice}`) : button('Invoice', () => act('create_invoice', { order: o.id })))], 'acts']], 'No orders yet.',
    [button('New order', () => orderForm(w), 'main')], { 'All orders': () => true, 'To ship': o => o.status === 'open', Shipped: o => o.status === 'shipped', Cancelled: o => o.status === 'cancelled' }) },
  stock: { name: 'Stock', size: [860, 670], icon: 'M4 10l8-6 8 6v10H4zM8 20v-7h8v7M8 16.500h8', make: w => list(w, () => S.products, p => `${p.name} ${p.sku}`, [
    ['', p => { const src = photo('goods', p.name); return src ? h('img', { class: 'thumb', src, alt: '', loading: 'lazy' }) : ''; }, 'pic'], ['Product', p => [p.name, h('small', {}, p.sku)], 'main'], ['Price', p => money(p.price), 'num'], ['In stock', p => p.low ? mark('bad', `${p.stock}, low`) : p.stock, 'num'], ['Warn at', p => p.reorder, 'num hide'], ['', p => button('Update', () => stockForm(w, p)), 'acts']], 'No products yet. Add one, or import a CSV file.',
    [load('products', 'name, price, sku, stock, reorder'), button('Add product', () => sheet(w, 'Add a product', [['name', 'Name', { required: true }], ['price', 'Price each', { required: true, inputMode: 'decimal' }], ['sku', 'Code'], ['stock', 'How many there are', { type: 'number', min: 0 }], ['reorder_at', 'Warn when it drops to', { type: 'number', min: 0 }]], v => call('add_product', v), 'Add'), 'main')], { 'All products': () => true, 'Running low': p => p.low }) },
  invoices: { name: 'Invoices', size: [920, 600], icon: 'M6 3h9l4 4v14l-3-1.700L13 21l-3-1.700L7 21l-1-.6zM9 9h6M9 13h7M9 16.500h4', make: w => list(w, () => S.invoices, i => `${i.id} ${i.customer}`, [
    ['Invoice', i => i.id, 'id'], ['Customer', i => [see('customers', i.customer), h('small', {}, 'For ', see('orders', `order ${i.order}`, `#${i.order}`))], 'main'], ['Due', i => day(i.due), 'date hide'], ['Status', i => mark(...BILL[i.status])], ['Total', i => money(i.total), 'num'], ['', i => [button('Print', () => invoicePaper(i)), !i.paid && button('Mark paid', () => act('mark_paid', { invoice: i.id }))], 'acts']], 'No invoices yet. Create one from an order.', [],
    { 'All invoices': () => true, Unpaid: i => !i.paid, Overdue: i => i.status === 'overdue', Paid: i => i.paid }) },
  assistant: { name: 'Assistant', size: [660, 680], icon: 'M12 3l1.900 5.600L19.500 10.500l-5.600 1.900L12 18l-1.900-5.600L4.500 10.500l5.600-1.900zM19 16v4M17 18h4', make: assistant },
  permissions: { name: 'Permissions', size: [740, 660], icon: 'M12 3l8 3v5.500c0 4.700-3.300 8-8 9.500-4.700-1.500-8-4.800-8-9.500V6zM8.500 12l2.500 2.500 4.500-5', make: permissions },
  proof: { name: 'Proof', size: [900, 680], icon: 'M12 3l8 3v5.500c0 4.700-3.300 8-8 9.500-4.700-1.500-8-4.800-8-9.500V6zM8.500 12l2.500 2.500 4.500-5', make: proof },
  compute: { name: 'Compute', size: [1160, 740], icon: 'M4 5h16v6H4zM4 13h16v6H4zM8 8h.01M8 16h.01', make: compute },
  data: { name: 'Data', size: [1000, 660], icon: 'M5 6c0-1.700 3.100-3 7-3s7 1.300 7 3-3.100 3-7 3-7-1.300-7-3zM5 6v12c0 1.700 3.100 3 7 3s7-1.300 7-3V6', make: records },
  ...Object.fromEntries([['learning', 'Machine learning'], ['inference', 'Inference'], ['field', 'Forward deployed'], ['security', 'Security']].map(([id, name]) => [id, { name, size: [820, 480], bare: true, icon: 'M4 5h16v14H4z', make: () => work(id) }])),
  documents: { name: 'Documents', size: [1180, 760], icon: 'M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h7', make: documents },
  traces: { name: 'Answer traces', size: [1120, 700], icon: 'M3 6h8M7 12h9M12 18h9', make: traces },
  accounts: { name: 'Accounts', size: [820, 660], icon: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.500 20.500c.5-4 3.500-6 7.500-6s7 2 7.500 6', make: accounts },
  setup: { name: 'AI setup', size: [1180, 760], icon: 'M12 8.500a3.500 3.500 0 1 0 0 7 3.500 3.500 0 0 0 0-7zM12 2.500v3M12 18.500v3M2.500 12h3M18.500 12h3M5.300 5.300l2.100 2.100M16.600 16.600l2.100 2.100M18.700 5.300l-2.100 2.100M7.400 16.600l-2.100 2.100', make: () => ({ show: h('iframe', { src: '/setup', title: 'AI setup', onload: wear }) }) },
};
const stockForm = (w, p) => sheet(w, `${p.name}: how many are there now?`, [['stock', 'In stock', { type: 'number', min: 0, value: p.stock, required: true }]], v => call('set_stock', { product: p.name, stock: v.stock }), 'Save');


/* Overview: what stopped, what will be late and what has to go out, in the order that each person picks */
const PANELS = { production: 'Production', dispatch: 'To ship', stock: 'Running low', stops: 'Stops', invoices: 'Overdue invoices', calls: 'AI calls', sales: 'Orders by month', models: 'Models here', bench: 'Last load test', health: 'Health' };
// What each kind of work opens with. People change it from there.
const ROLES = { factory: ['Run a factory', ['production', 'dispatch', 'stock', 'stops', 'invoices', 'calls']], models: ['Serve models', ['models', 'bench', 'health', 'calls']], agents: ['Build agents', ['calls', 'models', 'health', 'production']] }, FLOOR = ['production', 'dispatch', 'stock', 'stops', 'invoices', 'sales'], LIVE = { calls: 'history', models: 'served', bench: 'bench', health: 'health' };
const made = j => h('span', {}, `${j.good} of ${j.quantity}`);
const goodForm = (w, j) => sheet(w, `Work order ${j.id}: how many were made?`, [['good', `Good parts, ${j.quantity - j.good} to go`, { type: 'number', min: 0, max: j.quantity - j.good, required: true, value: j.quantity - j.good }], ['scrap', 'Scrapped parts', { type: 'number', min: 0, value: 0 }]], v => call('report_output', { work_order: j.id, good: v.good, scrap: v.scrap || 0 }), 'Save');
const stopForm = (w, m) => sheet(w, `Why did ${m.name} stop?`, [['reason', 'Reason', { required: true, list: 'reasons', maxLength: 200 }]], v => call('stop_machine', { machine: m.id, reason: v.reason }), 'Save', { show: h('datalist', { id: 'reasons' }, [...new Set(S.stops.map(s => s.reason))].map(r => h('option', { value: r }))) });
const late = j => S.work_orders.find(o => o.id === j.id)?.status === 'late';
let watched = null;
function machines(w) {
  const order = { stopped: 0, running: 1, free: 2 }, found = [...S.machines].sort((a, b) => order[a.status] - order[b.status] || a.name.localeCompare(b.name, undefined, { numeric: true }));
  const table = grid([['Machine', m => m.name, 'main'], ['State', m => mark(...{ running: ['ok', 'Running'], stopped: ['bad', 'Stopped'], free: ['dim', 'Free'] }[m.status])], ['Reason', m => m.stopped || '', 'cut'], ['For', m => m.status === 'free' ? '' : span(ago(m.since)), 'num edge'],
    ['Order', m => m.job?.id ?? '', 'id'], ['Making', m => m.job ? see('stock', m.job.product) : '', 'cut'], ['Made', m => m.job ? made(m.job) : '', 'num'], ['Scrap', m => m.job ? m.job.scrap : '', 'num hide'], ['Needed by', m => m.job ? h('span', { class: late(m.job) ? 'bad' : '' }, late(m.job) ? `${day(m.job.due)}, late` : day(m.job.due)) : '', 'date num'], ['Lost, 7 days', m => m.minutes_lost ? span(m.minutes_lost) : '0 min', 'num hide'],
    ['', m => m.stopped ? [button('Find the cause', () => solveFor(`${m.name} keeps stopping. The reason given is "${m.stopped}". Find out why.`)), button('It’s running', () => act('restart_machine', { machine: m.id }))] : [m.job && button('Parts made', () => goodForm(w, m.job)), button('It stopped', () => stopForm(w, m))], 'acts']], found, m => launch('production', { find: m.name }));
  // The picture follows the row that is picked, and starts at the one that needs someone.
  const side = h('figure', { class: 'shot' }), pick = m => {
    watched = m.id; [...table.tBodies[0].rows].forEach((r, i) => r.classList.toggle('picked', found[i] === m)); const src = photo('machines', `${m.name} ${m.kind}`), j = m.job;
    side.replaceChildren(...[src && h('img', { src, alt: m.kind || m.name }), h('figcaption', {}, h('span', {}, h('b', {}, m.name), h('small', {}, m.kind)), h('span', { class: 'right' }, mark(...{ running: ['ok', 'Running'], stopped: ['bad', m.stopped], free: ['', 'Free'] }[m.status]), h('small', {}, j ? `${j.good} of ${j.quantity} ${j.product}` : 'Nothing planned')))].filter(Boolean));
  };
  [...table.tBodies[0].rows].forEach((r, i) => { r.addEventListener('click', e => { if (!e.target.closest('button')) { r.focus(); pick(found[i]); } }); r.addEventListener('focus', () => pick(found[i])); });
  if (found.length) pick(found.find(m => m.id === watched) || found[0]);
  return h('div', { class: 'floor' }, side, h('div', { class: 'scroll' }, table));
}
function overview(w) {
  const sums = h('div', { class: 'sums' }), desk = h('div', { class: 'desk' }), nothing = text => h('p', { class: 'none' }, text), parts = {}, live = {}, gigabytes = v => v == null ? '' : `${(v / 1e9).toFixed(1)} GB`; let timer;
  const make = {
    production: () => [many(S.machines.length, 'machine'), 'production', null, S.machines.length ? machines(w) : nothing('No machines yet. Add them in Production.')],
    dispatch: () => { const rows = S.orders.filter(o => o.status === 'open').sort((a, b) => a.day.localeCompare(b.day)); return [many(rows.length, 'order') + ', oldest first', 'orders', 'To ship', rows.length ? grid([['Order', o => o.id, 'id'], ['Customer', o => see('customers', o.customer), 'cut'], ['Ordered', o => day(o.day), 'date'], ['Total', o => money(o.total), 'num'], ['', o => button('Ship', () => act('ship_order', { order: o.id })), 'acts']], rows, o => launch('orders', { find: `#${o.id}` })) : nothing('Everything has shipped.')]; },
    stock: () => { const rows = S.products.filter(p => p.low).sort((a, b) => a.stock / a.reorder - b.stock / b.reorder); return [many(rows.length, 'product'), 'stock', 'Running low', rows.length ? grid([['Code', p => p.sku, 'id'], ['Product', p => p.name, 'cut'], ['In stock', p => p.stock, 'num'], ['Reorder at', p => p.reorder, 'num'], ['', p => button('Count', () => stockForm(w, p)), 'acts']], rows, p => launch('stock', { find: p.name })) : nothing('Nothing is running low.')]; },
    stops: () => [many(S.stops.length, 'stop') + ', newest first', 'production', null, S.stops.length ? grid([['Machine', x => see('production', x.machine), 'main'], ['Reason', x => x.reason, 'cut'], ['Began', x => new Date(x.began).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }), 'date num'], ['Lasted', x => x.ended ? span((new Date(x.ended) - new Date(x.began)) / 60000) : mark('bad', 'Still stopped'), 'num']], S.stops) : nothing('No machine has stopped.')],
    invoices: () => { const rows = S.invoices.filter(i => i.status === 'overdue').sort((a, b) => a.due.localeCompare(b.due)); return [many(rows.length, 'invoice'), 'invoices', 'Overdue', rows.length ? grid([['Invoice', i => i.id, 'id'], ['Customer', i => see('customers', i.customer), 'cut'], ['Late by', i => many(Math.floor(ago(i.due + 'T00:00') / 1440), 'day'), 'num'], ['Amount', i => money(i.total), 'num'], ['', i => button('Paid', () => act('mark_paid', { invoice: i.id })), 'acts']], rows, i => launch('invoices', { find: `#${i.id}` })) : nothing('Nothing is overdue.')]; },
    calls: () => { const calls = live.calls; return [calls?.length ? `${calls.filter(c => c.outcome === 'blocked').length} blocked of the last ${calls.length}` : '', 'permissions', null, !calls ? nothing('Reading the log…') : calls.length ? grid([['When', c => new Date(c.when).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }), 'date num'], ['Call', c => c.label, 'cut'], ['Rattle', c => mark(...{ done: ['ok', 'Allowed'], blocked: ['bad', 'Blocked'], failed: ['dim', 'Allowed, failed'] }[c.outcome]), 'date']], calls.slice(0, 50)) : nothing('No AI has used your records yet. Every call will be listed here.')]; },
    models: () => { const m = live.models; return [m?.running ? `${many(m.models.length, 'model')}, ${m.models.filter(x => x.memory).length} in memory` : '', 'compute', null, !m ? nothing('Asking Ollama…') : !m.running ? nothing('Ollama isn’t running on this computer.') : m.models.length ? grid([['Model', x => h('button', { class: 'see', title: 'Load test this model', onclick: () => launch('compute', { test: x.name }) }, x.name), 'cut'], ['Parameters', x => x.params, 'num'], ['Precision', x => x.precision], ['On disk', x => gigabytes(x.size), 'num'], ['In memory', x => x.memory ? gigabytes(x.memory) : 'Not loaded', 'num'], ['On GPU', x => x.memory ? `${Math.round(x.graphics / x.memory * 100)}%` : '', 'num'], ['Context', x => x.context?.toLocaleString() || '', 'num']], m.models) : nothing('No models yet. Run ollama pull to get one.')].map((x, i) => i < 3 ? x : h('div', { class: 'floor' }, h('figure', { class: 'shot' }, h('img', { src: '/art/servers.jpg', alt: '' })), h('div', { class: 'scroll' }, x))); },
    bench: () => { const b = live.bench, ms = (s, k) => s ? s[k].toLocaleString(undefined, { maximumFractionDigits: s[k] < 100 ? 1 : 0 }) : ''; return [b?.ttft ? `${b.model}, ${b.finished} of ${b.asked} requests` : '', 'compute', 'test', b?.ttft ? grid([['Milliseconds', r => r[0], 'main'], ['p50', r => ms(r[1], 'p50'), 'num'], ['p90', r => ms(r[1], 'p90'), 'num'], ['p99', r => ms(r[1], 'p99'), 'num'], ['Max', r => ms(r[1], 'max'), 'num']], [['Time to first token', b.ttft], ['Between tokens', b.itl], ['Whole answer', b.e2e]]) : h('p', { class: 'none' }, 'Nothing measured since RattleOS started. ', h('button', { class: 'plain', onclick: () => launch('compute', 'test') }, 'Test a server'))]; },
    health: () => { const c = live.health; return [c ? c.every(x => x.state === 'ok') ? 'All good' : `${many(c.filter(x => x.state !== 'ok').length, 'thing')} to look at` : '', 'proof', null, c ? grid([['Check', x => x.name, 'main'], ['Now', x => mark(x.state === 'ok' ? 'ok' : 'bad', { ok: 'Good', warn: 'Look at this', bad: 'Failed' }[x.state])], ['Detail', x => x.detail, 'cut wide']], c) : nothing('Checking…')]; },
    sales: () => { const m = S.summary.sales_by_month, most = Math.max(1, ...m.map(x => x.total)); return ['Last six months', 'orders', null, grid([['Month', x => new Date(x.month + '-01T00:00').toLocaleDateString(undefined, { month: 'long', year: 'numeric' })], ['', x => { const b = h('i', { class: 'done', 'aria-hidden': 'true' }); b.style.setProperty('--fit', x.total / most * 100 + '%'); return b; }], ['Ordered', x => money(x.total), 'num']], [...m].reverse())]; },
  };
  const draw = id => { const [note, app, go, inside] = make[id](), old = parts[id], y = old?.lastChild.scrollTop || 0; parts[id] = h('section', { class: 'region' + (id === 'production' || id === 'models' ? ' wide' : ''), 'aria-label': PANELS[id] }, h('header', {}, h('h3', {}, PANELS[id]), h('span', { class: 'dim' }, note), h('button', { class: 'plain', onclick: () => launch(app, go) }, 'Open')), h('div', {}, inside)); if (old?.isConnected) old.replaceWith(parts[id]); parts[id].lastChild.scrollTop = y; return parts[id]; };
  async function watch() {
    clearTimeout(timer);
    await Promise.all(look.overview.filter(id => LIVE[id]).map(async id => { let now; try { now = await api(`/api/desk/${LIVE[id]}`); } catch { now = { calls: [], models: { running: false, models: [] }, health: [{ name: 'RattleOS', state: 'bad', detail: 'It isn’t answering.' }] }[id]; } if (JSON.stringify(now) === JSON.stringify(live[id])) return; live[id] = now; if (parts[id]?.isConnected && !parts[id].contains(document.activeElement)) { draw(id); lay(); } }));
    if (open.has('overview')) timer = setTimeout(watch, 15000);
  }
  // Production takes the whole width. The others share it, and one that is left over gets it alone.
  function lay() {
    const rows = []; let half = null; for (const id of look.overview) { parts[id].style.gridColumn = ''; if (id === 'production' || id === 'models') { if (half) parts[half].style.gridColumn = '1/-1'; half = null; rows.push(desk.clientWidth <= 1240 ? 'auto' : id === 'models' ? '260px' : S.machines.length ? `calc(var(--row)*${Math.max(6, Math.min(10, S.machines.length))} + 62px)` : '120px'); } else if (half) half = null; else { half = id; rows.push('minmax(184px,1fr)'); } }
    if (half) parts[half].style.gridColumn = '1/-1'; desk.style.gridTemplateRows = rows.join(' ');
  }
  w.closed = () => clearTimeout(timer); setTimeout(watch);
  return { show: [sums, desk], update() {
    const s = S.summary, total = (n, text, bad, app, go) => h('button', { class: bad ? 'bad' : '', onclick: () => launch(app, go) }, text, h('b', {}, n));
    sums.replaceChildren(...!look.overview.some(id => FLOOR.includes(id)) ? [h('span', { style: 'flex:1' })] : [total(s.stopped_machines.length, 'Stopped', s.stopped_machines.length, 'production'), total(s.late_work_orders.length, 'Late jobs', s.late_work_orders.length, 'production'), total(s.to_ship.length, 'To ship', 0, 'orders', 'To ship'), total(s.low_stock.length, 'Running low', s.low_stock.length, 'stock', 'Running low'), total(money(s.unpaid), 'Unpaid', 0, 'invoices', 'Unpaid'), total(money(s.overdue), 'Overdue', s.overdue, 'invoices', 'Overdue')], h('button', { class: 'plain', onclick: () => arrange(w), title: 'Choose what this screen shows' }, 'Arrange'));
    if (!S.machines.length && !S.products.length && !S.customers.length && look.overview.some(id => FLOOR.includes(id))) {
      const step = (text, note, app) => h('div', { class: 'todo' }, h('div', {}, h('b', {}, text), h('small', {}, note)), button('Open', () => launch(app)));
      sums.hidden = true; desk.style.gridTemplateRows = '1fr'; return desk.replaceChildren(h('div', { class: 'floor', style: 'grid-column:1/-1' }, h('figure', { class: 'shot' }, h('img', { src: '/art/machines/mill.jpg', alt: '' })), h('div', { class: 'body' }, h('h3', { class: 'part' }, 'Bring in what you have'), step('Machines', 'Their names and what they are', 'production'), step('Products', 'Import a CSV file, or add them one by one', 'stock'), step('Customers', 'Import a CSV file, or add them one by one', 'customers'), h('p', { class: 'why', style: 'padding-top:12px' }, 'This screen fills itself in as records arrive.'))));
    }
    sums.hidden = false; const top = desk.scrollTop; desk.replaceChildren(...look.overview.map(draw)); lay(); desk.scrollTop = top; if (look.overview.some(id => LIVE[id] && !live[id])) setTimeout(watch);
  } };
}
function arrange(w) {
  let list = [...look.overview, ...Object.keys(PANELS).filter(p => !look.overview.includes(p))]; const on = new Set(look.overview), box = h('div', { class: 'arrange' });
  const move = (i, by) => { [list[i], list[i + by]] = [list[i + by], list[i]]; paint(); box.children[i + by].querySelectorAll('button')[by < 0 ? 0 : 1].focus(); };
  const paint = () => box.replaceChildren(...list.map((id, i) => h('div', {}, h('label', {}, h('input', { type: 'checkbox', checked: on.has(id), onchange: e => e.target.checked ? on.add(id) : on.delete(id) }), PANELS[id]), h('button', { class: 'do small', type: 'button', disabled: !i, 'aria-label': `Move ${PANELS[id]} up`, onclick: () => move(i, -1) }, '↑'), h('button', { class: 'do small', type: 'button', disabled: i === list.length - 1, 'aria-label': `Move ${PANELS[id]} down`, onclick: () => move(i, 1) }, '↓')))); paint();
  const role = h('select', { onchange: () => { const want = ROLES[role.value]?.[1]; if (!want) return; list = [...want, ...Object.keys(PANELS).filter(p => !want.includes(p))]; on.clear(); want.forEach(p => on.add(p)); paint(); } }, h('option', { value: '' }, 'Your own'), Object.entries(ROLES).map(([v, [t, p]]) => h('option', { value: v, selected: p.join() === look.overview.join() }, t)));
  sheet(w, 'What Overview shows', [], async () => { await setLook({ overview: list.filter(id => on.has(id)) }); }, 'Save', { show: h('div', { style: 'display:grid;gap:12px' }, h('label', {}, 'Made for', role), box) });
}

function production(w) {
  const body = h('div', { class: 'body' });
  const plan = () => sheet(w, 'New work order', [['product', 'Product', { choices: S.products.map(p => p.name) }], ['quantity', 'How many', { type: 'number', min: 1, required: true }], ['machine', 'Machine', { choices: S.machines.map(m => m.name) }], ['due', 'Needed by', { type: 'date', required: true }]], v => call('create_work_order', v), 'Create');
  return { show: [h('div', { class: 'tools' }, h('span', { class: 'gap' }), button('Add machine', () => sheet(w, 'Add a machine', [['name', 'Name', { required: true, maxLength: 60 }], ['kind', 'What it is', { placeholder: 'Such as 5-axis mill', maxLength: 60 }]], v => call('add_machine', v), 'Add'), ''), button('New work order', () => S.machines.length && S.products.length ? plan() : toast('Add a machine and a product first.'), 'main')), body], update() {
    const y = body.scrollTop, bar = j => { const i = h('i', { class: 'done' + (j.status === 'late' ? ' late' : ''), 'aria-hidden': 'true' }); i.style.setProperty('--fit', j.good / j.quantity * 100 + '%'); return i; };
    body.replaceChildren(h('h3', { class: 'part' }, 'Machines'), S.machines.length ? machines(w) : h('p', { class: 'none' }, 'No machines yet. Add the first one.'), h('h3', { class: 'part' }, 'Work orders'), S.work_orders.length ? grid([['Order', j => j.id, 'id'], ['Product', j => see('stock', j.product), 'main'], ['Machine', j => j.machine ? see('production', j.machine) : '', 'hide'], ['Made', j => [made(j), bar(j)], 'num'], ['Scrap', j => j.scrap, 'num hide'], ['Needed by', j => day(j.due), 'date num'], ['Status', j => mark(...{ late: ['bad', 'Late'], open: ['', 'In work'], finished: ['dim', 'Finished'] }[j.status])], ['', j => !j.finished && button('Parts made', () => goodForm(w, j)), 'acts']], S.work_orders) : h('p', { class: 'none' }, 'No work orders yet.')); body.scrollTop = y;
  }, go: k => { const row = [...body.querySelectorAll('tbody tr')].find(r => r.firstChild.textContent === k.find); row?.scrollIntoView({ block: 'center' }); row?.focus(); } };
}

/* Proof and health: the kernel's theorems, checked again each time this opens */
function proof(w) {
  const body = h('div', { class: 'body' }), note = h('span', { class: 'dim gap' }), again = button('Check again', check, 'main'); let seen = null;
  async function check() { note.textContent = 'Checking…'; try { seen = await api('/api/desk/assurance'); } catch (e) { note.textContent = ''; return toast(e.message, true); } paint(); }
  function paint() {
    const p = seen.proof, n = p.theorems.length, areas = [...new Set(p.theorems.map(t => t.area))]; note.textContent = `Checked at ${new Date(seen.checked).toLocaleTimeString()} in ${p.seconds.toFixed(2)} s`;
    body.replaceChildren(h('h3', { class: 'part' }, 'Health'), grid([['Check', x => x.name, 'main'], ['Now', x => mark(x.state === 'ok' ? 'ok' : 'bad', { ok: 'Good', warn: 'Look at this', bad: 'Failed' }[x.state])], ['Detail', x => x.detail, 'dim']], seen.health),
      h('h3', { class: 'part' }, p.ok ? `Proofs: all ${n} hold` : 'Proofs: not established'),
      p.ok ? h('p', { class: 'why' }, 'Each line is a theorem about the kernel’s rules. The proof checker accepts it for every possible input, not only for ones that were tried.') : h('p', { class: 'why bad', role: 'alert' }, p.why),
      h('div', { class: 'note' }, seen.receipt || 'No matching Linux proof receipt for these sources.'),
      h('div', { class: 'note' }, seen.compiled === 'linked' ? 'Local Rattle binary selected. Check its digest against the Linux receipt.' : 'This host runs the Rust projection. AnTT can check individual decisions against the specifications.'),
      ...areas.flatMap(a => [h('h3', { class: 'part' }, a), grid([['What is proven', t => t.means || t.name, 'main'], ['Theorem', t => t.name, 'id'], ['', t => h('button', { class: 'do small', onclick: () => sheet(w, t.means || t.name, [], () => copy(t.stated), 'Copy', { show: h('div', {}, h('p', { class: 'dim' }, t.file), h('pre', { class: 'stated' }, `${t.name} : ${t.stated}`)) }) }, 'Statement'), 'acts']], p.theorems.filter(t => t.area === a))]));
  }
  check(); return { show: [h('div', { class: 'tools' }, note, again), body] };
}

/* Data: the records as SQL, only to read */
function records(w) {
  const nav = h('nav', { 'aria-label': 'Tables' }), out = h('div', { class: 'scroll out' }), note = h('span', { class: 'dim', style: 'flex:1' }), box = h('textarea', { rows: 5, spellcheck: false, 'aria-label': 'SQL', onkeydown: e => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); run(); } } }); let last;
  box.value = 'SELECT m.name, count(*) AS stops, round(sum(julianday(coalesce(s.ended, datetime(\'now\', \'localtime\'))) - julianday(s.began)) * 24, 1) AS hours\nFROM stops s JOIN machines m ON m.id = s.machine\nGROUP BY m.id ORDER BY hours DESC';
  async function run() { try { last = await api('/api/desk/sql', { text: box.value }); } catch (e) { last = null; note.textContent = ''; return out.replaceChildren(h('p', { class: 'none bad', role: 'alert' }, e.message)); } note.textContent = `${many(last.rows.length, 'row')}${last.more ? ', and more that aren’t shown' : ''}, ${last.ms.toFixed(1)} ms`; out.replaceChildren(last.rows.length ? grid(last.columns.map((c, i) => [c, r => r[i] === null ? h('span', { class: 'dim' }, 'null') : r[i], last.rows.every(r => r[i] === null || typeof r[i] === 'number') ? 'num' : '']), last.rows) : h('p', { class: 'none' }, 'No rows.')); }
  const csv = () => { if (!last) return toast('Run a query first.'); const cell = v => v === null ? '' : /[",\n]/.test(v) || /^[=+\-@]/.test(v) && typeof v === 'string' ? `"${(/^[=+\-@]/.test(v) ? "'" : '') + String(v).replaceAll('"', '""')}"` : v; save('query.csv', [last.columns, ...last.rows].map(r => r.map(cell).join(',')).join('\n') + '\n'); };
  api('/api/desk/schema').then(d => { nav.replaceChildren(...d.tables.map(t => h('button', { title: t.sql, onclick: () => { box.value = `SELECT *\nFROM ${t.name}\nLIMIT 100`; run(); } }, t.name, h('small', {}, t.rows.toLocaleString())))); path.textContent = d.file; }).catch(e => toast(e.message, true)); const path = h('code', { class: 'dim', style: 'user-select:text' });
  run(); const query = h('div', { class: 'split' }, nav, h('div', {}, h('div', { class: 'sql' }, box, h('div', { style: 'display:flex;gap:8px;align-items:center' }, button('Run', run, 'main'), h('kbd', {}, `${cmd}Enter`), note, button('Save as CSV', csv, ''))), out, h('div', { class: 'foot' }, path, h('span'), h('span', { class: 'dim' }, 'SQLite, read-only here. Money is in cents.'))));
  const stage = h('div', { style: 'display:contents' }), tabs = h('div', { class: 'tabs', role: 'tablist' }); let at;
  const pages = { query: ['Query', () => [query]], changes: ['Changes', changes], backups: ['Backups', backups] };
  const show = id => { at = id; tabs.replaceChildren(...Object.entries(pages).map(([k, [name]]) => h('button', { role: 'tab', 'aria-selected': String(k === id), onclick: () => show(k) }, name))); stage.replaceChildren(...pages[id][1]()); };
  function changes() {
    const body = h('div', { class: 'body' }); api('/api/desk/changes').then(rows => body.replaceChildren(h('p', { class: 'intro' }, 'Every change since the log began, written in the same step as the change itself. Each entry’s hash covers the one before it, so an edited or missing entry shows up in Proof.'), rows.length ? grid([['#', r => r.id, 'num'], ['When', r => new Date(r.at).toLocaleString(), 'date'], ['Who', r => r.who === 'assistant' ? 'Assistant' : 'Person'], ['Change', r => r.result || r.operation, 'main'], ['Operation', r => r.operation, 'id'], ['Hash', r => h('span', { title: r.hash }, r.hash.slice(0, 10)), 'id']], rows, r => sheet(w, `Change ${r.id}`, [], () => copy(JSON.stringify(r, null, 2)), 'Copy', { show: h('pre', { class: 'stated' }, JSON.stringify({ ...r, arguments: JSON.parse(r.arguments) }, null, 2)) })) : h('p', { class: 'none' }, 'Nothing has changed yet.'))).catch(e => body.replaceChildren(h('p', { class: 'none bad' }, e.message))); return [body];
  }
  function backups() {
    const body = h('div', { class: 'body' }), paint = d => body.replaceChildren(h('p', { class: 'intro' }, 'A copy is made every hour in which something changed. Each one is opened and checked before it counts. The newest 12 are kept, and one a day for 30 days.'), d.copies.length ? grid([['Made', b => new Date(b.at).toLocaleString(), 'main'], ['Size', b => `${Math.round(b.size / 1024).toLocaleString()} KB`, 'num'], ['File', b => b.name, 'id'], ['', b => button('Restore', () => sheet(w, `Go back to ${new Date(b.at).toLocaleString()}?`, [], async () => { const said = await api('/api/desk/backups', { restore: b.name }); await refresh(); paint(said); return { done: `Restored. The records from before are kept as ${said.kept}.` }; }, 'Restore', { show: h('p', { class: 'dim' }, 'Everything changed since then leaves the desktop. A copy of today’s records is made first, so you can come back.') })), 'acts']], d.copies) : h('p', { class: 'none' }, 'No copies yet.'), h('p', { class: 'dim', style: 'padding-top:12px' }, 'They are on this disk, in ', h('code', { style: 'user-select:text' }, d.folder), '. Copy that folder to another computer too, since a lost disk takes both.'));
    const load = () => api('/api/desk/backups').then(paint).catch(e => toast(e.message, true)); load(); return [h('div', { class: 'tools' }, h('span', { class: 'gap' }), button('Back up now', async () => { try { paint(await api('/api/desk/backups', { make: true })); toast('Copied and checked.'); } catch (e) { toast(e.message, true); } }, 'main')), body];
  }
  show('query'); return { show: [tabs, stage], update: () => at === 'changes' && show('changes'), go: show };
}


/* Compute: what a model needs, what a server really does, and what machines there are */
function compute(w) {
  const stage = h('div', { style: 'display:contents' }), tabs = h('div', { class: 'tabs hall', role: 'tablist' }); let timer, at;
  const pages = { plan: ['Plan', planner], test: ['Load test', tester], machines: ['Machines', fleet] };
  const show = id => { clearTimeout(timer); at = id; tabs.replaceChildren(...Object.entries(pages).map(([k, [name]]) => h('button', { role: 'tab', 'aria-selected': String(k === id), onclick: () => show(k) }, name))); stage.replaceChildren(...pages[id][1]()); };
  const field = (label, props, kind = '') => { const i = props.choices ? h('select', {}, props.choices.map(([v, t]) => h('option', { value: v, selected: v === props.value }, t))) : h('input', { spellcheck: false, autocomplete: 'off', ...props }); return [i, h('label', { class: kind }, label, i)]; };
  const n = (v, d = 1) => v == null ? '–' : v.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d }), gb = v => n(v / 1e9);
  function planner() {
    const kept = JSON.parse(localStorage.getItem('plan') || '{}'), info = h('div', { class: 'spec', hidden: true }), out = h('div', { class: 'scroll' }), files = h('div', { class: 'files', hidden: true }), inputs = {}; let found, picked;
    const make = (key, label, props, kind) => { const [i, l] = field(label, { value: kept[key] ?? props.value, ...props, ...(kept[key] != null ? { value: kept[key] } : {}) }, kind); inputs[key] = i; i.addEventListener('change', go); return l; };
    const whole = { type: 'number', min: 1, required: true }, form = h('form', { class: 'knobs', onsubmit: e => { e.preventDefault(); go(); } },
      make('model', 'Model on Hugging Face', { value: 'Qwen/Qwen3-32B', required: true }, 'long'), make('prompt', 'Prompt tokens', { ...whole, value: 4096 }), make('output', 'Output tokens', { ...whole, value: 512 }), make('concurrency', 'At once', { ...whole, value: 32 }),
      make('ttft_ms', 'TTFT target, ms', { type: 'number', min: .1, step: 'any', value: 500 }), make('itl_ms', 'ITL target, ms', { type: 'number', min: .01, step: 'any', value: 25 }), make('weights', 'Weights', { choices: [['published', 'As published'], ['bf16', 'BF16'], ['fp8', 'FP8'], ['int4', '4-bit']] }), make('kv', 'KV cache', { choices: [['bf16', 'BF16'], ['fp8', 'FP8']] }),
      make('utilization', 'Memory share', { type: 'number', min: .1, max: 1, step: .01, value: .9 }), make('reserve_gb', 'Reserve, GB/GPU', { type: 'number', min: 0, max: 64, step: .5, value: 2 }), make('watts', 'Most W/GPU', { type: 'number', min: 1, value: 1200 }), h('button', { class: 'do main' }, 'Plan'));
    const ask = () => Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.type === 'number' ? Number(i.value) : i.value.trim()]));
    async function go() { if (!form.reportValidity()) return; const body = ask(); localStorage.setItem('plan', JSON.stringify(body)); files.hidden = true; picked = null; if (!found) out.replaceChildren(h('p', { class: 'none' }, 'Reading the model’s config from Hugging Face…')); try { found = await api('/api/desk/capacity', body); } catch (e) { found = null; info.hidden = true; return out.replaceChildren(h('p', { class: 'none bad', role: 'alert' }, e.message)); } paint(); }
    function paint() {
      const m = found.model, fact = (k, v) => h('span', {}, `${k} `, h('b', {}, v)); info.hidden = false;
      info.replaceChildren(fact('Commit', m.revision.slice(0, 12)), fact('Parameters', `${n(m.params / 1e9)} B`), fact('On disk', `${gb(m.stored)} GB`), fact('Layers', m.layers), fact('Attention', m.attention), m.experts ? fact('Experts', `${m.used} of ${m.experts}`) : '', fact('Precision', m.precision), fact('Context', m.context.toLocaleString()), fact('KV cache per request', `${n(found.each / 1e9, 2)} GB`), ...m.notes.map(t => h('span', { class: 'bad' }, t)));
      const rows = found.rows, table = grid([['Hardware', r => h('a', { href: r.source, target: '_blank', rel: 'noreferrer noopener', title: 'The maker’s own figures', style: 'color:inherit' }, r.name), 'main'], ['GPUs', r => r.count, 'num'], ['Weights', r => gb(r.weights), 'num'], ['KV + reserve', r => gb(r.usable - r.weights - r.spare), 'num'], ['Spare', r => h('span', { class: r.spare < 0 ? 'bad' : '' }, gb(r.spare)), 'num edge'], ['Most at once', r => r.most == null ? '–' : r.most.toLocaleString(), 'num'],
        ['TTFT ≥', r => r.ttft_ms == null ? '–' : `${n(r.ttft_ms)} ms`, 'num'], ['ITL ≥', r => `${n(r.itl_ms, 2)} ms`, 'num'], ['Tokens/s ≤', r => n(r.rate, 0), 'num'], ['Limit', r => r.bound === 'memory' ? 'Bandwidth' : 'Compute'], ['Power', r => r.watts ? `${n(r.watts / 1000)} kW` : '–', 'num'], ['Kernel', r => r.ok ? mark('ok', 'Fits') : mark('bad', `No: ${r.why}`)], ['', r => r.memory && button('Files', () => write(r)), 'acts']], rows, r => r.memory && write(r));
      out.replaceChildren(table, h('p', { class: 'none' }, 'GB are per GPU. Each row uses the fewest GPUs that meet both targets. Times are floors and throughput is a ceiling, from peak bandwidth and peak dense BF16 rate, with nothing for the network or the engine. A dash means that the maker doesn’t publish the figure. Measure before you buy.'));
      out.mark = r => rows.forEach((x, i) => table.tBodies[0].rows[i].classList.toggle('picked', x === r));
    }
    async function write(r) {
      let made; try { made = await api('/api/desk/emit', { ...ask(), hardware: r.id, count: r.count }); } catch (e) { return toast(e.message, true); } picked = r; out.mark(r); const names = Object.keys(made), nav = h('nav'), text = h('pre', { tabIndex: 0 }); let on = names[0];
      const pick = id => { on = id; text.textContent = made[id]; nav.replaceChildren(...names.map(x => h('button', { 'aria-selected': String(x === on), onclick: () => pick(x) }, x))); }; pick(on);
      files.replaceChildren(nav, h('div', {}, h('header', {}, h('span', { class: 'dim', style: 'flex:1' }, `${r.count} × ${r.name}. Nothing here has been started or bought.`), button('Copy', () => copy(made[on])), button('Save', () => save(on, made[on])), button('Close', () => { files.hidden = true; out.mark(null); })), text)); files.hidden = false;
    }
    go(); return [form, info, out, files];
  }
  function tester() {
    const kept = JSON.parse(localStorage.getItem('test') || '{}'), out = h('div', { class: 'scroll' }), inputs = {}; const make = (key, label, props, kind) => { const [i, l] = field(label, { ...props, ...(kept[key] != null ? { value: kept[key] } : {}) }, kind); inputs[key] = i; return l; }, go = h('button', { class: 'do main' }, 'Start');
    const num = (value, min = 1) => ({ type: 'number', min, step: 'any', value, required: true }), rate = make('rate', 'Requests/s', num(1, .01)), flying = make('concurrency', 'At once', num(4)), form = h('form', { class: 'knobs', onsubmit: async e => { e.preventDefault(); const body = Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.type === 'number' ? Number(i.value) : i.value.trim()])); localStorage.setItem('test', JSON.stringify(body)); try { paint(await api('/api/desk/bench', go.textContent === 'Stop' ? { stop: true } : body)); watch(); } catch (x) { toast(x.message, true); } } },
      make('url', 'Server', { value: 'http://127.0.0.1:11434/v1', required: true }, 'long'), make('model', 'Model', { value: S.assistant?.models.find(m => !m.cloud)?.id || '', required: true }, 'mid'), make('mode', 'Load', { choices: [['closed', 'Closed: fixed number at once'], ['open', 'Open: fixed rate, Poisson']] }, 'mid'), flying, rate, make('requests', 'Requests', num(16)), make('prompt', 'Prompt words', num(128)), make('output', 'Output tokens', num(64, 2)), make('key', 'Key variable', { placeholder: 'None', title: 'The name of an environment variable that holds the key' }), go);
    const mode = () => { rate.hidden = inputs.mode.value !== 'open'; flying.hidden = !rate.hidden; }; inputs.mode.addEventListener('change', mode); mode();
    function paint(v) {
      const busy = v.state === 'warming' || v.state === 'running'; go.textContent = busy ? 'Stop' : 'Start'; if (v.state === 'idle') return out.replaceChildren(h('p', { class: 'none' }, 'Point this at a running vLLM, SGLang, llama.cpp or Ollama server. It times every token. The first request warms the server up and isn’t counted.'));
      const row = (name, s) => [name, s], ms = (s, k) => s ? `${n(s[k], s[k] < 100 ? 2 : 0)}` : '–', state = { warming: 'Warming up…', running: `Running, ${v.finished} of ${v.asked}`, done: 'Finished', stopped: 'Stopped', failed: 'Failed' }[v.state];
      out.replaceChildren(...[h('div', { class: 'spec' }, h('b', { class: v.state === 'failed' ? 'bad' : '' }, state), h('span', {}, 'Finished ', h('b', {}, `${v.finished} of ${v.asked}`)), h('span', {}, 'Failed ', h('b', { class: v.failed ? 'bad' : '' }, v.failed)), h('span', {}, 'Output ', h('b', {}, `${n(v.throughput)} tokens/s`)), h('span', {}, 'Time ', h('b', {}, `${n(v.seconds)} s`)), v.per_chunk && v.per_chunk > 1.05 ? h('span', {}, `Each message carried ${n(v.per_chunk, 2)} tokens, so ITL is per message`) : null), v.error ? h('p', { class: 'none bad', role: 'alert' }, v.error) : null,
        v.ttft ? grid([['Milliseconds', r => r[0], 'main'], ...[['Mean', 'mean'], ['p50', 'p50'], ['p90', 'p90'], ['p99', 'p99'], ['p99.9', 'p999'], ['Max', 'max']].map(([t, k]) => [t, r => ms(r[1], k), 'num']), ['Samples', r => r[1] ? r[1].n.toLocaleString() : '–', 'num']], [row('Time to first token (TTFT)', v.ttft), row('Between tokens (ITL)', v.itl), row('Whole answer', v.e2e)]) : null, ...v.why.map(t => h('p', { class: 'none bad' }, t)), v.ttft && v.ttft.n < 1000 ? h('p', { class: 'none' }, `With ${many(v.ttft.n, 'request')}, percentiles above p${v.ttft.n < 10 ? 50 : v.ttft.n < 100 ? 90 : 99} are close to the maximum. ${v.mode === 'open' ? 'Times count from when each request was due.' : ''}`) : null].filter(Boolean));
    }
    async function watch() { clearTimeout(timer); if (at !== 'test' || !open.has('compute')) return; try { const v = await api('/api/desk/bench'); paint(v); if (v.state === 'warming' || v.state === 'running') timer = setTimeout(watch, 500); } catch (e) { toast(e.message, true); } }
    watch(); return [form, out];
  }
  function fleet() {
    const out = h('div', { class: 'body' }); out.append(h('p', { class: 'none' }, 'Reading this computer…'));
    const facts = d => [['System', d.system], d.chip && ['Chip', d.chip], ['CPU cores', d.cores], ['Memory', d.memory ? `${n(d.memory / 2 ** 30, 0)} GiB` : '–'], d.numa > 1 && ['NUMA nodes', d.numa], ...(d.metal || []).map(m => ['Graphics', `${m.name}, ${n(m.free / 2 ** 30)} GiB free for models`]), d.rdma.length && ['RDMA', d.rdma.join(', ')], ...d.slurm.map(s => ['Slurm', s])].filter(Boolean);
    const card = d => [grid([['', r => r[0], 'dim'], ['', r => r[1], 'main']], facts(d)), d.gpus.length ? grid([['GPU', g => `${g.index}  ${g.name}`, 'main'], ['Used', g => `${g['utilization.gpu'] ?? '–'}%`, 'num'], ['Memory, MiB', g => `${g['memory.used']} of ${g['memory.total']}`, 'num'], ['°C', g => g['temperature.gpu'] ?? '–', 'num'], ['Power, W', g => `${g['power.draw'] ?? '–'} of ${g['power.limit'] ?? '–'}`, 'num'], ['MHz', g => g['clocks.sm'] ?? '–', 'num'], ['PCIe', g => `${g['pcie.link.gen.current']} ×${g['pcie.link.width.current']}`], ['ECC errors', g => g['ecc.errors.uncorrected.volatile.total'] ?? '–', 'num'], ['MIG', g => g['mig.mode.current'] ?? '–'], ['Driver', g => g.driver_version]], d.gpus) : null, d.links ? h('pre', { class: 'none' }, d.links) : null].filter(Boolean);
    api('/api/desk/nodes').then(d => { out.replaceChildren(h('h3', { class: 'part' }, 'This computer'), ...card(d.here), h('h3', { class: 'part' }, 'From your SSH config'), d.ssh.length ? h('div', {}, d.ssh.map(name => { const box = h('div'); return h('div', {}, h('div', { class: 'todo' }, h('code', {}, name), button('Read', async () => { box.replaceChildren(h('p', { class: 'none' }, 'Connecting…')); try { box.replaceChildren(...card(await api('/api/desk/nodes', { host: name }))); } catch (e) { box.replaceChildren(h('p', { class: 'none bad' }, e.message)); } })), box); })) : h('p', { class: 'dim' }, 'No machines are named in ~/.ssh/config. Add one there and it shows up here. Nothing is connected to until you press Read.')); }).catch(e => out.replaceChildren(h('p', { class: 'none bad' }, e.message)));
    return [out];
  }
  w.closed = () => clearTimeout(timer); show('plan'); return { show: [tabs, stage], go: k => { if (k.test) { localStorage.setItem('test', JSON.stringify({ ...JSON.parse(localStorage.getItem('test') || '{}'), url: 'http://127.0.0.1:11434/v1', model: k.test })); show('test'); } else show(k); } };
}

/* From a problem to what to build */
const SIGNS = { person: 'M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.500 20.500c.5-4 3.500-6 7.500-6s7 2 7.500 6', ai: 'M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2z', shield: 'M12 3l8 3v5.500c0 4.700-3.300 8-8 9.500-4.700-1.500-8-4.800-8-9.500V6zM8.500 12l2.500 2.500 4.500-5', plug: 'M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4', data: 'M5 6c0-1.700 3.100-3 7-3s7 1.300 7 3-3.100 3-7 3-7-1.300-7-3zM5 6v12c0 1.700 3.100 3 7 3s7-1.300 7-3V6M5 12c0 1.700 3.100 3 7 3s7-1.300 7-3', page: 'M4 4h16v16H4zM4 9h16M7 6.500h.01M8 13h8M8 16.500h5', app: 'M7 3h10v18H7zM10 6h4M11 18h2', chart: 'M4 20V4M4 20h16M8 16v-4M12 16V8M16 16v-6', clock: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3.500 2', done: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM8 12.500l2.800 2.800L16 9.500' };
const solveFor = text => launch('solve', text);
function solver(w) {
  const body = h('div', { class: 'body' }), foot = h('div', { class: 'foot' }), writer = h('div', { class: 'writer' }), agree = h('input', { type: 'checkbox' }), model = h('select', { 'aria-label': 'Model', onchange: () => footer() }); let found, shown, facts = {}, draft, timer;
  w.closed = () => clearTimeout(timer);
  async function go(text, keep) { if (!keep) { facts = {}; draft = null; } try { found = await api('/api/desk/solve', { text, facts }); shown = found.ranked[0].id; paint(); if (!keep) body.scrollTop = 0; } catch (e) { toast(e.message, true); } }
  function start() {
    const box = h('input', { 'aria-label': 'Your problem', placeholder: 'Such as: operators write scrap counts on paper', maxLength: 4000, style: 'flex:1' });
    foot.hidden = true; body.replaceChildren(h('form', { class: 'idle', style: 'max-width:560px;width:100%;padding-top:9vh', onsubmit: e => { e.preventDefault(); if (box.value.trim()) go(box.value); } }, h('h3', {}, 'What’s the problem?'), h('p', { class: 'dim' }, 'Say it as you would to a colleague. You’ll see the best way to solve it, whether that is a page, an app, a workflow, an agent or a connection, and why.'), h('div', { style: 'display:flex;gap:8px' }, box, h('button', { class: 'do main' }, 'Solve')), h('div', { class: 'ideas' }, IDEAS.map(i => h('button', { class: 'do small', type: 'button', onclick: () => go(i) }, i)))));
  }
  const now = () => found.ranked.find(r => r.id === shown);
  function paint() {
    const r = now(), best = found.ranked[0], second = found.ranked[1], a = /^[aeiou]/i.test(r.name) ? 'an' : 'a', y = body.scrollTop;
    const choice = q => { const guess = found.guessed.includes(q.key); return h('label', { class: guess ? 'guess' : '' }, h('span', {}, q.ask, guess ? h('small', {}, ' A guess. Is it right?') : null), h('select', { onchange: e => { facts[q.key] = e.target.value; go(found.text, true); } }, q.choices.map(([v, t]) => h('option', { value: v, selected: found.facts[q.key] === v }, t)))); };
    body.replaceChildren(h('div', { class: 'idea' }, h('blockquote', {}, `“${found.text}”`),
      h('div', {}, h('h1', {}, r === best ? `Build ${a} ${r.name.replace(/^[A-Z](?=[a-z])/, c => c.toLowerCase())}` : `Or ${a} ${r.name.replace(/^[A-Z](?=[a-z])/, c => c.toLowerCase())}`), h('p', {}, r.short)),
      found.ready.length ? h('div', { class: 'note' }, h('span', {}, `RattleOS already has ${found.ready.map(x => x.name).join(' and ')}. Look there first.`), h('span', { style: 'display:flex;gap:8px' }, found.ready.map(x => button(`Open ${x.name}`, () => launch(x.id))))) : null,
      h('div', { class: 'path', role: 'img', 'aria-label': r.path.map(p => p[1]).join(', then ') }, r.path.flatMap(([sign, text], i) => [i ? h('i') : null, h('div', { class: sign === 'shield' ? 'rule' : '' }, h('span', { class: 'tile' }, icon(SIGNS[sign])), text)])),
      h('div', { class: 'two' }, h('div', {}, h('h3', {}, 'Why this fits'), h('ul', {}, r.why.map(t => h('li', {}, t))), h('p', { class: 'dim', style: 'margin-top:12px' }, `Pick something else if ${r.unless}.`)), h('div', {}, h('h3', {}, 'How to start'), h('ol', {}, r.steps.map(t => h('li', {}, t))))),
      h('div', {}, h('h3', {}, 'The full plan'), draft ? h('div', { class: 'draft' + (draft.failed ? ' error' : ''), 'aria-live': 'polite' }, draft.busy ? mark('warn', `${draft.model} is writing…`, 'pulse') : draft.text) : h('p', { class: 'dim' }, 'A model can write it out: what it needs, who approves what, and how to try it in a week.'), writer),
      h('div', {}, h('h3', {}, 'What I understood'), h('div', { class: 'facts' }, found.questions.map(choice))),
      h('div', {}, h('h3', {}, found.close ? `A close call between ${best.name} and ${second.name}` : 'How the others compare'), h('div', { class: 'ways' }, found.ranked.map(o => { const s = h('s'); s.style.setProperty('--fit', o.fit + '%'); return h('button', { 'aria-pressed': String(o.id === shown), 'aria-label': `${o.name}, fits ${o.fit} percent as well as the best`, onclick: () => { shown = o.id; draft = null; paint(); } }, o.name, s); }))),
      h('p', { class: 'dim' }, `${found.source.text} `, h('a', { href: found.source.url, target: '_blank', rel: 'noreferrer noopener', style: 'color:var(--ice)' }, found.source.title), `, ${found.source.by}.`))); body.scrollTop = y; footer();
  }
  function footer() {
    foot.hidden = false; const models = S.assistant?.models || []; if (model.options.length !== models.length) model.replaceChildren(...models.map(m => h('option', { value: m.id }, m.cloud ? m.label : `${m.label}, on this computer`)));
    const m = models.find(x => x.id === model.value);
    writer.hidden = draft?.busy; writer.replaceChildren(...(manual ? ['Unavailable here: this Mac app keeps models off.'] : m ? [model, button(draft ? 'Write it again' : 'Write the full plan', write, ''), m.cloud && h('label', {}, agree, 'Send this text to Anthropic. This can cost money.')] : ['This needs Claude Code, and a model in Ollama or a Claude account.']).filter(Boolean));
    foot.replaceChildren(button('New problem', start, ''), h('span'), h('span', { class: 'dim' }, 'Next, you pick the model and tools. Nothing starts yet.'), button('Start building', build, 'main'));
  }
  async function write() { try { draft = await api('/api/desk/plan', { text: found.text, approach: shown, model: model.value, consent: agree.checked }); paint(); wait(); } catch (e) { toast(e.message, true); } }
  async function wait() { clearTimeout(timer); try { draft = await api('/api/desk/plan'); } catch (e) { return toast(e.message, true); } if (draft.busy) timer = setTimeout(wait, 900); else paint(); }
  // The setup page takes the problem over as a skill, so that the AI knows its job from the start.
  function build() {
    const r = now(), text = `# ${r.name} for: ${found.text}\n\nGoal: solve this problem with ${r.name === 'API' || r.name === 'App' || r.name === 'Agent' ? 'an' : 'a'} ${r.name}. ${r.short}\n\n## Parts\n${r.path.map(p => '- ' + p[1]).join('\n')}\n\n## First steps\n${r.steps.map((s, i) => `${i + 1}. ${s}`).join('\n')}\n${draft?.text && !draft.failed ? `\n## Plan\n${draft.text}\n` : ''}\nAsk before you change or send anything.\n`;
    sessionStorage.setItem('build', JSON.stringify({ name: r.id, job: r.job, text, about: found.text })); if (open.has('setup')) { open.get('setup').el.remove(); open.delete('setup'); } launch('setup');
  }
  start(); return { show: [body, foot], go };
}

/* Accounts. Each one signs in on its maker's own page, and RattleOS never sees the password. */
const PLACES = [['AI', [['ChatGPT', 'https://chatgpt.com'], ['Codex', 'https://chatgpt.com/codex'], ['Gemini', 'https://gemini.google.com']]], ['Email and calendar', [['Gmail', 'https://mail.google.com'], ['Outlook', 'https://outlook.office.com/mail/'], ['Google Calendar', 'https://calendar.google.com']]], ['Work', [['Microsoft Teams', 'https://teams.microsoft.com'], ['Slack', 'https://app.slack.com'], ['Google Drive', 'https://drive.google.com'], ['SharePoint', 'https://www.office.com/launch/sharepoint'], ['SAP', 'https://www.sap.com'], ['Odoo', 'https://www.odoo.com/web/login']]]];
const visit = url => window.open(url, '_blank', 'noopener,noreferrer');
const own = () => { try { return JSON.parse(localStorage.getItem('links')) || []; } catch { return []; } };
function accounts(w) {
  const body = h('div', { class: 'body' }); let signed = {};
  const card = (name, note, go) => h('button', { class: 'place', onclick: go }, signed.icons?.[name] && h('img', { src: signed.icons[name], alt: '' }), h('span', {}, h('b', {}, name), note));
  const tool = (id, name) => card(name, { in: mark('ok', 'Signed in'), out: mark('warn', 'Sign in'), missing: h('small', {}, 'Not installed') }[signed[id]] || h('small', {}, 'Checking…'), async () => { if (signed[id] === 'missing') return visit(id === 'claude' ? 'https://claude.com/product/claude-code' : 'https://cli.github.com'); if (signed[id] === 'in') return visit(id === 'claude' ? 'https://claude.ai' : 'https://github.com'); try { await api('/api/desk/signin', { id }); toast('Finish signing in there, then come back here.'); } catch (e) { toast(e.message, true); } });
  const site = ([name, url]) => card(name, h('small', {}, 'Opens its own page'), () => visit(url));
  const add = () => sheet(w, 'Add an account', [['name', 'Name', { required: true, maxLength: 40 }], ['url', 'Address', { required: true, type: 'url', placeholder: 'https://', pattern: 'https://.+' }]], async v => { if (!/^https:\/\//.test(v.url)) throw Error('Use an address that starts with https://'); localStorage.setItem('links', JSON.stringify([...own(), [v.name, v.url]])); paint(); }, 'Add');
  function paint() { const y = body.scrollTop; body.replaceChildren(h('p', { class: 'intro' }, 'Sign in to what your company already uses. Each opens its maker’s own page, so RattleOS never sees a password.'), ...PLACES.flatMap(([group, sites], i) => [h('h3', { class: 'part' }, group), h('div', { class: 'people' }, i ? null : [tool('claude', 'Claude'), tool('github', 'GitHub')], sites.map(site))]), h('h3', { class: 'part' }, 'Yours'), h('div', { class: 'people' }, own().map(site), card('+ Add another', h('small', {}, 'Any https address'), add))); body.scrollTop = y; }
  const look = async () => { try { signed = await api('/api/desk/accounts'); } catch { signed = { claude: 'out', github: 'out' }; } paint(); }; addEventListener('focus', look); w.closed = () => removeEventListener('focus', look);
  paint(); look(); return { show: body };
}

/* The one field: apps, records, actions, settings, a problem to solve or a question for the assistant */
const IDEAS = ['Scrap counts are on paper', 'Mill 2 keeps stopping', 'We retype orders from emails'];
let picked = 0, results = [];
function find(text) {
  if (text.trimStart().startsWith('>')) {
    const command = text.trimStart().slice(1).trim();
    return command ? [{ sign: 'overview', name: command, note: 'Do this. A change is shown before it counts', go: () => localCommand(command) }] : [];
  }
  const words = text.toLowerCase().trim(), all = []; if (!words) return all; const has = s => words.split(/\s+/).every(w => s.toLowerCase().includes(w));
  const add = (sign, name, note, go) => all.push({ sign, name, note, go });
  for (const [id, app] of Object.entries(APPS)) if (has(app.name)) add(id, app.name, 'App', () => launch(id));
  for (const t of Object.values(TOOLS)) if (has(`${t.name} ${t.about} ${t.words}`) || GROUPS.some(([g, l]) => l.includes(t) && has(`${g} engineer tools`))) add(t, t.name, t.about, t.go);
  for (const [name, app, act] of [['New order', 'orders', () => orderForm(open.get('orders'))], ['Report parts made', 'production'], ['Record a machine stop', 'production'], ['Add a customer', 'customers'], ['Add a product', 'stock']]) if (has(name)) add(app, name, 'Action', () => { launch(app); act?.(); });
  for (const [name, id] of [['Wi-Fi settings wifi internet network', 'wifi'], ['Bluetooth settings headphones', 'bluetooth'], ['Sound settings volume speaker', 'sound'], ['Display settings screen brightness', 'display'], ['Battery settings power', 'battery'], ['Printer settings print scanner', 'printers']]) if (has(name)) add(SIGNS.plug, name.split(' settings')[0] + ' settings', 'This computer', () => control({ what: 'settings', value: id }));
  for (const c of S.customers.filter(c => has(`${c.name} ${c.contact}`)).slice(0, 3)) add('customers', c.name, `Customer, ${c.orders} orders`, () => launch('customers', { find: c.name }));
  for (const p of S.products.filter(p => has(`${p.name} ${p.sku}`)).slice(0, 3)) add('stock', p.name, `${p.stock} in stock`, () => launch('stock', { find: p.name }));
  for (const m of S.machines.filter(m => has(`${m.name} ${m.kind}`)).slice(0, 3)) add('production', m.name, { running: 'Running', stopped: `Stopped: ${m.stopped}`, free: 'Free' }[m.status], () => launch('production', { find: m.name }));
  const solve = { sign: 'solve', name: `Solve: ${text}`, note: 'Find out what to build for it', go: () => solveFor(text) }, asks = { sign: 'assistant', name: `Ask: ${text}`, note: 'The assistant answers from your records', go: () => launch('assistant', text) };
  const question = /^(who|what|which|how (many|much)|when|where|do we|is |are |show|list)\b/i.test(text) || /\?$/.test(text); all.splice(7);
  if (manual) return [...all, solve];
  return all.length && words.split(/\s+/).length < 4 ? [...all, solve, asks] : question ? [asks, solve, ...all] : [solve, asks, ...all];
}
function seek() {
  const box = h('input', { placeholder: 'Search, ask or describe a problem', 'aria-label': 'Search, ask or describe a problem', role: 'combobox', 'aria-controls': 'found', 'aria-expanded': 'false', autocomplete: 'off', maxLength: 4000, oninput: () => { picked = 0; show(); }, onkeydown: e => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { if (results.length) { e.preventDefault(); picked = (picked + (e.key === 'ArrowDown' ? 1 : -1) + results.length) % results.length; show(); } } else if (e.key === 'Enter') { e.preventDefault(); run(results[picked]); } else if (e.key === 'Escape') { e.stopPropagation(); if (box.value) { box.value = ''; show(); } else { seekShut(); box.blur(); } } } });
  const list = h('div', { id: 'found', role: 'listbox', hidden: true, onpointerdown: e => e.preventDefault() }); box.onblur = () => { list.hidden = true; }; box.onfocus = () => show(); const run = r => { if (!r) return; box.value = ''; show(); seekShut(); r.go(); };
  function show() { results = S.company ? find(box.value) : []; list.hidden = !results.length; box.setAttribute('aria-expanded', String(!list.hidden)); list.replaceChildren(...results.map((r, i) => h('button', { role: 'option', id: 'r' + i, tabIndex: -1, 'aria-selected': String(i === picked), onpointermove: () => { if (picked !== i) { picked = i; list.querySelectorAll('button').forEach((b, n) => b.setAttribute('aria-selected', String(n === i))); } }, onclick: () => run(r) }, r.sign.id ? h('img', { class: 'thing', src: `/art/icons/${r.sign.id}.jpg`, alt: '' }) : APPS[r.sign] ? tile(APPS[r.sign]) : h('span', { class: 'tile' }, icon(r.sign)), h('span', {}, h('b', {}, r.name), h('small', {}, r.note)), i === picked ? h('kbd', {}, 'Enter') : ''))); if (results.length) box.setAttribute('aria-activedescendant', 'r' + picked); else box.removeAttribute('aria-activedescendant'); list.children[picked]?.scrollIntoView({ block: 'nearest' }); }
  $('ask').replaceChildren(h('div', { class: 'field' }, icon('M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM16 16l4.500 4.500'), box, h('kbd', {}, cmd + 'K')), list); $('ask').hidden = false;
}
function seekOpen() { if (!S.company) return; $('menu').hidden = $('panel').hidden = true; const box = $('ask').querySelector('input'); box.focus(); box.select(); }
function seekShut() { const box = $('ask').querySelector('input'); if (box && document.activeElement === box) box.blur(); }

/* Wi-Fi, Bluetooth, sound and battery. No AI is involved. */
let system;
async function control(body) { try { const said = await api('/api/desk/controls', body); if (said.battery !== undefined) { system = said; quick(); if (!$('panel').hidden) panel(); } } catch (e) { toast(e.message, true); } }
const WAVES = 'M2.500 9a14 14 0 0 1 19 0M5.800 12.500a9 9 0 0 1 12.400 0M9 16a4.500 4.500 0 0 1 6 0M12 19.500h.01', BLUE = 'M7 7.500l10 9-5 4.500V3l5 4.500-10 9', LOUD = 'M4 9.500v5h3.500L12 19V5L7.500 9.500zM15.500 9a4 4 0 0 1 0 6M18 6.500a8 8 0 0 1 0 11', CELL = 'M3 8h15v8H3zM21 11v2';
function quick() { const q = $('quick'), w = system.wifi, s = system.sound, b = system.battery; q.hidden = false; const i = (p, off) => { const e = icon(p); if (off) e.setAttribute('class', 'off'); return e; }; q.replaceChildren(...[w && i(WAVES, !w.on), s && i(LOUD, s.muted || !s.volume), b && h('span', { style: 'display:flex;gap:6px;align-items:center' }, icon(CELL), b.percent + '%')].filter(Boolean)); if (!q.childNodes.length) q.append(i(APPS.setup.icon)); }
function panel() {
  const { wifi, bluetooth, sound, battery } = system, pad = (sign, name, note, on, go) => h('button', { class: 'pad' + (on ? ' on' : ''), 'aria-pressed': on == null ? null : String(on), onclick: go }, h('i', {}, icon(sign)), h('span', {}, h('b', {}, name), h('small', {}, note))), settings = id => () => control({ what: 'settings', value: id }), pick = (label, key, names) => { const all = Object.keys(names); return pad('M4 7h10M18 7h2M4 17h2M10 17h10M14 5v4M8 15v4', label, names[look[key]], null, () => setLook({ [key]: all[(all.indexOf(look[key]) + 1) % all.length] }).catch(e => toast(e.message, true))); };
  const out = h('output', {}, sound ? sound.volume + '%' : ''), range = sound && h('input', { type: 'range', min: 0, max: 100, value: sound.muted ? 0 : sound.volume, 'aria-label': 'Volume', oninput: () => { out.textContent = range.value + '%'; range.style.setProperty('--at', range.value + '%'); }, onchange: () => control({ what: 'volume', value: +range.value }) }); if (range) range.style.setProperty('--at', range.value + '%');
  $('panel').replaceChildren(...[h('div', { class: 'pads' }, wifi ? pad(WAVES, 'Wi‑Fi', wifi.on ? 'On' : 'Off', wifi.on, () => control({ what: 'wifi', value: !wifi.on })) : pad(WAVES, 'Network', 'Open settings', null, settings('wifi')),
    pad(BLUE, 'Bluetooth', !bluetooth ? 'Open settings' : !bluetooth.on ? 'Off' : bluetooth.count ? `${bluetooth.count} connected` : 'On', !!bluetooth?.on, bluetooth?.switch ? () => control({ what: 'bluetooth', value: !bluetooth.on }) : settings('bluetooth')),
    pad('M4 5h16v11H4zM9 20h6M12 16v4', 'Display', 'Open settings', null, settings('display')), pad('M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5', 'Full screen', document.fullscreenElement ? 'On' : 'Off', !!document.fullscreenElement, async () => { try { await (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()); } catch { toast('This window can’t fill the screen.'); } panel(); }),
    pad(APPS.accounts.icon, 'Accounts', 'Claude, email and more', null, () => { panelShut(); launch('accounts'); }), pad('M7 8V3h10v5M6 17H3V8h18v9h-3M7 14h10v7H7z', 'Printers', 'Open settings', null, settings('printers'))),
    h('div', { class: 'pads', style: 'border-top:1px solid var(--line);margin-top:6px;padding-top:6px' }, pick('Theme', 'theme', { dark: 'Dark', light: 'Light' }), pick('Rows', 'density', { compact: 'Compact', comfortable: 'Comfortable' }), pick('Desktop', 'wallpaper', { hall: 'Assembly hall', servers: 'Data hall', plain: 'Plain' })),
    range && h('div', { class: 'slide' }, icon(LOUD), range, out), battery && h('button', { class: 'pad', onclick: settings('battery') }, h('i', {}, icon(CELL)), h('span', {}, h('b', {}, `${battery.percent}%`), h('small', {}, battery.charging ? 'Plugged in' : 'On battery')))].filter(Boolean));
}
const panelShut = () => { $('panel').hidden = true; $('quick').setAttribute('aria-expanded', 'false'); };

function assistant(w) {
  const chat = h('div', { class: 'chat', 'aria-live': 'polite' }), box = h('input', { placeholder: 'Ask about your records or documents, or ask for something to be done', 'aria-label': 'Your question' }), model = h('select', { 'aria-label': 'Model', onchange: () => { localStorage.setItem('model', model.value); update(); } });
  const agree = h('input', { type: 'checkbox' }), consent = h('label', {}, agree, 'Send the records it needs to Anthropic. This can cost money.'), where = h('span'), send = h('button', { class: 'do main' }, 'Ask'); let seen = '', timer, began; const stop = button('Stop', async () => { try { S.assistant = await api('/api/desk/quit', {}); update(); } catch (e) { toast(e.message, true); } }, '');
  const models = () => S.assistant.models;
  async function ask(text) { try { S.assistant = await api('/api/desk/ask', { text, model: model.value, consent: agree.checked }); box.value = ''; update(); watch(); } catch (e) { toast(e.message, true); } }
  async function decide(id, approve) { try { S.assistant = await api('/api/desk/decide', { id, approve }); await refresh(); } catch (e) { toast(e.message, true); } }
  async function watch() { clearTimeout(timer); if (!open.has('assistant')) return; try { S.assistant = await api('/api/desk/assistant'); } catch (e) { return toast(e.message, true); } update(); tray(); if (S.assistant.busy) timer = setTimeout(watch, 700); }
  function update() {
    const a = S.assistant, state = JSON.stringify([a.chat, a.cards, a.busy]);
    if (model.options.length !== a.models.length) { model.replaceChildren(...a.models.map(m => h('option', { value: m.id }, m.cloud ? m.label : `${m.label}, on this computer`))); const kept = localStorage.getItem('model'); if (a.models.some(m => m.id === kept)) model.value = kept; }
    const chosen = a.models.find(m => m.id === model.value); consent.hidden = !chosen?.remote; consent.lastChild.textContent = `Send the records it needs to ${chosen?.cloud ? 'Anthropic' : 'that server'}. This can cost money. Documents that stay here are left out.`; where.hidden = !chosen || chosen.remote; where.textContent = `Your records stay on this computer.${chosen?.slow ? ' An answer can take minutes here.' : ''}`; send.disabled = manual || a.busy || !chosen; send.hidden = a.busy; stop.hidden = !a.busy;
    if (!chosen) { where.hidden = false; where.textContent = 'The assistant needs Claude Code, and a model in Ollama or a Claude account.'; }
    if (manual) { consent.hidden = true; where.hidden = false; where.textContent = 'Unavailable here: this Mac app keeps models off. Open RattleOS in a browser to ask.'; }
    began = a.busy ? began || Date.now() : 0; const passed = Math.round((Date.now() - began) / 1000), slow = passed >= 45 && a.models.find(m => m.id === model.value)?.place === 'here'; const tick = () => { const e = chat.querySelector('.said:last-of-type .pulse'); if (a.busy && e && passed > 4) e.textContent = `Working… ${passed} s${slow ? '. A model runs slowly when this computer’s memory is full. Close some apps, or stop and pick a smaller model.' : ''}`; };
    if (state === seen) return tick(); seen = state;
    const step = { running: ['warn', 'pulse'], waiting: ['warn', ''], failed: ['bad', ''], done: ['ok', ''] };
    chat.replaceChildren(...a.chat.map(t => h('div', { class: `said ${t.who} ${t.failed ? 'error' : ''}` }, t.steps?.length ? h('div', { class: 'steps' }, t.steps.map(s => mark(step[s.state][0], s.state === 'waiting' ? `${s.label}: needs you` : s.label, step[s.state][1]))) : null, t.text ? sourced(t) : (t.who === 'assistant' ? mark('warn', 'Working…', 'pulse') : ''), t.trace && h('button', { class: 'took', type: 'button', title: 'See where the time went', onclick: () => launch('traces', { id: t.trace.id }) }, took(t.trace)))),
      ...a.cards.filter(c => c.state === 'waiting' || c.state === 'running').map(c => h('div', { class: 'card', role: 'group', 'aria-label': c.label }, h('b', {}, `${c.label}?`), h('dl', {}, c.details.flatMap(([k, v], i) => [h('dt', {}, i && c.details[i - 1][0] === k ? '' : k), h('dd', {}, v)])), h('p', { class: 'dim' }, 'Rattle blocked this until you decide. Approving allows exactly this, once.'), h('div', { class: 'ends' }, button('Decline', () => decide(c.id, false), ''), button('Approve', () => decide(c.id, true), 'main')))));
    if (!a.chat.length) chat.append(h('div', { class: 'idle' }, h('h3', {}, 'Ask about your records and documents'), h('p', { class: 'dim' }, 'It can look things up by itself. Anything that changes your records waits for your approval.'), h('div', { class: 'ideas' }, ['Who owes us money?', 'What should we reorder?', 'What do our documents say about late delivery?', 'Invoice the newest order that has none'].map(q => h('button', { class: 'do small', onclick: () => ask(q) }, q)))));
    tick(); chat.scrollTop = chat.scrollHeight;
  }
  watch(); return { update, go: text => { box.value = text; box.focus(); if (text && (!models().find(m => m.id === model.value)?.remote || agree.checked)) ask(text); }, show: [chat, h('form', { class: 'ask', onsubmit: e => { e.preventDefault(); if (box.value.trim()) ask(box.value); } }, box, send, stop, h('div', { class: 'more' }, model, consent, where))] };
}
function permissions(w) {
  const body = h('div', { class: 'body' }), past = h('div', { class: 'past' });
  async function set(name, on) { try { S.permissions = await api('/api/desk/allow', { tools: S.permissions.filter(p => p.name === name ? on : p.allowed).map(p => p.name) }); } catch (e) { toast(e.message, true); } update(); }
  const row = p => h('label', { class: 'perm' }, h('input', { type: 'checkbox', class: 'switch', checked: p.allowed, onchange: e => set(p.name, e.target.checked) }), h('span', {}, h('b', {}, p.label), h('small', {}, p.about)), p.allowed ? mark('ok', 'Allowed') : mark('warn', p.changes ? 'Asks you first' : 'Blocked'));
  async function history() { try { const calls = await api('/api/desk/history'); past.replaceChildren(...calls.length ? calls.map(c => h('div', { class: 'todo' }, h('div', {}, c.label, h('small', {}, new Date(c.when).toLocaleString())), mark(...{ done: ['ok', 'Allowed'], blocked: ['bad', 'Blocked'], failed: ['warn', 'Allowed, but failed'] }[c.outcome]))) : [h('p', { class: 'dim' }, 'The assistant hasn\'t done anything yet.')]); } catch (e) { past.textContent = e.message; } }
  function update() { const y = body.scrollTop; body.replaceChildren(h('div', { class: `note halt ${S.assistant.stopped ? 'bad' : ''}` }, h('span', {}, S.assistant.stopped ? 'All AI is stopped. Every call is refused, also after a restart.' : 'Something wrong? This stops every AI at once, also in the middle of an answer.'), button(S.assistant.stopped ? 'Let AI work again' : 'Stop all AI', () => halt(!S.assistant.stopped), '')), h('p', { class: 'intro' }, 'This is what the assistant may do by itself. The Rattle rule decides about every call, and the words on the right are its answers. People who use this desktop aren\'t limited by it.'), h('h3', { class: 'part' }, 'Look things up'), ...S.permissions.filter(p => !p.changes).map(row), h('h3', { class: 'part' }, 'Change your records'), ...S.permissions.filter(p => p.changes).map(row), h('h3', { class: 'part' }, 'What it did'), past); body.scrollTop = y; history(); }
  return { show: body, update };
}

// What another window, a teammate or an AI changed shows up here by itself.
/* The right mouse button, or the menu key: what can be done with the thing under it */
function offer(e, items) {
  document.getElementById('right')?.remove(); items = items.filter(Boolean); while (items.length && items[0] === '-') items.shift(); if (!items.length) return; e.preventDefault(); const from = document.activeElement;
  const shutIt = back => { box.remove(); removeEventListener('pointerdown', out, true); if (back) from?.focus?.({ preventScroll: true }); }, out = x => { if (!box.contains(x.target)) shutIt(); };
  const box = h('div', { id: 'right', role: 'menu', oncontextmenu: x => x.preventDefault(), onkeydown: x => { const all = [...box.querySelectorAll('button:not(:disabled)')], at = all.indexOf(document.activeElement), to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: -1 }[x.key]; x.stopPropagation(); if (to !== undefined) { x.preventDefault(); all.at(to % all.length).focus(); } else if (x.key === 'Escape' || x.key === 'Tab') { x.preventDefault(); shutIt(true); } } }, items.map(i => i === '-' ? h('hr') : h('button', { role: 'menuitem', disabled: i[2], onclick: () => { shutIt(); i[1](); } }, i[0], i[3] && h('kbd', {}, i[3]))));
  $('world').append(box); const r = e.target.getBoundingClientRect(), x = e.clientX || r.left + 24, y = e.clientY || r.bottom; Object.assign(box.style, { left: Math.max(4, Math.min(x, innerWidth - box.offsetWidth - 4)) + 'px', top: Math.max(4, Math.min(y, innerHeight - box.offsetHeight - 4)) + 'px' }); box.querySelector('button:not(:disabled)')?.focus({ preventScroll: true }); addEventListener('pointerdown', out, true);
}
const move = (w, n) => { w.room = n; w.el.hidden = n !== room; front(last()?.id); };
const windowMenu = w => [w.el.classList.contains('away') || w.id !== last()?.id ? ['Show', () => launch(w.id)] : ['Minimize', () => away(w.id), 0, 'Ctrl+Alt+↓'], ['Maximize or restore', () => { launch(w.id); fill(w.el); }, 0, 'Ctrl+Alt+↑'], ['Left half', () => { launch(w.id); fill(w.el, 'left'); }, 0, 'Ctrl+Alt+←'], ['Right half', () => { launch(w.id); fill(w.el, 'right'); }, 0, 'Ctrl+Alt+→'], '-', ...[1, 2, 3].filter(n => n !== w.room).map(n => [`Move to desktop ${n}`, () => move(w, n)]), '-', ['Close', () => shut(w.id)]];
addEventListener('contextmenu', e => {
  const t = e.target, on = s => t.closest(s), w = [...open.values()].find(w => w.el.contains(t)); if (!S?.company || on('input,textarea,pre,.sheet,#film,#hello') || String(getSelection())) return;
  const id = on('[data-app]')?.dataset.app; if (id) return offer(e, open.has(id) ? windowMenu(open.get(id)) : [['Open', () => launch(id)]]);
  if (w && on('.win>header')) return offer(e, windowMenu(w));
  const row = on('tbody tr'); if (row) { const press = b => [b.getAttribute('aria-label') || b.title && !b.classList.contains('see') && b.title || b.textContent, () => b.click(), b.disabled], text = [...row.cells].filter(c => !c.classList.contains('acts')).map(c => c.innerText.trim().replace(/\s+/g, ' ')).filter(Boolean).join('\t');
    return offer(e, [...[...row.querySelectorAll('button:not(.see)')].map(press), '-', ...[...row.querySelectorAll('button.see')].map(b => [`${b.title}: ${b.textContent}`, () => b.click()]), '-', text && ['Copy this row', () => copy(text)]]); }
  if (on('#wall,#icons') || t.id === 'windows' || t.id === 'world') return offer(e, [['Show all windows', () => spread(true), !open.size, 'Ctrl+Alt+Tab'], ['Close all windows', () => [...open.keys()].forEach(shut), !open.size], '-', [look.theme === 'dark' ? 'Light' : 'Dark', () => setLook({ theme: look.theme === 'dark' ? 'light' : 'dark' })], ...[['hall', 'Assembly hall'], ['servers', 'Data hall'], ['plain', 'No picture']].filter(([v]) => v !== look.wallpaper).map(([v, n]) => [`Wallpaper: ${n}`, () => setLook({ wallpaper: v })])]);
});

let changes, warned; async function follow() {
  if (!document.hidden && S.company && !document.querySelector('.sheet')) try { const news = await api('/api/desk/changed'), now = JSON.stringify(news); if (news.trouble && news.trouble !== warned) toast(news.trouble + ' Open Data, Backups to try again.', true); warned = news.trouble; if (changes && now !== changes) await refresh(); changes = now; } catch { }
  setTimeout(follow, 2000);
}
/* The company's private documents */
// An answer with its sources: [12] becomes a button that opens that page with the passage marked.
function sourced(t) {
  const all = t.sources || [], number = id => all.findIndex(s => s.passage === id) + 1, open1 = s => launch('documents', { passage: s.passage });
  const text = all.length ? t.text.split(/(\s*\[\d+\])/).map(p => { const m = /\[(\d+)\]/.exec(p), s = m && all[number(+m[1]) - 1]; return s ? h('button', { class: 'cite', type: 'button', title: `${s.name}, page ${s.page}`, onclick: () => open1(s) }, String(number(s.passage))) : p; }) : [t.text];
  return [...text, all.length > 0 && h('div', { class: 'cites' }, all.map((s, i) => h('button', { type: 'button', onclick: () => open1(s) }, h('b', {}, String(i + 1)), h('span', {}, s.name), h('small', {}, `Page ${s.page}`)))),
    (t.hidden?.stays || t.hidden?.app) && h('p', { class: 'left' }, [t.hidden.stays && `${many(t.hidden.stays, 'document')} ${t.hidden.stays === 1 ? 'was' : 'were'} left out because ${t.hidden.stays === 1 ? 'it stays' : 'they stay'} on this computer.`, t.hidden.app && `${many(t.hidden.app, 'document')} ${t.hidden.app === 1 ? 'was' : 'were'} left out because this app may not read ${t.hidden.app === 1 ? 'it' : 'them'}.`].filter(Boolean).join(' '), ' ', h('button', { class: 'plain', type: 'button', onclick: () => launch('documents') }, 'Open Documents')),
    t.doubts?.length > 0 && h('div', { class: 'doubt', role: 'note' }, h('b', {}, 'Check this against the document'), t.doubts.map(d => h('p', {}, `“${d.text}” `, h('small', {}, d.why)))) ];
}
function documents(w) {
  const pickFile = h('input', { type: 'file', multiple: true, hidden: true, onchange: () => { add([...pickFile.files]); pickFile.value = ''; } }), box = h('input', { type: 'search', placeholder: 'Search every page', 'aria-label': 'Search every page', maxLength: 1000, oninput: () => { clearTimeout(wait); wait = setTimeout(look, 180); } });
  const nav = h('nav', { 'aria-label': 'Documents' }), side = h('div', { class: 'reader' }), root = h('div', { class: 'split pairs' }, nav, side); let all = { rows: [], reading: [], kinds: [] }, at, page, hits, wait, turn = 0, loaded;
  const size = b => b < 1e6 ? `${Math.max(1, Math.round(b / 1000))} KB` : `${(b / 1e6).toFixed(1)} MB`, doc = () => all.rows.find(r => r.id === at);
  async function add(files) {
    for (const f of files) { all.reading = [...all.reading, f.name]; list();
      try { const r = await fetch('/api/desk/documents', { method: 'POST', headers: { 'X-Token': token, 'X-Name': encodeURIComponent(f.name), 'Content-Type': 'application/octet-stream' }, body: f }), d = await r.json(); if (!r.ok) throw Error(d.error); all = d; await go(d.added, 1); }
      catch (e) { all.reading = all.reading.filter(n => n !== f.name); toast(`${f.name}: ${e.message}`, true); } list(); }
  }
  async function go(id, number) { return show({ document: id, page: number }); }
  async function show(what) { const mine = ++turn; try { const got = await api('/api/desk/source', what); if (mine !== turn) return; page = got; at = got.document; list(); paint(); } catch (e) { toast(e.message, true); } }
  async function look() { const mine = ++turn, text = box.value.trim(); if (!text) { hits = null; return list(); } try { const got = await api('/api/desk/find', { text }); if (mine !== turn) return; hits = got; } catch (e) { return toast(e.message, true); } list(); if (hits[0]) show({ passage: hits[0].passage }); }
  const rule = async change => { const d = doc(); try { all = await api('/api/desk/document', { id: d.id, apps: d.apps, stays: !!d.stays, ...change }); list(); paint(); } catch (e) { toast(e.message, true); paint(); } };
  function list() {
    const y = nav.scrollTop; nav.replaceChildren(...all.reading.map(n => h('div', { class: 'wait' }, h('b', {}, n), mark('warn', 'Reading…', 'pulse'))),
      ...hits ? hits.length ? hits.map(p => h('button', { 'aria-current': page?.document === p.document && page.start === p.start && page.page === p.page ? 'page' : null, onclick: () => show({ passage: p.passage }) }, h('b', {}, p.heading || p.name), h('small', { class: 'two-lines' }, p.text), h('small', {}, `${p.name}, page ${p.page}`))) : [h('p', { class: 'none' }, 'No page has this. Try other words, or a code.')]
        : all.rows.map(d => h('button', { 'aria-current': d.id === at ? 'page' : null, onclick: () => go(d.id, 1) }, h('b', {}, d.name.replace(/\.[a-z]+$/i, '')), h('small', {}, `${many(d.pages, ['.docx', '.txt', '.md', '.csv'].includes(d.kind) ? 'part' : 'page')}, ${size(d.bytes)}${d.scanned ? ', scanned' : ''}`)))); nav.scrollTop = y;
  }
  function paint() {
    const d = doc(); if (!d) return side.replaceChildren(h('div', { class: 'body' }, h('div', { class: 'empty' }, h('h1', {}, 'Ask your own documents'), h('p', { class: 'dim' }, 'Add procedures, manuals, certificates or contracts. They are read and kept on this computer. Scans work too.'), h('p', { class: 'dim' }, 'Drop files here, or choose them. PDF, Word, pictures and text.'), button('Choose files', () => pickFile.click(), 'main'))));
    const parts = page.pages, turnTo = n => go(d.id, n);
    side.replaceChildren(h('header', {}, h('div', {}, h('h1', {}, d.name), h('small', { class: 'dim' }, `Added ${new Date(d.added).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })}`)), h('span', { class: 'gap' }), h('button', { class: 'do small', disabled: page.page <= 1, onclick: () => turnTo(page.page - 1) }, 'Back'), h('span', { class: 'dim' }, `${page.page} of ${parts}`), h('button', { class: 'do small', disabled: page.page >= parts, onclick: () => turnTo(page.page + 1) }, 'Next')),
      h('div', { class: 'leaf' }, page.image ? h('img', { src: `data:image/jpeg;base64,${page.image}`, alt: page.text }) : h('div', { class: 'typed' }, page.text.slice(0, page.start), page.end > page.start && h('mark', {}, page.text.slice(page.start, page.end)), page.text.slice(page.end || 0))),
      h('footer', {}, h('label', { class: 'tick' }, h('input', { type: 'checkbox', class: 'switch', checked: !!d.stays, onchange: e => rule({ stays: e.target.checked }) }), h('span', {}, 'Stays on this computer')), h('span', { class: 'dim gap' }, d.stays ? 'Only a model that runs here can read it.' : 'A Claude model may read it when you agree to send records.'),
        button(d.apps.length ? `Read by ${d.apps.length === 1 ? APPS[d.apps[0]].name : many(d.apps.length, 'app')}` : 'Read by no app', readers, ''), button('Remove', () => sheet(w, `Remove ${d.name}?`, [], async () => { all = await api('/api/desk/remove-document', { id: d.id }); at = page = null; hits = null; box.value = ''; list(); if (all.rows[0]) go(all.rows[0].id, 1); else paint(); }, 'Remove', { show: h('p', {}, 'The file, its text and the answers that came from it are deleted here. This can’t be undone.') }), '')));
    const leaf = side.querySelector('.leaf'), seen = leaf.querySelector('mark'); if (seen) seen.scrollIntoView({ block: 'center' });
  }
  function readers() { const d = doc(), ticks = TOLD.map(a => h('label', { class: 'tick' }, h('input', { type: 'checkbox', value: a, checked: d.apps.includes(a) }), APPS[a].name)), show1 = h('div', { class: 'ticks' }, ticks); sheet(w, `Which assistants may read ${d.name}?`, [], async () => { all = await api('/api/desk/document', { id: d.id, stays: !!d.stays, apps: [...show1.querySelectorAll('input:checked')].map(i => i.value) }); list(); paint(); }, 'Save', { show: show1 }); }
  root.addEventListener('dragover', e => { if ([...e.dataTransfer.types].includes('Files')) { e.preventDefault(); root.classList.add('drop'); } }); root.addEventListener('dragleave', e => { if (!root.contains(e.relatedTarget)) root.classList.remove('drop'); }); root.addEventListener('drop', e => { e.preventDefault(); root.classList.remove('drop'); add([...e.dataTransfer.files]); });
  async function load(then) { try { all = await api('/api/desk/documents'); pickFile.accept = all.kinds.join(); list(); if (then) await show(then); else if (all.rows[0] && !page) await go(all.rows[0].id, 1); else paint(); } catch (e) { toast(e.message, true); } }
  const first = setTimeout(() => load(), 0); return { show: [h('div', { class: 'tools' }, box, h('span', { class: 'gap' }), button('Ask the assistant', () => launch('assistant', box.value.trim()), ''), button('Add files', () => pickFile.click(), 'main'), pickFile), root], go: to => { clearTimeout(first); hits = null; box.value = to.find || ''; if (to.find) return load().then(look); load(to.passage ? { passage: to.passage } : null); } };
}
/* What each answer took */
const secs = ms => ms == null ? '–' : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(ms < 10000 ? 2 : 1)} s`, dollars = v => v == null ? '–' : v && v < .01 ? `$${v.toFixed(4)}` : `$${v.toFixed(2)}`, count = v => v == null ? '–' : v.toLocaleString();
const took = t => [secs(t.total), t.input != null && `${count(t.input + (t.output || 0))} tokens`, t.cost != null && dollars(t.cost)].filter(Boolean).join(', ');
function traces(w) {
  const tabs = h('div', { class: 'tabs', role: 'tablist' }), stage = h('div', { style: 'display:contents' }); let at = 'answers', all, one, was;
  const ENDS = { done: ['ok', 'Answered'], failed: ['bad', 'Failed'], stopped: ['warn', 'Stopped'] }, STEP = { done: '', failed: 'Failed', waiting: 'Refused by the gate', stopped: 'Stopped', running: '' };
  let turn = 0; async function pick(id) { const mine = ++turn; try { const got = await api('/api/desk/trace', { id }); if (mine !== turn) return; one = got; paint(); } catch (e) { toast(e.message, true); } }
  async function rate(good) { try { all = await api('/api/desk/rate', { id: one.id, good: one.good === +good ? null : good }); one.good = all.rows.find(r => r.id === one.id)?.good; paint(); } catch (e) { toast(e.message, true); } }
  function detail() {
    if (!one) return h('div', { class: 'body' }, h('p', { class: 'none' }, 'Pick an answer.'));
    const end = Math.max(one.total, 1), share = ms => `${(ms / end * 100).toFixed(2)}%`, step = [1, 2, 5].flatMap(n => [100, 1000, 10000, 100000].map(m => n * m)).sort((a, b) => a - b).find(v => end / v <= 6) || end;
    const ticks = Array.from({ length: Math.floor(end / step) + 1 }, (_, i) => i * step);
    return h('div', { class: 'body trace' }, h('h1', {}, one.question), h('p', { class: 'dim' }, `${one.model}, ${{ cloud: 'at Anthropic', here: 'on this computer', server: 'on your server' }[one.place]}, ${new Date(one.at).toLocaleString()}`),
      h('dl', { class: 'took' }, [['Whole answer', secs(one.total)], ['First word', secs(one.first)], ['Tokens read', count(one.input)], ['From cache', count(one.cached)], ['Tokens written', count(one.output)], ['Cost', one.place === 'here' ? 'None' : one.cost == null ? 'Not known' : dollars(one.cost)]].map(([k, v]) => h('div', {}, h('dt', {}, k), h('dd', {}, v)))),
      h('div', { class: 'fall', role: 'list' }, h('div', { class: 'scale' }, h('span'), h('div', {}, ticks.map(t => h('i', { style: `left:${share(t)}` }, t ? secs(t).replace(/\.0+ /, ' ') : '0'))), h('span')), one.spans.map(s => h('details', { role: 'listitem' },
        h('summary', {}, h('span', {}, s.kind === 'model' ? 'Model' : s.label, STEP[s.state] && h('small', { class: s.state === 'failed' ? 'bad' : '' }, STEP[s.state])), h('div', { class: 'run' }, s.first != null && h('i', { class: 'wait', style: `left:${share(s.start)};width:${share(s.first - s.start)}` }), h('i', { class: s.kind === 'model' ? 'ran' : ['failed', 'waiting'].includes(s.state) ? 'refused' : 'used', style: `left:${share(s.first ?? s.start)};width:${share(s.end - (s.first ?? s.start))}` })), h('span', { class: 'num' }, secs(s.end - s.start))),
        h('div', { class: 'more' }, s.kind === 'model' ? `Waited ${s.first == null ? '–' : secs(s.first - s.start)} for the first token, then wrote ${count(s.output)} tokens${s.first != null && s.output > 1 && s.end > s.first ? ` at about ${Math.round((s.output - 1) / (s.end - s.first) * 1000)} a second` : ''}. Read ${count(s.input)} tokens${s.cached ? `, ${count(s.cached)} of them from cache` : ''}.` : [h('code', {}, `${s.server}.${s.name} ${JSON.stringify(s.arguments, null, 1)}`), s.size != null && h('p', {}, `It returned ${count(s.size)} characters.`)]))),
        one.spans.length ? h('p', { class: 'dim' }, 'The pale part of a model’s bar is the wait for its first token. Select a row for its details.') : h('p', { class: 'dim' }, 'Nothing was recorded before this answer ended.')),
      h('h3', { class: 'part' }, 'Answer'), h('p', { class: 'draft' }, one.answer || 'None'),
      h('div', { class: 'foot' }, h('span', { class: 'dim' }, 'Was it right?'), ...[[true, 'Right'], [false, 'Wrong']].map(([v, t]) => h('button', { class: 'do', 'aria-pressed': String(one.good === +v), onclick: () => rate(v) }, t)), h('span', { class: 'gap' }), button('Save for OpenTelemetry', async () => save(`trace-${one.id}.json`, JSON.stringify((await api('/api/desk/trace', { id: one.id, otlp: true })).otlp, null, 2)), '')));
  }
  const answers = () => h('div', { class: 'split pairs' }, h('nav', { 'aria-label': 'Answers' }, all.rows.map(r => h('button', { 'aria-current': r.id === one?.id ? 'page' : null, onclick: () => pick(r.id) }, h('b', {}, r.question), h('small', {}, `${new Date(r.at).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}, ${secs(r.total)}`, r.state !== 'done' && mark(...ENDS[r.state], 'gapped'))))), h('div', {}, detail()));
  const models = () => h('div', { class: 'body' }, h('p', { class: 'intro' }, 'Times are from finished answers, and the wait for a model to start counts too. Right counts only the answers that a person marked.'), h('div', { class: 'wide' }, grid([['Model', m => [m.model, h('small', {}, { cloud: 'Anthropic', here: 'This computer', server: 'Your server' }[m.place])], 'main'], ['Answers', m => count(m.answers), 'num'], ['Failed', m => m.failed || '–', 'num'], ['First word, typical', m => secs(m.first), 'num'], ['Whole answer, typical', m => secs(m.half), 'num'], ['95% within', m => m.finished < 20 ? h('span', { class: 'dim' }, 'After 20 answers') : secs(m.most), 'num'], ['Tokens read', m => count(m.input), 'num'], ['Written', m => count(m.output), 'num'], ['Cost', m => m.place === 'here' ? 'None' : dollars(m.cost), 'num'], ['Right', m => m.rated ? `${m.right} of ${m.rated}` : '–', 'num']], all.models)));
  function paint() {
    tabs.replaceChildren(...[['answers', 'Answers'], ['models', 'By model']].map(([k, t]) => h('button', { role: 'tab', 'aria-selected': String(k === at), onclick: () => { at = k; paint(); } }, t)), h('span', { class: 'gap' }), all?.rows.length ? button('Delete all', () => sheet(w, 'Delete every trace?', [], async () => { all = await api('/api/desk/traces', { yes: true }); one = null; turn++; paint(); }, 'Delete', { show: h('p', {}, 'The questions, answers and times are removed from this computer. This can’t be undone.') }), 'small') : '');
    const y = stage.querySelector('nav')?.scrollTop; stage.replaceChildren(!all ? h('p', { class: 'none' }, 'Loading…') : !all.rows.length ? h('div', { class: 'body' }, h('div', { class: 'empty' }, h('h3', {}, 'No answers yet'), h('p', { class: 'dim' }, 'Ask the assistant something. Its answer shows up here, with every step it took.'), button('Open the assistant', () => launch('assistant'), 'main'))) : at === 'models' ? models() : answers()); if (y) stage.querySelector('nav').scrollTop = y;
  }
  async function load() { try { all = await api('/api/desk/traces'); if (!one && all.rows[0]) return pick(all.rows[0].id); paint(); } catch (e) { toast(e.message, true); } }
  paint(); load(); return { show: [tabs, stage], update: () => { const now = S.assistant.busy; if (was && !now) load(); was = now; }, go: to => { if (to.id) { at = 'answers'; one = null; api('/api/desk/traces').then(d => { all = d; return pick(to.id); }).catch(e => toast(e.message, true)); } } };
}
/* One page for each kind of engineer */
function work(id) {
  const [name, line, tools] = WORK[id];
  return { show: h('div', { class: 'body work' }, h('header', {}, h('h1', {}, name), h('p', {}, line)), h('div', { class: 'kit' }, tools.map(x => {
    const t = typeof x === 'string' ? { id: x, name: APPS[x].name, about: ABOUT[x], go: () => launch(x) } : x; return h('button', { onclick: t.go }, h('img', { src: `/art/icons/${t.id}.jpg`, alt: '' }), h('span', {}, h('b', {}, t.name), h('small', {}, t.about))); }))) };
}
const ABOUT = { traces: 'Every model and tool call in an answer, with its time, tokens and cost', solve: 'Describe a problem and see what to build for it', documents: 'Private files, who may read them, and answers with their sources', permissions: 'What AI may do alone, every call it made, and Stop all AI', proof: 'The theorems behind the rules, checked again when you open it' };
/* The desktop */
const TOOLS = Object.fromEntries([
  ['compare', 'Compare models', 'Score models on questions from your own records', 'evaluation evals benchmark accuracy quality ab test', 'connections', { at: 'compare' }],
  ['models', 'Download models', 'See if a model fits this computer, then download it', 'ollama qwen llama local weights hugging face gguf', 'connections', { at: 'here' }],
  ['choose', 'Choose a model', 'Which model to start with, and the research behind it', 'research recommend papers claude', 'setup'],
  ['query', 'Query data', 'Read-only SQL on the company’s records', 'sql database sqlite export csv', 'data', 'query'],
  ['plan', 'Plan GPUs', 'How many GPUs a model needs, with vLLM, SGLang, Slurm, Kubernetes and Terraform files', 'capacity vram memory kv cache cluster deploy', 'compute', 'plan'],
  ['load', 'Load test', 'Time every token of a running server', 'latency throughput ttft itl p99 benchmark tokens', 'compute', 'test'],
  ['gpus', 'GPU machines', 'The accelerators that are here and on the network', 'nvidia metal nodes hardware fleet', 'compute', 'machines'],
  ['servers', 'Model servers', 'Use your own vLLM, SGLang or Ollama server', 'endpoint openai compatible hosting rented cloud', 'connections', { at: 'servers' }],
  ['api', 'Connect an API', 'Add an API, an MCP server or an OpenAPI file', 'mcp integration tools github rest webhook', 'connections', { at: 'add' }],
  ['access', 'App access', 'Which app may use which tool and model', 'permissions policy security governance', 'connections', { at: 'apps' }],
  ['agent', 'Set up an agent', 'Pick a model, tools, a repository and skills', 'claude code skill md repo github workflow', 'setup'],
  ['changes', 'Change history', 'Every change to the records, in a log that shows if it was altered', 'audit log hash chain', 'data', 'changes'],
  ['backups', 'Back up and restore', 'Checked copies of the company’s records', 'recovery restore disaster', 'data', 'backups'],
].map(([id, name, about, words, app, at]) => [id, { id, name, about, words, go: () => launch(app, at) }]));
// Each kind of engineer has one page with the tools of that work. Start lists everything, and the desktop holds only a few.
const WORK = {
  learning: ['Machine learning', 'Pick a model on evidence from your own data.', [TOOLS.compare, 'traces', TOOLS.query, TOOLS.models, TOOLS.choose, 'documents']],
  inference: ['Inference', 'Size it, serve it and see where every millisecond goes.', ['traces', TOOLS.load, TOOLS.plan, TOOLS.gpus, TOOLS.servers, TOOLS.models]],
  field: ['Forward deployed', 'From a problem on the floor to something that runs.', ['solve', TOOLS.api, 'documents', TOOLS.agent, TOOLS.query, 'traces']],
  security: ['Security', 'Every tool that the assistant uses goes through one gate, and the rules of that gate are proven.', ['permissions', TOOLS.access, 'documents', TOOLS.changes, 'proof', TOOLS.backups]],
};
const DESKTOP = ['overview', 'production', 'documents', 'assistant', ...Object.keys(WORK)];
const GROUPS = [['Company', ['overview', 'production', 'customers', 'orders', 'stock', 'invoices', 'documents', 'assistant']], ['Machine learning', [TOOLS.compare, TOOLS.query, TOOLS.models, TOOLS.choose]], ['Inference', ['traces', TOOLS.load, TOOLS.plan, TOOLS.gpus, TOOLS.servers]], ['Forward deployed', ['solve', TOOLS.api, TOOLS.agent]], ['Security', ['permissions', TOOLS.access, 'proof', TOOLS.changes, TOOLS.backups]], ['System', ['connections', 'compute', 'data', 'accounts', 'setup']]];
const entry = id => h('button', { 'data-app': id, onclick: () => launch(id) }, tile(APPS[id]), h('span', {}, APPS[id].name));
function dock() { $('dock').replaceChildren(...[...open.values()].filter(w => w.room === room).map(w => { const front = w.el.classList.contains('front') && !w.el.classList.contains('away'); return h('button', { 'data-app': w.id, title: APPS[w.id].name, 'aria-pressed': String(front), class: front ? 'front' : '', onclick: () => front ? away(w.id) : launch(w.id) }, tile(APPS[w.id]), h('span', {}, APPS[w.id].name)); })); rooms(); if (S.company) localStorage.setItem('windows', JSON.stringify([...open.keys()])); }
function tray() { const n = S.assistant?.cards.filter(c => c.state === 'waiting').length || 0; $('tray').className = n ? 'waiting' : ''; $('tray').hidden = !S.company; $('tray').replaceChildren(h('span', {}, n ? `${n} to approve` : 'No approvals waiting')); $('tray').onclick = () => launch(n ? 'assistant' : 'permissions'); }
function menu() {
  const box = $('menu'), on = box.hidden; box.hidden = !on; $('start').setAttribute('aria-expanded', on); if (!on) return;
  const grid = h('div', { class: 'groups' }), fits = (x, words) => words.toLowerCase().split(/\s+/).every(w => (typeof x === 'string' ? APPS[x].name : `${x.name} ${x.about} ${x.words}`).toLowerCase().includes(w));
  const fill = words => grid.replaceChildren(...(S.company ? GROUPS : [['', ['setup']]]).map(([name, all]) => [name, name.toLowerCase().includes(words.trim().toLowerCase()) ? all : all.filter(x => fits(x, words.trim()))]).filter(([, all]) => all.length).map(group)), find = h('input', { type: 'search', placeholder: 'Find an app or tool', 'aria-label': 'Find an app or tool', style: 'width:100%', oninput: () => fill(find.value), onkeydown: e => e.key === 'Enter' && grid.querySelector('button')?.click() });
  fill(''); box.replaceChildren(find, grid, h('footer', {}, h('span', { class: 'dim' }, S.company?.name || 'RattleOS'), h('button', { class: 'plain', onclick: () => { menu(); film(); } }, 'Play the film'))); find.focus();
}
function hello() {
  const name = h('input', { required: true, maxLength: 80, autocomplete: 'organization' }), currency = h('select', {}, S.currencies.map(c => h('option', {}, c))), tax = h('input', { inputMode: 'decimal', value: '0' }), role = h('select', {}, Object.entries(ROLES).map(([v, [t]]) => h('option', { value: v }, t))), error = h('p', { class: 'error', role: 'alert' }); let sample = true;
  const go = async e => { e.preventDefault(); const body = { name: name.value, currency: currency.value, tax: tax.value || '0', sample }; try { S = await api('/api/desk/start', body); await setLook({ overview: ROLES[role.value][1] }).catch(() => {}); $('hello').hidden = true; ready(); launch('overview'); } catch (x) { error.textContent = x.message; } };
  $('hello').replaceChildren(h('form', { onsubmit: go }, h('h1', {}, 'Welcome. What\'s your company called?'), h('label', {}, 'Company name', name), h('label', {}, 'What will you use it for first?', role), h('div', { class: 'pair' }, h('label', {}, 'Currency', currency), h('label', {}, 'Sales tax, in percent', tax)), error, h('div', { class: 'ends' }, h('button', { class: 'do', type: 'button', onclick: e => { sample = false; e.target.form.requestSubmit(); sample = true; } }, 'Start empty'), h('button', { class: 'do main' }, 'Start with example records')), h('p', { class: 'dim' }, 'Example records are made up, so you can try everything. Your records stay on this computer.'))); $('hello').hidden = false; if ($('film').hidden) name.focus();
}
// Without the key nothing can be shown, so the page says what to do and stays that way.
function locked() {
  if ($('lock')) return; const link = h('input', { required: true, autocomplete: 'off', spellcheck: false, placeholder: 'http://127.0.0.1:…/#…' }), error = h('p', { class: 'error', role: 'alert' });
  const go = e => { e.preventDefault(); const key = link.value.trim().split('#')[1]; if (!key) { error.textContent = 'Paste the whole link, with the part after #.'; return; } localStorage.setItem('token', key); location.reload(); };
  $('hello').replaceChildren(h('form', { id: 'lock', onsubmit: go }, h('h1', {}, 'Open RattleOS with its link'), h('p', {}, 'Each time RattleOS starts, it makes a new private link. Your records are safe. This page is only from an earlier start.'), h('p', {}, 'Open RattleOS.command again, or paste the link from its window here.'), h('label', {}, 'Link', link), error, h('div', { class: 'ends' }, h('button', { class: 'do main' }, 'Open')))); $('hello').hidden = false;
}
// The desktop and Start hold the same groups. A tool opens its own page of an app.
const group = ([name, all]) => h('section', { 'aria-label': name }, h('h3', {}, name), all.map(x => typeof x === 'string' ? entry(x) : tool(x)));
const tool = t => h('button', { title: t.about, 'data-tool': t.id, onclick: t.go }, h('img', { class: 'thing', src: `/art/icons/${t.id}.jpg`, alt: '', draggable: false }), h('span', {}, t.name));
function ready() { if (S.company) seek(); $('icons').replaceChildren(...(S.company ? DESKTOP.map(entry) : [])); dock(); tray(); }
function film() {
  const box = $('film'), v = box.querySelector('video'), end = () => { if (box.classList.contains('over')) return; box.classList.add('over'); document.body.classList.remove('opening'); removeEventListener('keydown', end); setTimeout(() => { box.hidden = true; v.pause(); }, 1100); $('hello').querySelector('input')?.focus(); };
  if (calm) return; box.classList.remove('over'); box.hidden = false; document.body.classList.add('opening'); v.onended = v.onerror = end; v.src ||= '/art/film.mp4'; v.currentTime = 0; v.play().catch(end); box.querySelector('button').onclick = end; addEventListener('keydown', end);
}
$('start').onclick = () => { panelShut(); menu(); }; const manual = window.rattleManualOnly === true, cmd = /Mac/.test(navigator.platform) ? '⌘' : 'Ctrl+';
$('quick').onclick = () => { if (!$('panel').hidden) return panelShut(); if (!$('menu').hidden) menu(); $('panel').hidden = false; $('quick').setAttribute('aria-expanded', 'true'); panel(); api('/api/desk/controls').then(s => { system = s; quick(); if (!$('panel').hidden) panel(); }).catch(() => {}); }; $('spread').append(icon('M3 6h8v6H3zM13 6h8v6h-8zM8 15h8v5H8z')); $('spread').onclick = () => spread(!$('windows').classList.contains('spread'));
addEventListener('pointerdown', e => { if (!$('panel').hidden && !e.target.closest('#panel,#quick')) panelShut(); if (!$('menu').hidden && !e.target.closest('#menu,#start')) menu(); }); addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); return seekOpen(); } if (e.ctrlKey && e.altKey) { const w = last(), side = { ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'all' }[e.key]; if (/^Digit[123]$/.test(e.code)) { e.preventDefault(); return enter(+e.code[5]); } if (w && side) { e.preventDefault(); return fill(w.el, side); } if (w && e.key === 'ArrowDown') { e.preventDefault(); return away(w.id); } if (e.key === 'Tab') { e.preventDefault(); return spread(!$('windows').classList.contains('spread')); } }
  if (e.key === 'Escape') { panelShut(); seekShut(); if (!$('menu').hidden) menu(); else spread(false); } });
const tick = () => { const n = new Date(); $('clock').textContent = `${n.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })}  ${n.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })}`; }; tick(); setInterval(tick, 5000);
// How the desktop looks comes from desktop.json, which people can also edit by hand.
let look = { theme: 'dark', density: 'compact', wallpaper: 'hall', overview: ['production', 'dispatch', 'stock', 'stops', 'invoices', 'calls'] };
function wear() { for (const k of ['theme', 'density', 'wallpaper']) document.documentElement.dataset[k] = look[k]; for (const w of open.values()) { const f = w.el.querySelector('iframe'); if (f?.contentDocument) f.contentDocument.documentElement.dataset.theme = look.theme; } }
async function setLook(change) { const { file, error, ...now } = look; look = await api('/api/desk/look', { ...now, ...change }); wear(); if (S.company) for (const w of open.values()) w.update(); if (!$('panel').hidden) panel(); }
if (!sessionStorage.getItem('seen')) { sessionStorage.setItem('seen', '1'); film(); }
Promise.all([refresh(), api('/api/desk/look').then(l => { look = l; if (l.error) toast(l.error, true); }).catch(() => {})]).then(() => { wear(); let was; try { was = JSON.parse(localStorage.getItem('windows')); } catch { was = null; } ready(); if (!S.company) hello(); else for (const id of (Array.isArray(was) ? was : ['overview']).filter(id => APPS[id])) launch(id); api('/api/desk/controls').then(s => { system = s; quick(); }).catch(() => {}); }).catch(e => { dock(); toast(e.message, true); });
follow();

