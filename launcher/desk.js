// The RattleOS desktop: windows, and the business apps in them. Records reach the page only as text, never as HTML.
'use strict';
if (location.hash.length > 1) { sessionStorage.setItem('token', location.hash.slice(1)); history.replaceState(null, '', location.pathname); }
const token = sessionStorage.getItem('token') || '', $ = id => document.getElementById(id), calm = matchMedia('(prefers-reduced-motion:reduce)').matches;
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
const tile = app => h('span', { class: `tile t-${app.kind || 'system'}` }, icon(app.icon));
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
  let w = open.get(id); const app = APPS[id]; seekShut(); if (w && w.room !== room) enter(w.room);
  if (!w) {
    const el = h('section', { class: 'win', 'aria-label': app.name, tabIndex: -1 }), stage = $('windows').getBoundingClientRect(), n = open.size % 5;
    const width = Math.min(app.size[0], stage.width - 170), height = Math.min(app.size[1], stage.height - 40);
    Object.assign(el.style, { width: width + 'px', height: height + 'px', left: Math.max(140, (stage.width - width) / 2 + n * 30) + 'px', top: Math.max(14, Math.min((stage.height - height) / 2 + n * 26 - 20, stage.height - height - 10)) + 'px' });
    const head = h('header', {}, h('h2', {}, app.name), h('button', { title: 'Minimize', 'aria-label': 'Minimize', onclick: () => away(id) }, icon(LINES.min)), h('button', { class: 'size', title: 'Maximize', 'aria-label': 'Maximize', onclick: () => fill(el) }, icon(LINES.max)), h('button', { title: 'Close', 'aria-label': 'Close', onclick: () => shut(id) }, icon(LINES.close)));
    el.append(head, h('div', { class: 'grip' })); w = { el, id, room, update: () => {} }; open.set(id, w);
    const parts = app.make(w); el.insertBefore(h('div', { style: 'display:contents' }, parts.show), el.lastChild); w.update = parts.update || w.update; w.go = parts.go;
    drag(head, el, false); drag(el.lastChild, el, true); head.ondblclick = e => e.target.closest('button') || fill(el);
    el.addEventListener('pointerdown', () => { if ($('windows').classList.contains('spread')) spread(false); front(id); }, true); $('windows').append(el); w.update();
  }
  w.el.classList.remove('away'); front(id); w.el.focus({ preventScroll: true }); if (go && w.go) w.go(go); dock();
}
function front(id) { for (const w of open.values()) w.el.classList.toggle('front', w.id === id); const w = open.get(id); if (w) w.el.style.zIndex = ++layer; $('ask').classList.toggle('under', !!last()); dock(); }
const last = () => [...open.values()].filter(w => w.room === room && !w.el.classList.contains('away')).sort((a, b) => b.el.style.zIndex - a.el.style.zIndex)[0];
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
// Three desktops, each with its own windows.
function enter(n) { const side = n > room ? 1 : -1; if (n === room) return; spread(false); room = n; for (const w of open.values()) { w.el.hidden = w.room !== n; if (!w.el.hidden && !calm) w.el.animate([{ translate: side * 34 + 'vw 0', opacity: 0 }, {}], { duration: 420, easing: 'cubic-bezier(.2,.8,.2,1)' }); } front(last()?.id); }
function rooms() { $('rooms').replaceChildren(...[1, 2, 3].map(n => h('button', { title: `Desktop ${n} (Ctrl+Alt+${n})`, 'aria-label': `Desktop ${n}`, 'aria-pressed': String(n === room), class: [...open.values()].some(w => w.room === n) ? 'used' : '', onclick: () => enter(n) }, h('i')))); }
// Every open window at once, side by side on an arc.
function spread(on) {
  const box = $('windows'), all = [...open.values()].filter(w => w.room === room).map(w => w.el); box.classList.toggle('spread', on && all.length > 0); if (!on) return;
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
const ORDER = { open: ['warn', 'To ship'], shipped: ['ok', 'Shipped'], cancelled: ['', 'Cancelled'] }, BILL = { paid: ['ok', 'Paid'], due: ['', 'Due'], overdue: ['bad', 'Overdue'] };

/* The apps */
const APPS = {
  overview: { name: 'Overview', kind: 'money', size: [940, 640], icon: 'M4 19V11M10 19V5M16 19v-6M21 19H3', make() {
    const body = h('div', { class: 'body' });
    return { show: body, update() {
      const s = S.summary, most = Math.max(1, ...s.sales_by_month.map(m => m.total)), name = m => new Date(m + '-01T00:00').toLocaleDateString(undefined, { month: 'short' });
      const fact = (value, text, app, go, more = '') => h('button', { class: more, onclick: () => launch(app, go) }, h('b', { class: 'figure' }, value), h('span', {}, text)), late = h('i'); late.style.width = (s.unpaid ? s.overdue / s.unpaid * 100 : 0) + '%'; late.hidden = !s.overdue;
      const bills = s.overdue_invoices.map(i => ['bad', `Invoice ${i.id} is overdue`, `${i.customer}, ${money(i.total)}`, 'Mark paid', () => act('mark_paid', { invoice: i.id })]), jobs = [...s.stopped_machines.map(m => ['bad', `${m.name} has stopped`, m.stopped, 'It’s running', () => act('restart_machine', { machine: m.id })]), ...s.late_work_orders.map(j => ['warn', `Work order ${j.id} is late`, `${j.good} of ${j.quantity} × ${j.product}`, 'Open', () => launch('production')]), ...s.to_ship.map(o => ['warn', `Ship order ${o.id}`, o.customer, 'Ship', () => act('ship_order', { order: o.id })]), ...s.low_stock.map(p => ['warn', `${p.name} is running low`, `${p.stock} left`, 'Update', () => { launch('stock'); stockForm(open.get('stock'), p); }]), ...bills];
      body.replaceChildren(h('div', { class: 'lead' }, h('div', { class: 'owed' }, fact(money(s.unpaid), 'Unpaid invoices', 'invoices', 'Unpaid'), h('div', { class: 'late' }, late), h('button', { onclick: () => launch('invoices', 'Overdue') }, s.overdue ? mark('bad', `${money(s.overdue)} is overdue`) : mark('ok', 'Nothing is overdue'))), fact(s.stopped_machines.length, s.stopped_machines.length === 1 ? 'Machine stopped' : 'Machines stopped', 'production'), fact(s.to_ship.length, 'Orders to ship', 'orders', 'To ship'), fact(s.low_stock.length, 'Products running low', 'stock', 'Running low')),
        h('div', { class: 'two' }, h('div', {}, h('h3', {}, 'What needs you'), jobs.length ? jobs.map(([c, t, d, b, go]) => h('div', { class: 'todo' }, h('div', {}, mark(c, t), h('small', {}, d)), button(b, go))) : h('p', { class: 'dim' }, 'Nothing right now.')),
          h('div', {}, h('h3', {}, 'Orders by month'), h('div', { class: 'chart' }, s.sales_by_month.map((m, i) => { const bar = h('i'); bar.style.height = m.total / most * 80 + '%'; return h('div', { class: i === 5 ? 'now' : '', tabIndex: 0, role: 'img', 'aria-label': `${name(m.month)}: ${money(m.total)}` }, h('b', {}, money(m.total)), bar); })), h('div', { class: 'months' }, s.sales_by_month.map(m => h('span', {}, name(m.month)))))));
    } };
  } },
  solve: { name: 'Solve a problem', kind: 'ai', size: [960, 720], icon: 'M9 18h6M10 21h4M12 3a6 6 0 0 0-3.600 10.800c.7.5 1.100 1.300 1.100 2.200h5c0-.9.4-1.700 1.100-2.200A6 6 0 0 0 12 3z', make: solver },
  production: { name: 'Production', kind: 'floor', size: [1020, 700], icon: 'M3 20V10l5 3.500V10l5 3.500V10l5 3.500V20zM18 13V4h3v16M7 17h2M12 17h2', make: production },
  customers: { name: 'Customers', kind: 'people', size: [900, 600], icon: 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20c.3-4 3-6 6.500-6s6.200 2 6.500 6M16 4.500a3.500 3.500 0 0 1 0 6.500M18 14.500c2 .8 3.300 2.600 3.500 5.500', make: w => list(w, () => S.customers, c => `${c.name} ${c.contact} ${c.email}`, [
    ['Customer', c => [c.name, h('small', {}, c.contact)], 'main'], ['Email', c => c.email, 'hide'], ['Phone', c => c.phone, 'hide'], ['Orders', c => c.orders, 'num hide'], ['Owes', c => c.owes ? money(c.owes) : '–', 'num'], ['', c => button('New order', () => orderForm(w, c.name)), 'acts']], 'No customers yet. Add one, or import a CSV file.',
    [load('customers', 'name, contact, email, phone'), button('Add customer', () => sheet(w, 'Add a customer', [['name', 'Company name', { required: true }], ['contact', 'Person'], ['email', 'Email', { type: 'email' }], ['phone', 'Phone']], v => call('add_customer', v), 'Add'), 'main')]) },
  orders: { name: 'Orders', kind: 'people', size: [920, 600], icon: 'M3 7.500l9-4.500 9 4.500v9L12 21l-9-4.500zM3 7.500l9 4.500 9-4.500M12 12v9', make: w => list(w, () => S.orders, o => `${o.id} ${o.customer} ${o.lines.map(l => l.product).join(' ')}`, [
    ['Order', o => o.id, 'id'], ['Customer', o => [o.customer, h('small', {}, o.lines.map(l => `${l.quantity} × ${l.product}`).join(', '))], 'main'], ['Date', o => day(o.day), 'date hide'], ['Status', o => mark(...ORDER[o.status])], ['Total', o => money(o.total), 'num'],
    ['', o => [o.status === 'open' && !o.invoice && button('Cancel', () => act('cancel_order', { order: o.id })), o.status === 'open' && button('Ship', () => act('ship_order', { order: o.id })), o.status !== 'cancelled' && !o.invoice && button('Invoice', () => act('create_invoice', { order: o.id }))], 'acts']], 'No orders yet.',
    [button('New order', () => orderForm(w), 'main')], { 'All orders': () => true, 'To ship': o => o.status === 'open', Shipped: o => o.status === 'shipped', Cancelled: o => o.status === 'cancelled' }) },
  stock: { name: 'Stock', kind: 'floor', size: [860, 670], icon: 'M4 10l8-6 8 6v10H4zM8 20v-7h8v7M8 16.500h8', make: w => list(w, () => S.products, p => `${p.name} ${p.sku}`, [
    ['Product', p => [p.name, h('small', {}, p.sku)], 'main'], ['Price', p => money(p.price), 'num'], ['In stock', p => p.low ? mark('warn', `${p.stock}, running low`) : p.stock, 'num'], ['Warn at', p => p.reorder, 'num hide'], ['', p => button('Update', () => stockForm(w, p)), 'acts']], 'No products yet. Add one, or import a CSV file.',
    [load('products', 'name, price, sku, stock, reorder'), button('Add product', () => sheet(w, 'Add a product', [['name', 'Name', { required: true }], ['price', 'Price each', { required: true, inputMode: 'decimal' }], ['sku', 'Code'], ['stock', 'How many there are', { type: 'number', min: 0 }], ['reorder_at', 'Warn when it drops to', { type: 'number', min: 0 }]], v => call('add_product', v), 'Add'), 'main')], { 'All products': () => true, 'Running low': p => p.low }) },
  invoices: { name: 'Invoices', kind: 'money', size: [920, 600], icon: 'M6 3h9l4 4v14l-3-1.700L13 21l-3-1.700L7 21l-1-.6zM9 9h6M9 13h7M9 16.500h4', make: w => list(w, () => S.invoices, i => `${i.id} ${i.customer}`, [
    ['Invoice', i => i.id, 'id'], ['Customer', i => [i.customer, h('small', {}, `For order ${i.order}`)], 'main'], ['Due', i => day(i.due), 'date hide'], ['Status', i => mark(...BILL[i.status])], ['Total', i => money(i.total), 'num'], ['', i => [button('Print', () => invoicePaper(i)), !i.paid && button('Mark paid', () => act('mark_paid', { invoice: i.id }))], 'acts']], 'No invoices yet. Create one from an order.', [],
    { 'All invoices': () => true, Unpaid: i => !i.paid, Overdue: i => i.status === 'overdue', Paid: i => i.paid }) },
  assistant: { name: 'Assistant', kind: 'ai', size: [660, 680], icon: 'M12 3l1.900 5.600L19.500 10.500l-5.600 1.900L12 18l-1.900-5.600L4.500 10.500l5.600-1.900zM19 16v4M17 18h4', make: assistant },
  permissions: { name: 'Permissions', size: [740, 660], icon: 'M12 3l8 3v5.500c0 4.700-3.300 8-8 9.500-4.700-1.500-8-4.800-8-9.500V6zM8.500 12l2.500 2.500 4.500-5', make: permissions },
  accounts: { name: 'Accounts', size: [820, 660], icon: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.500 20.500c.5-4 3.500-6 7.500-6s7 2 7.500 6', make: accounts },
  setup: { name: 'AI setup', size: [1180, 760], icon: 'M12 8.500a3.500 3.500 0 1 0 0 7 3.500 3.500 0 0 0 0-7zM12 2.500v3M12 18.500v3M2.500 12h3M18.500 12h3M5.300 5.300l2.100 2.100M16.600 16.600l2.100 2.100M18.700 5.300l-2.100 2.100M7.400 16.600l-2.100 2.100', make: () => ({ show: h('iframe', { src: '/setup', title: 'AI setup' }) }) },
};
const stockForm = (w, p) => sheet(w, `${p.name}: how many are there now?`, [['stock', 'In stock', { type: 'number', min: 0, value: p.stock, required: true }]], v => call('set_stock', { product: p.name, stock: v.stock }), 'Save');

