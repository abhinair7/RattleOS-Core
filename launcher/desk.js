// The RattleOS desktop: windows, and the business apps in them. Records reach the page only as text, never as HTML.
'use strict';
if (location.hash.length > 1) { sessionStorage.setItem('token', location.hash.slice(1)); history.replaceState(null, '', location.pathname); }
const token = sessionStorage.getItem('token') || '', $ = id => document.getElementById(id), calm = matchMedia('(prefers-reduced-motion:reduce)').matches;
let S = {}, layer = 10;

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
const tile = app => h('span', { class: 'tile' }, icon(app.icon));
async function api(path, body) {
  const r = await fetch(path, { method: body ? 'POST' : 'GET', headers: { 'X-Token': token }, body: body && JSON.stringify(body) }).catch(() => { throw Error('RattleOS isn\'t running any more. Start it again, then reload this page.'); });
  if (r.status === 403) throw Error('Open the link that RattleOS printed when it started.');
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
const button = (text, go, kind = 'small') => h('button', { class: 'do ' + kind, type: 'button', onclick: async e => { const b = e.currentTarget; b.disabled = true; try { await go(); } finally { b.disabled = false; } } }, text);

/* Windows */
const open = new Map();
const LINES = { min: 'M5 13h14', max: 'M6 6h12v12H6z', close: 'M6 6l12 12M18 6L6 18' };
function launch(id, go) {
  $('menu').hidden = true; $('start').setAttribute('aria-expanded', 'false'); spread(false);
  let w = open.get(id); const app = APPS[id];
  if (!w) {
    const el = h('section', { class: 'win', 'aria-label': app.name, tabIndex: -1 }), stage = $('windows').getBoundingClientRect(), n = open.size % 5;
    const width = Math.min(app.size[0], stage.width - 170), height = Math.min(app.size[1], stage.height - 40);
    Object.assign(el.style, { width: width + 'px', height: height + 'px', left: Math.max(140, (stage.width - width) / 2 + n * 30) + 'px', top: Math.max(14, Math.min((stage.height - height) / 2 + n * 26 - 20, stage.height - height - 10)) + 'px' });
    const head = h('header', {}, h('h2', {}, app.name), h('button', { title: 'Minimize', 'aria-label': 'Minimize', onclick: () => away(id) }, icon(LINES.min)), h('button', { class: 'size', title: 'Maximize', 'aria-label': 'Maximize', onclick: () => fill(el) }, icon(LINES.max)), h('button', { title: 'Close', 'aria-label': 'Close', onclick: () => shut(id) }, icon(LINES.close)));
    el.append(head, h('div', { class: 'grip' })); w = { el, id, update: () => {} }; open.set(id, w);
    const parts = app.make(w); el.insertBefore(h('div', { style: 'display:contents' }, parts.show), el.lastChild); w.update = parts.update || w.update; w.go = parts.go;
    drag(head, el, false); drag(el.lastChild, el, true); head.ondblclick = e => e.target.closest('button') || fill(el);
    el.addEventListener('pointerdown', () => { if ($('windows').classList.contains('spread')) spread(false); front(id); }, true); $('windows').append(el); w.update();
  }
  w.el.classList.remove('away'); front(id); w.el.focus({ preventScroll: true }); if (go && w.go) w.go(go); dock();
}
function front(id) { for (const w of open.values()) w.el.classList.toggle('front', w.id === id); const w = open.get(id); if (w) w.el.style.zIndex = ++layer; dock(); }
const last = () => [...open.values()].filter(w => !w.el.classList.contains('away')).sort((a, b) => b.el.style.zIndex - a.el.style.zIndex)[0];
function away(id) { const el = open.get(id).el, from = el.getBoundingClientRect(), to = $('dock').querySelector(`[data-app=${id}]`)?.getBoundingClientRect(); if (to) el.style.setProperty('--dx', to.left + to.width / 2 - from.left - from.width / 2 + 'px'); el.classList.add('away'); const next = last(); front(next?.id); }
function shut(id) { const el = open.get(id).el; open.get(id).closed?.(); open.delete(id); front(last()?.id); if (calm) return el.remove(); el.animate([{}, { opacity: 0, transform: 'perspective(1300px) translate3d(0,50px,-380px) rotateX(18deg)' }], { duration: 260, easing: 'ease-in', fill: 'forwards' }).onfinish = () => el.remove(); }
function place(el, l, t, w, hh) { el.classList.add('resized'); Object.assign(el.style, { left: l + 'px', top: t + 'px', width: w + 'px', height: hh + 'px' }); setTimeout(() => el.classList.remove('resized'), 420); }
function fill(el, side) {
  const b = $('windows').getBoundingClientRect(), now = [el.offsetLeft, el.offsetTop, el.offsetWidth, el.offsetHeight];
  if (el.was && !side) { place(el, ...el.was); el.was = null; return; }
  el.was ||= now; if (side === 'left') place(el, 0, 0, b.width / 2, b.height); else if (side === 'right') place(el, b.width / 2, 0, b.width / 2, b.height); else place(el, 0, 0, b.width, b.height);
}
function drag(handle, el, size) {
  handle.addEventListener('pointerdown', e => {
    if (e.target.closest('button') || e.button) return; handle.setPointerCapture(e.pointerId); const x = e.clientX, y = e.clientY; let l = el.offsetLeft, t = el.offsetTop, w = el.offsetWidth, hh = el.offsetHeight, moved = false;
    const b = $('windows').getBoundingClientRect();
    const move = m => { if (!moved && Math.hypot(m.clientX - x, m.clientY - y) < 4) return;
      if (!moved) { moved = true; el.classList.add('moving'); if (el.was && !size) { [, , w, hh] = el.was; el.was = null; l = x - w / 2; el.style.width = w + 'px'; el.style.height = hh + 'px'; } }
      if (size) { el.style.width = Math.max(340, w + m.clientX - x) + 'px'; el.style.height = Math.max(240, hh + m.clientY - y) + 'px'; }
      else { el.style.left = Math.min(Math.max(l + m.clientX - x, 90 - w), b.width - 90) + 'px'; el.style.top = Math.min(Math.max(t + m.clientY - y, 0), b.height - 56) + 'px'; } };
    const done = m => { handle.removeEventListener('pointermove', move); el.classList.remove('moving'); if (!moved || size) return; if (m.clientX < 8) fill(el, 'left'); else if (m.clientX > innerWidth - 8) fill(el, 'right'); else if (m.clientY < 5) fill(el, 'all'); };
    handle.addEventListener('pointermove', move); handle.addEventListener('lostpointercapture', done, { once: true });
  });
}
// Every open window at once, side by side on an arc.
function spread(on) {
  const box = $('windows'), all = [...open.values()].map(w => w.el); box.classList.toggle('spread', on && all.length > 0); if (!on) return;
  if (!all.length) return toast('No windows are open.'); all.forEach(el => el.classList.remove('away'));
  const b = box.getBoundingClientRect(), across = all.length < 4 ? all.length : Math.ceil(all.length / 2), down = Math.ceil(all.length / across), wide = b.width * .86 / across, high = b.height * .92 / down;
  all.forEach((el, i) => { const r = Math.floor(i / across), inRow = Math.min(across, all.length - r * across), at = i % across - (inRow - 1) / 2, s = Math.min(.8, wide * .92 / el.offsetWidth, high * .9 / el.offsetHeight);
    for (const [k, v] of Object.entries({ sx: b.width / 2 + at * wide - el.offsetLeft - el.offsetWidth / 2 + 'px', sy: b.height / 2 + (r - (down - 1) / 2) * high - el.offsetTop - el.offsetHeight * (1 - s / 2) + 'px', sz: '0px', ry: at / across * -34 + 'deg', ss: s })) el.style.setProperty('--' + k, v); });
}

/* Pieces that the apps share */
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
    const words = box.value.toLowerCase().trim(), found = rows().filter(r => (!pick || filters[pick.value](r)) && search(r).toLowerCase().includes(words)), y = body.scrollTop;
    body.replaceChildren(found.length ? h('table', {}, h('thead', {}, h('tr', {}, columns.map(([t, , c]) => h('th', { class: c }, t)))), h('tbody', {}, found.map(r => h('tr', {}, columns.map(([, cell, c]) => h('td', { class: c }, cell(r))))))) : h('p', { class: 'none' }, words || rows().length ? 'Nothing matches.' : nothing)); body.scrollTop = y;
  }
  return { show: [h('div', { class: 'tools' }, box, pick, tools), body], update, go: k => { if (pick && filters[k]) { pick.value = k; box.value = ''; update(); } } };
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
const ORDER = { open: ['warn', 'To ship'], shipped: ['ok', 'Shipped'], cancelled: ['', 'Cancelled'] }, BILL = { paid: ['ok', 'Paid'], due: ['', 'Due'], overdue: ['bad', 'Overdue'] };

