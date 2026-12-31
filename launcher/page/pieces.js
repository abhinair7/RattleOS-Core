'use strict';
/* Pieces that the apps share */
// `columns` is [heading, cell, class]. The arrow keys move between rows, and Enter does what a double click does.
// With `sort`, a heading that has a value function as its fourth part puts the rows in that order.
function ordered(columns, rows, sort) {
  const by = sort && columns.find(c => c[0] === sort.at)?.[3]; if (!by) return rows;
  return [...rows].sort((a, b) => { const x = by(a), y = by(b); return (x == null) - (y == null) || (typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), undefined, { numeric: true })) * (sort.down ? -1 : 1); });
}
function grid(columns, rows, enter, more = '', sort) {
  rows = ordered(columns, rows, sort);
  const heading = ([t, , c, value]) => sort && value ? h('th', { class: c, scope: 'col', 'aria-sort': sort.at === t ? sort.down ? 'descending' : 'ascending' : null }, h('button', { type: 'button', title: 'Sort', onclick: () => { sort.down = sort.at === t ? !sort.down : /num|date/.test(c); sort.at = t; sort.again(); } }, t)) : h('th', { class: c, scope: 'col' }, t);
  const go = (e, r) => { const at = e.currentTarget; if (e.target !== at) return; const to = { ArrowDown: at.nextSibling, ArrowUp: at.previousSibling, Home: at.parentNode.firstChild, End: at.parentNode.lastChild }[e.key]; if (to) { e.preventDefault(); at.tabIndex = -1; to.tabIndex = 0; to.focus(); } else if (e.key === 'Enter' && (enter || kinds.has(r) && more !== 'pickable')) { e.preventDefault(); if (enter) enter(r); else pointAt(aim(at)); } };
  // A row that is a record can be pointed at, unless the list does something of its own with a click.
  const point = (e, r) => { if (enter || more === 'pickable' || !kinds.has(r) || e.target.closest('button,input,a,select') || String(getSelection())) return; pointAt(aim(e.currentTarget), { x: e.clientX, y: e.clientY }); };
  return h('table', { class: more }, h('thead', {}, h('tr', {}, columns.map(heading))), h('tbody', {}, rows.map((r, i) => h('tr', { ...mine(r), tabIndex: i ? -1 : 0, onkeydown: e => go(e, r), onclick: e => point(e, r), ondblclick: e => enter && !e.target.closest('button,input') && enter(r) }, columns.map(([, cell, c]) => h('td', { class: c }, cell(r)))))));
}
const many = (n, one, more = one + 's') => `${n.toLocaleString()} ${n === 1 ? one : more}`;
const span = minutes => { const n = Math.max(0, Math.round(minutes)); return n < 60 ? `${n} min` : n < 2880 ? `${Math.floor(n / 60)} h ${String(n % 60).padStart(2, '0')}` : `${Math.floor(n / 1440)} days`; };
const ago = when => (Date.now() - new Date(when)) / 60000;
const letterOf = text => text ? [h('pre', { class: 'letter' }, text), h('div', { class: 'ends' }, button('Copy the letter', () => copy(text), 'main'))] : [];
async function copy(text) { try { await navigator.clipboard.writeText(text); toast('Copied.'); } catch { toast('The browser didn’t allow copying. Select the text instead.', true); } }
function save(name, text) { const a = h('a', { href: URL.createObjectURL(new Blob([text], { type: 'text/plain' })), download: name }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000); }
function sheet(w, title, fields, go, text, extra) {
  const error = h('p', { class: 'error', role: 'alert', hidden: true }), inputs = {};
  const form = h('form', { onsubmit: async e => { e.preventDefault(); const b = form.querySelector('.main'); b.disabled = true; error.hidden = true; try { const values = Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.value.trim()]).filter(([, v]) => v)); const done = await go(values, extra); if (done === null) { b.disabled = false; return; } box.remove(); await refresh(); if (done?.done) toast(done.done, false, ways([done])); } catch (x) { error.textContent = x.message; error.hidden = false; b.disabled = false; } } },
    h('h3', {}, title), fields.map(([key, label, props = {}]) => h('label', {}, label, inputs[key] = props.choices ? h('select', {}, props.choices.map(c => h('option', { value: c }, c))) : h('input', { ...props, autocomplete: 'off' }))), extra?.show, error,
    h('div', { class: 'ends' }, h('button', { class: 'do', type: 'button', onclick: () => box.remove() }, extra?.keep || 'Cancel'), text && h('button', { class: 'do main' }, text)));
  const box = h('div', { class: 'sheet', onkeydown: e => e.key === 'Escape' && box.remove() }, form); w.el.append(box); form.querySelector('input,select')?.focus();
}
const VALUES = { Customer: r => r.name ?? r.customer, Email: r => r.email, Orders: r => r.orders, Owes: r => r.owes, Order: r => r.id, Invoice: r => r.id, Date: r => r.day, Due: r => r.due, Status: r => r.status, Total: r => r.total, Product: r => r.name, Price: r => r.price, 'In stock': r => r.stock, 'Reorder at': r => r.reorder };
const comma = rows => rows.map(r => r.map(v => v == null ? '' : typeof v === 'string' && (/[",\n]/.test(v) || /^[=+\-@]/.test(v)) ? `"${(/^[=+\-@]/.test(v) ? "'" : '') + v.replaceAll('"', '""')}"` : v).join(',')).join('\n') + '\n';
// A list with a search box. `columns` is [heading, cell, class].
function list(w, rows, search, columns, nothing, tools = [], filters) {
  const sort = { again: () => { update(); body.querySelector('th[aria-sort] button')?.focus(); } }; columns = columns.map(c => [...c.slice(0, 3), VALUES[c[0]]]);
  const body = h('div', { class: 'body' }), box = h('input', { type: 'search', placeholder: 'Search', 'aria-label': 'Search', oninput: () => update() });
  const pick = filters && h('select', { 'aria-label': 'Show', onchange: () => update() }, Object.keys(filters).map(k => h('option', {}, k)));
  function update() {
    const words = box.value.toLowerCase().trim(), found = rows().filter(r => (!pick || filters[pick.value](r)) && (/^#\d+$/.test(words) ? r.id === +words.slice(1) : search(r).toLowerCase().includes(words))), y = body.scrollTop;
    body.replaceChildren(found.length ? grid(columns, found, null, 'stack', sort) : h('p', { class: 'none' }, words || rows().length ? 'Nothing matches.' : nothing)); body.scrollTop = y;
  }
  return { show: [h('div', { class: 'tools' }, box, pick, tools), body], update, go: k => { if (k.find) { if (pick) pick.selectedIndex = 0; box.value = k.find; update(); } else if (pick && filters[k]) { pick.value = k; box.value = ''; update(); } } };
}
function load(kind, columns, text = 'Import') {
  const pick = h('input', { type: 'file', accept: '.csv,text/csv', onchange: async () => { try { const r = await api('/api/desk/load', { kind, text: await pick.files[0].text() }); await refresh(); toast(r.done); } catch (e) { toast(e.message, true); } pick.value = ''; } });
  return h('button', { class: 'do', type: 'button', title: `A CSV file whose first row names its columns: ${columns}`, onclick: () => pick.click() }, text);
}
function orderForm(w, customer) {
  const names = h('datalist', { id: 'goods' }, S.products.map(p => h('option', { value: p.name }, `${money(p.price)}, ${p.stock} in stock`))), rows = h('div', { style: 'display:grid;gap:8px' });
  const add = () => { const row = h('div', { class: 'line' }, h('input', { placeholder: 'Product', 'aria-label': 'Product', list: 'goods', required: true }), h('input', { type: 'number', min: 1, value: 1, 'aria-label': 'Quantity' }), h('button', { class: 'do small', type: 'button', 'aria-label': 'Remove', onclick: () => rows.children.length > 1 && row.remove() }, '×')); rows.append(row); }; add();
  const people = h('datalist', { id: 'people' }, S.customers.map(c => h('option', { value: c.name })));
  sheet(w, 'New order', [['customer', 'Customer', { required: true, list: 'people', value: customer || '' }], ['due', 'Wanted by', { type: 'date' }], ['reference', 'Their order number', { maxLength: 60 }]], v => call('create_order', { ...v, lines: [...rows.children].map(r => ({ product: r.children[0].value, quantity: r.children[1].value })) }), 'Create order', { show: [names, people, rows, h('button', { class: 'plain', type: 'button', onclick: add }, 'Add another product')] });
}
// Whether a customer or supplier, with everything that hangs on it, may be read by a model on another computer.
// Said beside a name only where it sets that one apart. When all of them stay, Permissions says so.
const apart = (kind, id) => S.holds[kind] !== 'all' && S.kept[kind].includes(id);
const keeping = (kind, id) => S.holds[kind] === 'all' ? button(`All ${kind}s stay here`, () => launch('permissions', { at: 'leaves' }), '') : S.kept[kind].includes(id) ? button('Let other models read it', () => act('keep_here', { [kind]: id, stays: false }), '') : button('Keep it here', () => act('keep_here', { [kind]: id, stays: true }), '');
function invoicePaper(i) {
  const o = S.orders.find(o => o.id === i.order);
  $('paper').replaceChildren(h('header', {}, h('div', {}, h('h1', {}, S.company.name)), h('div', { style: 'text-align:right' }, h('b', {}, `Invoice ${i.id}`), h('br'), `Date ${day(i.day)}`, h('br'), `Due ${day(i.due)}`)), h('p', {}, h('b', {}, i.customer), h('br'), i.contact, h('br'), i.email), h('table', {}, h('thead', {}, h('tr', {}, ['Product', 'Quantity', 'Price', 'Amount'].map((t, n) => h('th', { class: n ? 'num' : '' }, t)))), h('tbody', {}, o.lines.map(l => h('tr', {}, h('td', {}, l.product), h('td', { class: 'num' }, l.quantity), h('td', { class: 'num' }, money(l.price)), h('td', { class: 'num' }, money(l.price * l.quantity)))))), h('p', { class: 'sum' }, i.tax ? [`Tax ${money(i.tax)}`, h('br')] : null, h('b', {}, `Total ${money(i.total)}`), i.paid ? [h('br'), `Paid ${day(i.paid)}`] : null)); window.print();
}
const ORDER = { open: ['', 'To ship'], shipped: ['dim', 'Shipped'], cancelled: ['dim', 'Cancelled'] }, BILL = { paid: ['dim', 'Paid'], due: ['', 'Due'], overdue: ['bad', 'Overdue'] };