function production(w) {
  const body = h('div', { class: 'body' });
  const since = m => { const n = Math.max(0, Math.round((Date.now() - new Date(m.since)) / 60000)); return n < 60 ? `${n} min` : n < 2880 ? `${Math.floor(n / 60)} h ${n % 60} min` : `${Math.floor(n / 1440)} days`; };
  const bar = (j, late) => { const i = h('i', { class: 'done' + (late ? ' late' : ''), role: 'img', 'aria-label': `${j.good} of ${j.quantity} made` }); i.style.setProperty('--fit', j.good / j.quantity * 100 + '%'); return i; };
  const parts = j => sheet(w, `Work order ${j.id}: how many were made?`, [['good', `Good parts, ${j.quantity - j.good} to go`, { type: 'number', min: 0, max: j.quantity - j.good, required: true, value: j.quantity - j.good }], ['scrap', 'Scrapped parts', { type: 'number', min: 0, value: 0 }]], v => call('report_output', { work_order: j.id, good: v.good, scrap: v.scrap || 0 }), 'Save');
  const stop = m => sheet(w, `Why did ${m.name} stop?`, [['reason', 'Reason', { required: true, list: 'reasons', maxLength: 200 }]], v => call('stop_machine', { machine: m.id, reason: v.reason }), 'Save', { show: h('datalist', { id: 'reasons' }, [...new Set(S.stops.map(s => s.reason))].map(r => h('option', { value: r }))) });
  const plan = () => sheet(w, 'New work order', [['product', 'Product', { choices: S.products.map(p => p.name) }], ['quantity', 'How many', { type: 'number', min: 1, required: true }], ['machine', 'Machine', { choices: S.machines.map(m => m.name) }], ['due', 'Needed by', { type: 'date', required: true }]], v => call('create_work_order', v), 'Create');
  return { show: [h('div', { class: 'tools' }, h('span', { style: 'flex:1' }), button('Add machine', () => sheet(w, 'Add a machine', [['name', 'Name', { required: true, maxLength: 60 }], ['kind', 'What it is', { placeholder: 'Such as 5-axis mill', maxLength: 60 }]], v => call('add_machine', v), 'Add'), ''), button('New work order', () => S.machines.length && S.products.length ? plan() : toast('Add a machine and a product first.'), 'main')), body], update() {
    const y = body.scrollTop, on = { running: ['ok', 'Running'], stopped: ['bad', 'Stopped'], free: ['', 'Free'] };
    body.replaceChildren(S.machines.length ? h('div', { class: 'floor' }, S.machines.map(m => h('div', { class: 'unit ' + m.status }, h('header', {}, h('div', {}, h('b', {}, m.name), h('small', {}, m.kind)), mark(...on[m.status])),
      m.stopped ? h('div', {}, m.stopped, h('small', {}, `For ${since(m)}`)) : m.job ? h('div', {}, m.job.product, h('small', {}, `${m.job.good} of ${m.job.quantity} made`), bar(m.job)) : h('small', {}, 'No work order'),
      h('div', { class: 'ends' }, m.stopped ? [button('Find the cause', () => solveFor(`${m.name} keeps stopping. The reason given is "${m.stopped}". Find out why.`)), button('It’s running', () => act('restart_machine', { machine: m.id }))] : [m.job && button('Parts made', () => parts(m.job)), button('It stopped', () => stop(m))])))) : h('p', { class: 'none' }, 'No machines yet. Add the first one.'),
      h('h3', {}, 'Work orders'), S.work_orders.length ? h('table', {}, h('thead', {}, h('tr', {}, [['Order', 'id'], ['Product', 'main'], ['Made', ''], ['Scrap', 'num hide'], ['Needed by', 'date hide'], ['Status', ''], ['', 'acts']].map(([t, c]) => h('th', { class: c }, t)))), h('tbody', {}, S.work_orders.map(j => h('tr', {}, h('td', { class: 'id' }, j.id), h('td', { class: 'main' }, j.product, h('small', {}, j.machine)), h('td', {}, h('small', {}, `${j.good} of ${j.quantity}`), bar(j, j.status === 'late')), h('td', { class: 'num hide' }, j.scrap), h('td', { class: 'date hide' }, day(j.due)), h('td', {}, mark(...{ late: ['bad', 'Late'], open: ['warn', 'In work'], finished: ['ok', 'Finished'] }[j.status])), h('td', { class: 'acts' }, !j.finished && button('Parts made', () => parts(j))))))) : h('p', { class: 'none' }, 'No work orders yet.')); body.scrollTop = y;
  } };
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
    foot.hidden = true; body.replaceChildren(h('form', { class: 'idle', style: 'max-width:560px;padding-top:9vh', onsubmit: e => { e.preventDefault(); if (box.value.trim()) go(box.value); } }, h('h3', {}, 'What’s the problem?'), h('p', { class: 'dim' }, 'Say it as you would to a colleague. You’ll see the best way to solve it, whether that is a page, an app, a workflow, an agent or a connection, and why.'), h('div', { style: 'display:flex;gap:8px' }, box, h('button', { class: 'do main' }, 'Solve')), h('div', { class: 'ideas' }, IDEAS.map(i => h('button', { class: 'do small', type: 'button', onclick: () => go(i) }, i)))));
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
    writer.hidden = draft?.busy; writer.replaceChildren(...(m ? [model, button(draft ? 'Write it again' : 'Write the full plan', write, ''), m.cloud && h('label', {}, agree, 'Send this text to Anthropic. This can cost money.')] : ['This needs Claude Code, and a model in Ollama or a Claude account.']).filter(Boolean));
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
  const card = (name, note, go) => h('button', { class: 'place', onclick: go }, h('i', { 'aria-hidden': 'true' }, name[0].toUpperCase()), h('span', {}, h('b', {}, name), note));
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
  const words = text.toLowerCase().trim(), all = []; if (!words) return all; const has = s => words.split(/\s+/).every(w => s.toLowerCase().includes(w));
  const add = (sign, name, note, go) => all.push({ sign, name, note, go });
  for (const [id, app] of Object.entries(APPS)) if (has(app.name)) add(id, app.name, 'App', () => launch(id));
  for (const [name, app, act] of [['New order', 'orders', () => orderForm(open.get('orders'))], ['Report parts made', 'production'], ['Record a machine stop', 'production'], ['Add a customer', 'customers'], ['Add a product', 'stock']]) if (has(name)) add(app, name, 'Action', () => { launch(app); act?.(); });
  for (const [name, id] of [['Wi-Fi settings wifi internet network', 'wifi'], ['Bluetooth settings headphones', 'bluetooth'], ['Sound settings volume speaker', 'sound'], ['Display settings screen brightness', 'display'], ['Battery settings power', 'battery'], ['Printer settings print scanner', 'printers']]) if (has(name)) add(SIGNS.plug, name.split(' settings')[0] + ' settings', 'This computer', () => control({ what: 'settings', value: id }));
  for (const c of S.customers.filter(c => has(`${c.name} ${c.contact}`)).slice(0, 3)) add('customers', c.name, `Customer, ${c.orders} orders`, () => launch('customers', { find: c.name }));
  for (const p of S.products.filter(p => has(`${p.name} ${p.sku}`)).slice(0, 3)) add('stock', p.name, `${p.stock} in stock`, () => launch('stock', { find: p.name }));
  for (const m of S.machines.filter(m => has(`${m.name} ${m.kind}`)).slice(0, 3)) add('production', m.name, { running: 'Running', stopped: `Stopped: ${m.stopped}`, free: 'Free' }[m.status], () => launch('production'));
  const solve = { sign: 'solve', name: `Solve: ${text}`, note: 'Find out what to build for it', go: () => solveFor(text) }, asks = { sign: 'assistant', name: `Ask: ${text}`, note: 'The assistant answers from your records', go: () => launch('assistant', text) };
  const question = /^(who|what|which|how (many|much)|when|where|do we|is |are |show|list)\b/i.test(text) || /\?$/.test(text); all.splice(7);
  return all.length && words.split(/\s+/).length < 4 ? [...all, solve, asks] : question ? [asks, solve, ...all] : [solve, asks, ...all];
}
function seek() {
  const box = h('input', { placeholder: 'What do you want to get done?', 'aria-label': 'Search, ask or describe a problem', role: 'combobox', 'aria-controls': 'found', 'aria-expanded': 'false', autocomplete: 'off', maxLength: 4000, oninput: () => { picked = 0; show(); }, onkeydown: e => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { if (results.length) { e.preventDefault(); picked = (picked + (e.key === 'ArrowDown' ? 1 : -1) + results.length) % results.length; show(); } } else if (e.key === 'Enter') { e.preventDefault(); run(results[picked]); } else if (e.key === 'Escape') { e.stopPropagation(); if (box.value) { box.value = ''; show(); } else { seekShut(); box.blur(); } } } });
  const list = h('div', { id: 'found', role: 'listbox', hidden: true }); const run = r => { if (!r) return; box.value = ''; show(); seekShut(); r.go(); };
  function show() { results = S.company ? find(box.value) : []; list.hidden = !results.length; box.setAttribute('aria-expanded', String(!list.hidden)); list.replaceChildren(...results.map((r, i) => h('button', { role: 'option', id: 'r' + i, tabIndex: -1, 'aria-selected': String(i === picked), onpointermove: () => { if (picked !== i) { picked = i; list.querySelectorAll('button').forEach((b, n) => b.setAttribute('aria-selected', String(n === i))); } }, onclick: () => run(r) }, APPS[r.sign] ? tile(APPS[r.sign]) : h('span', { class: 'tile' }, icon(r.sign)), h('span', {}, h('b', {}, r.name), h('small', {}, r.note)), i === picked ? h('kbd', {}, 'Enter') : ''))); if (results.length) box.setAttribute('aria-activedescendant', 'r' + picked); else box.removeAttribute('aria-activedescendant'); list.children[picked]?.scrollIntoView({ block: 'nearest' }); }
  $('ask').replaceChildren(h('div', { class: 'field' }, icon('M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM16 16l4.500 4.500'), box, h('button', { 'aria-label': 'Go', onclick: () => results.length ? run(results[picked]) : box.focus() }, icon('M12 19V5M6 11l6-6 6 6'))), list, h('div', { id: 'hints' }, IDEAS.map(i => h('button', { onclick: () => solveFor(i) }, i)))); $('ask').hidden = false;
}
function seekOpen() { if (!S.company) return; $('menu').hidden = $('panel').hidden = true; if (last()) { $('ask').classList.add('over'); $('shade').hidden = false; } $('ask').querySelector('input').focus(); }
function seekShut() { $('ask').classList.remove('over'); $('shade').hidden = true; }