/* The apps */
const APPS = {
  overview: { name: 'Overview', size: [940, 640], icon: 'M4 19V11M10 19V5M16 19v-6M21 19H3', make() {
    const body = h('div', { class: 'body' });
    return { show: body, update() {
      const s = S.summary, most = Math.max(1, ...s.sales_by_month.map(m => m.total)), name = m => new Date(m + '-01T00:00').toLocaleDateString(undefined, { month: 'short' });
      const fact = (value, text, app, go, more = '') => h('button', { class: more, onclick: () => launch(app, go) }, h('b', { class: 'figure' }, value), h('span', {}, text)), late = h('i'); late.style.width = (s.unpaid ? s.overdue / s.unpaid * 100 : 0) + '%'; late.hidden = !s.overdue;
      const jobs = [...s.overdue_invoices.map(i => ['bad', `Invoice ${i.id} is overdue`, `${i.customer}, ${money(i.total)}`, 'Mark paid', () => act('mark_paid', { invoice: i.id })]), ...s.to_ship.map(o => ['warn', `Ship order ${o.id}`, o.customer, 'Ship', () => act('ship_order', { order: o.id })]), ...s.low_stock.map(p => ['warn', `${p.name} is running low`, `${p.stock} left`, 'Update', () => { launch('stock'); stockForm(open.get('stock'), p); }])];
      body.replaceChildren(h('div', { class: 'lead' }, h('div', { class: 'owed' }, fact(money(s.unpaid), 'Unpaid invoices', 'invoices', 'Unpaid'), h('div', { class: 'late' }, late), h('button', { onclick: () => launch('invoices', 'Overdue') }, s.overdue ? mark('bad', `${money(s.overdue)} is overdue`) : mark('ok', 'Nothing is overdue'))), fact(s.to_ship.length, 'Orders to ship', 'orders', 'To ship'), fact(s.low_stock.length, 'Products running low', 'stock', 'Running low')),
        h('div', { class: 'two' }, h('div', {}, h('h3', {}, 'What needs you'), jobs.length ? jobs.map(([c, t, d, b, go]) => h('div', { class: 'todo' }, h('div', {}, mark(c, t), h('small', {}, d)), button(b, go))) : h('p', { class: 'dim' }, 'Nothing right now.')),
          h('div', {}, h('h3', {}, 'Orders by month'), h('div', { class: 'chart' }, s.sales_by_month.map((m, i) => { const bar = h('i'); bar.style.height = m.total / most * 80 + '%'; return h('div', { class: i === 5 ? 'now' : '', tabIndex: 0, role: 'img', 'aria-label': `${name(m.month)}: ${money(m.total)}` }, h('b', {}, money(m.total)), bar); })), h('div', { class: 'months' }, s.sales_by_month.map(m => h('span', {}, name(m.month)))))));
    } };
  } },
  customers: { name: 'Customers', size: [900, 600], icon: 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20c.3-4 3-6 6.500-6s6.200 2 6.500 6M16 4.500a3.500 3.500 0 0 1 0 6.500M18 14.500c2 .8 3.300 2.600 3.500 5.500', make: w => list(w, () => S.customers, c => `${c.name} ${c.contact} ${c.email}`, [
    ['Customer', c => [c.name, h('small', {}, c.contact)], 'main'], ['Email', c => c.email, 'hide'], ['Phone', c => c.phone, 'hide'], ['Orders', c => c.orders, 'num hide'], ['Owes', c => c.owes ? money(c.owes) : '–', 'num'], ['', c => button('New order', () => orderForm(w, c.name)), 'acts']], 'No customers yet. Add one, or import a CSV file.',
    [load('customers', 'name, contact, email, phone'), button('Add customer', () => sheet(w, 'Add a customer', [['name', 'Company name', { required: true }], ['contact', 'Person'], ['email', 'Email', { type: 'email' }], ['phone', 'Phone']], v => call('add_customer', v), 'Add'), 'main')]) },
  orders: { name: 'Orders', size: [920, 600], icon: 'M3 7.500l9-4.500 9 4.500v9L12 21l-9-4.500zM3 7.500l9 4.500 9-4.500M12 12v9', make: w => list(w, () => S.orders, o => `${o.id} ${o.customer} ${o.lines.map(l => l.product).join(' ')}`, [
    ['Order', o => o.id, 'id'], ['Customer', o => [o.customer, h('small', {}, o.lines.map(l => `${l.quantity} × ${l.product}`).join(', '))], 'main'], ['Date', o => day(o.day), 'date hide'], ['Status', o => mark(...ORDER[o.status])], ['Total', o => money(o.total), 'num'],
    ['', o => [o.status === 'open' && !o.invoice && button('Cancel', () => act('cancel_order', { order: o.id })), o.status === 'open' && button('Ship', () => act('ship_order', { order: o.id })), o.status !== 'cancelled' && !o.invoice && button('Invoice', () => act('create_invoice', { order: o.id }))], 'acts']], 'No orders yet.',
    [button('New order', () => orderForm(w), 'main')], { 'All orders': () => true, 'To ship': o => o.status === 'open', Shipped: o => o.status === 'shipped', Cancelled: o => o.status === 'cancelled' }) },
  stock: { name: 'Stock', size: [860, 670], icon: 'M4 10l8-6 8 6v10H4zM8 20v-7h8v7M8 16.500h8', make: w => list(w, () => S.products, p => `${p.name} ${p.sku}`, [
    ['Product', p => [p.name, h('small', {}, p.sku)], 'main'], ['Price', p => money(p.price), 'num'], ['In stock', p => p.low ? mark('warn', `${p.stock}, running low`) : p.stock, 'num'], ['Warn at', p => p.reorder, 'num hide'], ['', p => button('Update', () => stockForm(w, p)), 'acts']], 'No products yet. Add one, or import a CSV file.',
    [load('products', 'name, price, sku, stock, reorder'), button('Add product', () => sheet(w, 'Add a product', [['name', 'Name', { required: true }], ['price', 'Price each', { required: true, inputMode: 'decimal' }], ['sku', 'Code'], ['stock', 'How many there are', { type: 'number', min: 0 }], ['reorder_at', 'Warn when it drops to', { type: 'number', min: 0 }]], v => call('add_product', v), 'Add'), 'main')], { 'All products': () => true, 'Running low': p => p.low }) },
  invoices: { name: 'Invoices', size: [920, 600], icon: 'M6 3h9l4 4v14l-3-1.700L13 21l-3-1.700L7 21l-1-.6zM9 9h6M9 13h7M9 16.500h4', make: w => list(w, () => S.invoices, i => `${i.id} ${i.customer}`, [
    ['Invoice', i => i.id, 'id'], ['Customer', i => [i.customer, h('small', {}, `For order ${i.order}`)], 'main'], ['Due', i => day(i.due), 'date hide'], ['Status', i => mark(...BILL[i.status])], ['Total', i => money(i.total), 'num'], ['', i => [button('Print', () => invoicePaper(i)), !i.paid && button('Mark paid', () => act('mark_paid', { invoice: i.id }))], 'acts']], 'No invoices yet. Create one from an order.', [],
    { 'All invoices': () => true, Unpaid: i => !i.paid, Overdue: i => i.status === 'overdue', Paid: i => i.paid }) },
  assistant: { name: 'Assistant', size: [660, 680], icon: 'M12 3l1.900 5.600L19.500 10.500l-5.600 1.900L12 18l-1.900-5.600L4.500 10.500l5.600-1.900zM19 16v4M17 18h4', make: assistant },
  permissions: { name: 'Permissions', size: [740, 660], icon: 'M12 3l8 3v5.500c0 4.700-3.300 8-8 9.500-4.700-1.500-8-4.800-8-9.500V6zM8.500 12l2.500 2.500 4.500-5', make: permissions },
  setup: { name: 'AI setup', size: [1180, 760], icon: 'M12 8.500a3.500 3.500 0 1 0 0 7 3.500 3.500 0 0 0 0-7zM12 2.500v3M12 18.500v3M2.500 12h3M18.500 12h3M5.300 5.300l2.100 2.100M16.600 16.600l2.100 2.100M18.700 5.300l-2.100 2.100M7.400 16.600l-2.100 2.100', make: () => ({ show: h('iframe', { src: '/setup', title: 'AI setup' }) }) },
};
const stockForm = (w, p) => sheet(w, `${p.name}: how many are there now?`, [['stock', 'In stock', { type: 'number', min: 0, value: p.stock, required: true }]], v => call('set_stock', { product: p.name, stock: v.stock }), 'Save');

function assistant(w) {
  const chat = h('div', { class: 'chat', 'aria-live': 'polite' }), box = h('input', { placeholder: 'Ask about your business, or ask for something to be done', 'aria-label': 'Your question' }), model = h('select', { 'aria-label': 'Model', onchange: () => { localStorage.setItem('model', model.value); update(); } });
  const agree = h('input', { type: 'checkbox' }), consent = h('label', {}, agree, 'Send the records it needs to Anthropic. This can cost money.'), where = h('span'), send = h('button', { class: 'do main' }, 'Ask'); let seen = '', timer;
  const words = { name: 'Name', contact: 'Person', email: 'Email', phone: 'Phone', customer: 'Customer', order: 'Order', invoice: 'Invoice', product: 'Product', stock: 'New stock', price: 'Price', sku: 'Code', reorder_at: 'Warn at', due_in_days: 'Due in days', lines: 'Products' };
  const value = v => Array.isArray(v) ? v.map(l => `${l.quantity} × ${l.product}`).join(', ') : typeof v === 'object' ? JSON.stringify(v) : String(v);
  async function ask(text) { try { S.assistant = await api('/api/desk/ask', { text, model: model.value, consent: agree.checked }); box.value = ''; update(); watch(); } catch (e) { toast(e.message, true); } }
  async function decide(id, approve) { try { S.assistant = await api('/api/desk/decide', { id, approve }); await refresh(); } catch (e) { toast(e.message, true); } }
  async function watch() { clearTimeout(timer); if (!open.has('assistant')) return; try { S.assistant = await api('/api/desk/assistant'); } catch (e) { return toast(e.message, true); } update(); tray(); if (S.assistant.busy) timer = setTimeout(watch, 700); }
  function update() {
    const a = S.assistant, state = JSON.stringify([a.chat, a.cards, a.busy]);
    if (model.options.length !== a.models.length) { model.replaceChildren(...a.models.map(m => h('option', { value: m.id }, m.cloud ? m.label : `${m.label}, on this computer`))); const kept = localStorage.getItem('model'); if (a.models.some(m => m.id === kept)) model.value = kept; }
    const chosen = a.models.find(m => m.id === model.value); consent.hidden = !chosen?.cloud; where.hidden = !chosen || chosen.cloud; where.textContent = `Your records stay on this computer.${chosen?.slow ? ' An answer can take minutes here.' : ''}`; send.disabled = a.busy || !chosen;
    if (!chosen) { where.hidden = false; where.textContent = 'The assistant needs Claude Code, and a model in Ollama or a Claude account.'; }
    if (state === seen) return; seen = state;
    const step = { running: ['warn', 'pulse'], waiting: ['warn', ''], failed: ['bad', ''], done: ['ok', ''] };
    chat.replaceChildren(...a.chat.map(t => h('div', { class: `said ${t.who} ${t.failed ? 'error' : ''}` }, t.steps?.length ? h('div', { class: 'steps' }, t.steps.map(s => mark(step[s.state][0], s.state === 'waiting' ? `${s.label}: needs you` : s.label, step[s.state][1]))) : null, t.text || (t.who === 'assistant' ? mark('warn', 'Working…', 'pulse') : ''))),
      ...a.cards.filter(c => c.state === 'waiting' || c.state === 'running').map(c => h('div', { class: 'card', role: 'group', 'aria-label': c.label }, h('b', {}, `${c.label}?`), c.about && h('p', {}, c.about), h('dl', {}, Object.entries(c.arguments).flatMap(([k, v]) => [h('dt', {}, words[k] || k), h('dd', {}, value(v))])), h('p', { class: 'dim' }, 'Rattle blocked this until you decide. Approving allows exactly this, once.'), h('div', { class: 'ends' }, button('Decline', () => decide(c.id, false), ''), button('Approve', () => decide(c.id, true), 'main')))));
    if (!a.chat.length) chat.append(h('div', { class: 'idle' }, h('h3', {}, 'What would you like to know?'), h('p', { class: 'dim' }, 'It can look things up by itself. Anything that changes your records waits for your approval.'), h('div', { class: 'ideas' }, ['Who owes us money?', 'What should we reorder?', 'Invoice the newest order that has none'].map(q => h('button', { class: 'do small', onclick: () => ask(q) }, q)))));
    chat.scrollTop = chat.scrollHeight;
  }
  watch(); return { update, show: [chat, h('form', { class: 'ask', onsubmit: e => { e.preventDefault(); if (box.value.trim()) ask(box.value); } }, box, send, h('div', { class: 'more' }, model, consent, where))] };
}
function permissions(w) {
  const body = h('div', { class: 'body' }), past = h('div', { class: 'past' });
  async function set(name, on) { try { S.permissions = await api('/api/desk/allow', { tools: S.permissions.filter(p => p.name === name ? on : p.allowed).map(p => p.name) }); } catch (e) { toast(e.message, true); } update(); }
  const row = p => h('label', { class: 'perm' }, h('input', { type: 'checkbox', class: 'switch', checked: p.allowed, onchange: e => set(p.name, e.target.checked) }), h('span', {}, h('b', {}, p.label), h('small', {}, p.about)), p.allowed ? mark('ok', 'Allowed') : mark('warn', p.changes ? 'Asks you first' : 'Blocked'));
  async function history() { try { const calls = await api('/api/desk/history'); past.replaceChildren(...calls.length ? calls.map(c => h('div', { class: 'todo' }, h('div', {}, c.label, h('small', {}, new Date(c.when).toLocaleString())), mark(...{ done: ['ok', 'Allowed'], blocked: ['warn', 'Blocked'], failed: ['bad', 'Allowed, but failed'] }[c.outcome]))) : [h('p', { class: 'dim' }, 'The assistant hasn\'t done anything yet.')]); } catch (e) { past.textContent = e.message; } }
  function update() { const y = body.scrollTop; body.replaceChildren(h('p', { class: 'intro' }, 'This is what the assistant may do by itself. The Rattle rule decides about every call, and the words on the right are its answers. People who use this desktop aren\'t limited by it.'), h('h3', { class: 'part' }, 'Look things up'), ...S.permissions.filter(p => !p.changes).map(row), h('h3', { class: 'part' }, 'Change your records'), ...S.permissions.filter(p => p.changes).map(row), h('h3', { class: 'part' }, 'What it did'), past); body.scrollTop = y; history(); }
  return { show: body, update };
}