/* Wi-Fi, Bluetooth, sound and battery. No AI is involved. */
let system;
async function control(body) { try { const said = await api('/api/desk/controls', body); if (said.battery !== undefined) { system = said; quick(); if (!$('panel').hidden) panel(); } } catch (e) { toast(e.message, true); } }
const WAVES = 'M2.500 9a14 14 0 0 1 19 0M5.800 12.500a9 9 0 0 1 12.400 0M9 16a4.500 4.500 0 0 1 6 0M12 19.500h.01', BLUE = 'M7 7.500l10 9-5 4.500V3l5 4.500-10 9', LOUD = 'M4 9.500v5h3.500L12 19V5L7.500 9.500zM15.500 9a4 4 0 0 1 0 6M18 6.500a8 8 0 0 1 0 11', CELL = 'M3 8h15v8H3zM21 11v2';
function quick() { const q = $('quick'), w = system.wifi, s = system.sound, b = system.battery; q.hidden = false; const i = (p, off) => { const e = icon(p); if (off) e.setAttribute('class', 'off'); return e; }; q.replaceChildren(...[w && i(WAVES, !w.on), s && i(LOUD, s.muted || !s.volume), b && h('span', { style: 'display:flex;gap:6px;align-items:center' }, icon(CELL), b.percent + '%')].filter(Boolean)); if (!q.childNodes.length) q.append(i(APPS.setup.icon)); }
function panel() {
  const { wifi, bluetooth, sound, battery } = system, pad = (sign, name, note, on, go) => h('button', { class: 'pad' + (on ? ' on' : ''), 'aria-pressed': on == null ? null : String(on), onclick: go }, h('i', {}, icon(sign)), h('span', {}, h('b', {}, name), h('small', {}, note))), settings = id => () => control({ what: 'settings', value: id });
  const out = h('output', {}, sound ? sound.volume + '%' : ''), range = sound && h('input', { type: 'range', min: 0, max: 100, value: sound.muted ? 0 : sound.volume, 'aria-label': 'Volume', oninput: () => { out.textContent = range.value + '%'; range.style.setProperty('--at', range.value + '%'); }, onchange: () => control({ what: 'volume', value: +range.value }) }); if (range) range.style.setProperty('--at', range.value + '%');
  $('panel').replaceChildren(...[h('div', { class: 'pads' }, wifi ? pad(WAVES, 'Wi‑Fi', wifi.on ? 'On' : 'Off', wifi.on, () => control({ what: 'wifi', value: !wifi.on })) : pad(WAVES, 'Network', 'Open settings', null, settings('wifi')),
    pad(BLUE, 'Bluetooth', !bluetooth ? 'Open settings' : !bluetooth.on ? 'Off' : bluetooth.count ? `${bluetooth.count} connected` : 'On', !!bluetooth?.on, bluetooth?.switch ? () => control({ what: 'bluetooth', value: !bluetooth.on }) : settings('bluetooth')),
    pad('M4 5h16v11H4zM9 20h6M12 16v4', 'Display', 'Open settings', null, settings('display')), pad('M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5', 'Full screen', document.fullscreenElement ? 'On' : 'Off', !!document.fullscreenElement, async () => { try { await (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()); } catch { toast('This window can’t fill the screen.'); } panel(); }),
    pad(APPS.accounts.icon, 'Accounts', 'Claude, email and more', null, () => { panelShut(); launch('accounts'); }), pad('M7 8V3h10v5M6 17H3V8h18v9h-3M7 14h10v7H7z', 'Printers', 'Open settings', null, settings('printers'))),
    range && h('div', { class: 'slide' }, icon(LOUD), range, out), battery && h('button', { class: 'pad', onclick: settings('battery') }, h('i', {}, icon(CELL)), h('span', {}, h('b', {}, `${battery.percent}%`), h('small', {}, battery.charging ? 'Plugged in' : 'On battery')))].filter(Boolean));
}
const panelShut = () => { $('panel').hidden = true; $('quick').setAttribute('aria-expanded', 'false'); };