/* The desktop */
const entry = id => h('button', { 'data-app': id, onclick: () => launch(id) }, tile(APPS[id]), h('span', {}, APPS[id].name));
function dock() { $('dock').replaceChildren(...(S.company ? Object.keys(APPS) : ['setup']).map(id => { const w = open.get(id), front = w?.el.classList.contains('front') && !w.el.classList.contains('away'); return h('button', { 'data-app': id, title: APPS[id].name, 'aria-label': APPS[id].name, class: w ? front ? 'open front' : 'open' : '', onclick: () => front ? away(id) : launch(id) }, tile(APPS[id])); })); }
function tray() { const n = S.assistant?.cards.filter(c => c.state === 'waiting').length || 0; $('tray').className = n ? 'waiting' : ''; $('tray').replaceChildren(icon(APPS.permissions.icon), h('span', {}, n ? `${n} to approve` : 'Protected')); $('tray').onclick = () => launch(n ? 'assistant' : 'permissions'); }
function menu() {
  const box = $('menu'), on = box.hidden; box.hidden = !on; $('start').setAttribute('aria-expanded', on); if (!on) return;
  const grid = h('div', {}), fill = words => grid.replaceChildren(...(S.company ? Object.keys(APPS) : ['setup']).filter(id => APPS[id].name.toLowerCase().includes(words.toLowerCase())).map(entry)), find = h('input', { type: 'search', placeholder: 'Find an app', 'aria-label': 'Find an app', style: 'width:100%', oninput: () => fill(find.value), onkeydown: e => e.key === 'Enter' && grid.firstChild?.click() });
  fill(''); box.replaceChildren(find, grid, h('footer', {}, h('span', { class: 'dim' }, S.company?.name || 'RattleOS'), h('button', { class: 'plain', onclick: () => { menu(); film(); } }, 'Play the opening'))); find.focus();
}
function hello() {
  const name = h('input', { required: true, maxLength: 80, autocomplete: 'organization' }), currency = h('select', {}, S.currencies.map(c => h('option', {}, c))), tax = h('input', { inputMode: 'decimal', value: '0' }), error = h('p', { class: 'error', role: 'alert' }); let sample = true;
  const go = async e => { e.preventDefault(); try { S = await api('/api/desk/start', { name: name.value, currency: currency.value, tax: tax.value || '0', sample }); $('hello').hidden = true; ready(); launch('overview'); } catch (x) { error.textContent = x.message; } };
  $('hello').replaceChildren(h('form', { onsubmit: go }, h('h1', {}, 'Welcome. What\'s your company called?'), h('label', {}, 'Company name', name), h('div', { class: 'pair' }, h('label', {}, 'Currency', currency), h('label', {}, 'Sales tax, in percent', tax)), error, h('div', { class: 'ends' }, h('button', { class: 'do', onclick: () => sample = false }, 'Start empty'), h('button', { class: 'do main', onclick: () => sample = true }, 'Start with example records')), h('p', { class: 'dim' }, 'Example records are made up, so you can try everything. Your records stay on this computer.'))); $('hello').hidden = false; if ($('film').hidden) name.focus();
}
function ready() { $('icons').replaceChildren(...(S.company ? Object.keys(APPS).map(entry) : [])); dock(); tray(); }
function film() {
  const box = $('film'), v = box.querySelector('video'), end = () => { if (box.classList.contains('over')) return; box.classList.add('over'); document.body.classList.remove('opening'); removeEventListener('keydown', end); setTimeout(() => { box.hidden = true; v.pause(); }, 1100); $('hello').querySelector('input')?.focus(); };
  if (calm) return; box.classList.remove('over'); box.hidden = false; document.body.classList.add('opening'); v.onended = v.onerror = end; v.src ||= '/art/film.mp4'; v.currentTime = 0; v.play().catch(end); box.querySelector('button').onclick = end; addEventListener('keydown', end);
}
$('start').append(icon('M12 2.500l3.500 7v7l3 3.500h-13l3-3.500v-7zM12 9v3M10 20v1.500M14 20v1.500'), h('span', {}, 'Start')); $('start').onclick = menu; $('spread').append(icon('M3 6h8v6H3zM13 6h8v6h-8zM8 15h8v5H8z')); $('spread').onclick = () => spread(!$('windows').classList.contains('spread'));
addEventListener('pointerdown', e => { if (!$('menu').hidden && !e.target.closest('#menu,#start')) menu(); }); addEventListener('keydown', e => { if (e.key === 'Escape') { if (!$('menu').hidden) menu(); else spread(false); } });
const tick = () => { const n = new Date(); $('clock').textContent = `${n.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })}\n${n.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}`; }; tick(); setInterval(tick, 5000);
// The hall turns a little with the pointer.
if (!calm) { let x = 0, y = 0, a = 0, b = 0, live = false; const step = () => { a += (x - a) * .06; b += (y - b) * .06; $('wall').style.transform = `translate3d(${-a * 1.3}%,${-b * 1.1}%,0) rotateY(${a * 1.6}deg) rotateX(${-b * 1.1}deg) scale(1.03)`; live = Math.hypot(x - a, y - b) > .002; if (live) requestAnimationFrame(step); }; addEventListener('pointermove', e => { x = e.clientX / innerWidth - .5; y = e.clientY / innerHeight - .5; if (!live) { live = true; requestAnimationFrame(step); } }); }
if (!sessionStorage.getItem('seen')) { sessionStorage.setItem('seen', '1'); film(); }
refresh().then(() => { ready(); if (!S.company) hello(); else if (innerWidth > 760) launch('overview'); }).catch(e => { dock(); toast(e.message, true); });