function assistant(w) {
  const chat = h('div', { class: 'chat', 'aria-live': 'polite' }), box = h('input', { placeholder: 'Ask about your business, or ask for something to be done', 'aria-label': 'Your question' }), model = h('select', { 'aria-label': 'Model', onchange: () => { localStorage.setItem('model', model.value); update(); } });
  const agree = h('input', { type: 'checkbox' }), consent = h('label', {}, agree, 'Send the records it needs to Anthropic. This can cost money.'), where = h('span'), send = h('button', { class: 'do main' }, 'Ask'); let seen = '', timer;
  const models = () => S.assistant.models;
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
      ...a.cards.filter(c => c.state === 'waiting' || c.state === 'running').map(c => h('div', { class: 'card', role: 'group', 'aria-label': c.label }, h('b', {}, `${c.label}?`), h('dl', {}, c.details.flatMap(([k, v], i) => [h('dt', {}, i && c.details[i - 1][0] === k ? '' : k), h('dd', {}, v)])), h('p', { class: 'dim' }, 'Rattle blocked this until you decide. Approving allows exactly this, once.'), h('div', { class: 'ends' }, button('Decline', () => decide(c.id, false), ''), button('Approve', () => decide(c.id, true), 'main')))));
    if (!a.chat.length) chat.append(h('div', { class: 'idle' }, h('h3', {}, 'What would you like to know?'), h('p', { class: 'dim' }, 'It can look things up by itself. Anything that changes your records waits for your approval.'), h('div', { class: 'ideas' }, ['Who owes us money?', 'What should we reorder?', 'Invoice the newest order that has none'].map(q => h('button', { class: 'do small', onclick: () => ask(q) }, q)))));
    chat.scrollTop = chat.scrollHeight;
  }
  watch(); return { update, go: text => { box.value = text; box.focus(); if (!models().find(m => m.id === model.value)?.cloud || agree.checked) ask(text); }, show: [chat, h('form', { class: 'ask', onsubmit: e => { e.preventDefault(); if (box.value.trim()) ask(box.value); } }, box, send, h('div', { class: 'more' }, model, consent, where))] };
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
function dock() { $('dock').replaceChildren(...(S.company ? Object.keys(APPS) : ['setup']).map(id => { const w = open.get(id), front = w?.el.classList.contains('front') && !w.el.classList.contains('away'); return h('button', { 'data-app': id, title: APPS[id].name, 'aria-label': APPS[id].name, class: w ? front ? 'open front' : 'open' : '', onclick: () => front ? away(id) : launch(id) }, tile(APPS[id])); })); rooms(); }
function tray() { const n = S.assistant?.cards.filter(c => c.state === 'waiting').length || 0; $('tray').className = n ? 'waiting' : ''; $('tray').replaceChildren(icon(APPS.permissions.icon), h('span', {}, n ? `${n} to approve` : 'Protected')); $('tray').onclick = () => launch(n ? 'assistant' : 'permissions'); }
function menu() {
  const box = $('menu'), on = box.hidden; box.hidden = !on; $('start').setAttribute('aria-expanded', on); if (!on) return;
  const grid = h('div', {}), fill = words => grid.replaceChildren(...(S.company ? Object.keys(APPS) : ['setup']).filter(id => APPS[id].name.toLowerCase().includes(words.toLowerCase())).map(entry)), find = h('input', { type: 'search', placeholder: 'Find an app', 'aria-label': 'Find an app', style: 'width:100%', oninput: () => fill(find.value), onkeydown: e => e.key === 'Enter' && grid.firstChild?.click() });
  fill(''); box.replaceChildren(find, grid, h('footer', {}, h('span', { class: 'dim' }, S.company?.name || 'RattleOS'), h('button', { class: 'plain', onclick: () => { menu(); film(); } }, 'Play the opening'))); find.focus();
}
function hello() {
  const name = h('input', { required: true, maxLength: 80, autocomplete: 'organization' }), currency = h('select', {}, S.currencies.map(c => h('option', {}, c))), tax = h('input', { inputMode: 'decimal', value: '0' }), error = h('p', { class: 'error', role: 'alert' }); let sample = true;
  const go = async e => { e.preventDefault(); try { S = await api('/api/desk/start', { name: name.value, currency: currency.value, tax: tax.value || '0', sample }); $('hello').hidden = true; ready(); } catch (x) { error.textContent = x.message; } };
  $('hello').replaceChildren(h('form', { onsubmit: go }, h('h1', {}, 'Welcome. What\'s your company called?'), h('label', {}, 'Company name', name), h('div', { class: 'pair' }, h('label', {}, 'Currency', currency), h('label', {}, 'Sales tax, in percent', tax)), error, h('div', { class: 'ends' }, h('button', { class: 'do', onclick: () => sample = false }, 'Start empty'), h('button', { class: 'do main', onclick: () => sample = true }, 'Start with example records')), h('p', { class: 'dim' }, 'Example records are made up, so you can try everything. Your records stay on this computer.'))); $('hello').hidden = false; if ($('film').hidden) name.focus();
}
function ready() { if (S.company) seek(); $('icons').replaceChildren(...(S.company ? Object.keys(APPS).map(entry) : [])); dock(); tray(); }
function film() {
  const box = $('film'), v = box.querySelector('video'), end = () => { if (box.classList.contains('over')) return; box.classList.add('over'); document.body.classList.remove('opening'); removeEventListener('keydown', end); setTimeout(() => { box.hidden = true; v.pause(); }, 1100); $('hello').querySelector('input')?.focus(); };
  if (calm) return; box.classList.remove('over'); box.hidden = false; document.body.classList.add('opening'); v.onended = v.onerror = end; v.src ||= '/art/film.mp4'; v.currentTime = 0; v.play().catch(end); box.querySelector('button').onclick = end; addEventListener('keydown', end);
}
$('start').append(icon('M12 2.500l3.500 7v7l3 3.500h-13l3-3.500v-7zM12 9v3M10 20v1.500M14 20v1.500'), h('span', {}, 'Start')); $('start').onclick = () => { panelShut(); menu(); }; const cmd = /Mac/.test(navigator.platform) ? '⌘' : 'Ctrl+'; $('seek').title = `Search or ask (${cmd}K)`; $('seek').setAttribute('aria-label', 'Search or ask'); $('seek').append(icon('M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM16 16l4.500 4.500')); $('seek').onclick = seekOpen; $('shade').onclick = seekShut;
$('quick').onclick = () => { if (!$('panel').hidden) return panelShut(); if (!$('menu').hidden) menu(); $('panel').hidden = false; $('quick').setAttribute('aria-expanded', 'true'); panel(); api('/api/desk/controls').then(s => { system = s; quick(); if (!$('panel').hidden) panel(); }).catch(() => {}); }; $('spread').append(icon('M3 6h8v6H3zM13 6h8v6h-8zM8 15h8v5H8z')); $('spread').onclick = () => spread(!$('windows').classList.contains('spread'));
addEventListener('pointerdown', e => { if (!$('panel').hidden && !e.target.closest('#panel,#quick')) panelShut(); if (!$('menu').hidden && !e.target.closest('#menu,#start')) menu(); }); addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); return seekOpen(); } if (e.ctrlKey && e.altKey) { const w = last(), side = { ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'all' }[e.key]; if (/^Digit[123]$/.test(e.code)) { e.preventDefault(); return enter(+e.code[5]); } if (w && side) { e.preventDefault(); return fill(w.el, side); } if (w && e.key === 'ArrowDown') { e.preventDefault(); return away(w.id); } if (e.key === 'Tab') { e.preventDefault(); return spread(!$('windows').classList.contains('spread')); } }
  if (e.key === 'Escape') { panelShut(); seekShut(); if (!$('menu').hidden) menu(); else spread(false); } });
const tick = () => { const n = new Date(); $('clock').textContent = `${n.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })}\n${n.toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}`; }; tick(); setInterval(tick, 5000);
// The hall turns a little with the pointer.
if (!calm) { let x = 0, y = 0, a = 0, b = 0, live = false; const step = () => { a += (x - a) * .06; b += (y - b) * .06; $('wall').style.transform = `translate3d(${-a * 1.3}%,${-b * 1.1}%,0) rotateY(${a * 1.6}deg) rotateX(${-b * 1.1}deg) scale(1.03)`; live = Math.hypot(x - a, y - b) > .002; if (live) requestAnimationFrame(step); }; addEventListener('pointermove', e => { x = e.clientX / innerWidth - .5; y = e.clientY / innerHeight - .5; if (!live) { live = true; requestAnimationFrame(step); } }); }
if (!sessionStorage.getItem('seen')) { sessionStorage.setItem('seen', '1'); film(); }
refresh().then(() => { ready(); if (!S.company) hello();  else $('ask').querySelector('input').focus({ preventScroll: true }); api('/api/desk/controls').then(s => { system = s; quick(); }).catch(() => {}); }).catch(e => { dock(); toast(e.message, true); });
