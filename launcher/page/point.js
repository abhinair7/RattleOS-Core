'use strict';
/* Point at a record, on any screen, and say or click what should happen to it. The answer is the record as it is now and as it will be,
   and then it takes one yes. What was done can be taken back. A paper that keeps its number is the exception, so it is shown first. */
const LISTED = { order: 'orders', invoice: 'invoices', job: 'work_orders', purchase: 'purchases', customer: 'customers', supplier: 'suppliers', product: 'products', material: 'materials', machine: 'machines' };
const HOME = { order: 'orders', invoice: 'invoices', job: 'production', purchase: 'supply', customer: 'customers', supplier: 'supply', product: 'stock', material: 'supply', machine: 'production' };
const kinds = new WeakMap();
// The records that are here, so that a list knows what each of its rows is about.
const known = () => { for (const [kind, list] of Object.entries(LISTED)) for (const r of S[list] || []) kinds.set(r, kind); };
const on = (kind, r) => r ? { 'data-on': `${kind} ${r.id}` } : {}, mine = r => typeof r === 'object' && r && kinds.has(r) ? on(kinds.get(r), r) : {};
const recordOf = (kind, id) => (S[LISTED[kind]] || []).find(r => r.id === id);
const aim = e => { const el = e?.closest?.('[data-on]'); if (!el) return null; const [kind, id] = el.dataset.on.split(' '); return recordOf(kind, +id) ? { kind, id: +id, el } : null; };
// What one is called, how it stands, and what it looks like.
const FACE = {
  order: r => [`Order ${r.id}`, `${r.customer}, ${money(r.total)}, ${ORDER[r.status][1].toLowerCase()}`, good(r.lines[0]?.product || '')],
  invoice: r => [`Invoice ${r.id}`, `${r.customer}, ${money(r.total)}, ${r.paid ? `paid ${day(r.paid)}` : `due ${day(r.due)}`}`, '/art/objects/clipboard.jpg'],
  job: r => [`Work order ${r.id}`, `${r.product}, ${r.good} of ${r.quantity} made`, good(r.product)],
  purchase: r => [`Purchase order ${r.id}`, `${r.supplier}, ${money(r.total)}, ${{ open: 'on its way', received: 'arrived', cancelled: 'cancelled' }[r.status]}`, stuff(r.lines[0]?.material || '')],
  customer: r => [r.name, [r.contact, r.owes ? `owes ${money(r.owes)}` : 'owes nothing'].filter(Boolean).join(', '), '/art/objects/badge.jpg'],
  supplier: r => [r.name, r.contact || 'Supplier', '/art/objects/badge.jpg'],
  product: r => [r.name, `${r.stock.toLocaleString()} in stock, ${money(r.price)} each`, good(r.name)],
  material: r => [r.name, `${r.stock.toLocaleString()} ${r.unit} in stock`, stuff(r.name)],
  machine: r => [r.name, r.stopped ? `Stopped: ${r.stopped}` : r.job ? `${r.job.product}, ${r.job.good} of ${r.job.quantity} made` : 'Free', photo('machines', `${r.name} ${r.kind}`) || '/art/objects/gear.jpg'],
};

/* Before and after. The same table stands wherever something is about to change. */
const nicely = v => v == null ? '' : /^-?[\d,]+\.\d\d [A-Z]{3}$/.test(v) ? money(Math.round(parseFloat(v.replace(/,/g, '')) * 100)) : v.replace(/\b\d{4}-\d\d-\d\d\b/g, day);
function effect(touched) {
  let last; const more = touched.length > 24, rows = touched.slice(0, 24), fresh = rows.every(t => t.before == null), three = !fresh;
  return touched.length > 0 && h('table', { class: fresh ? 'effect new' : 'effect' }, h('thead', {}, h('tr', {}, h('th'), three && h('th', { scope: 'col' }, 'Now'), h('th', { scope: 'col' }, fresh ? 'New' : 'After'))), h('tbody', {}, rows.map(t => { const same = t.name === last; last = t.name; return h('tr', { class: same ? '' : 'first' }, h('td', {}, same ? '' : h('b', {}, t.name), h('small', {}, t.unit ? `${t.field}, ${t.unit}` : t.field)), three && h('td', { class: 'was' }, nicely(t.before)), h('td', {}, t.after == null ? 'Gone' : nicely(t.after))); }), more && h('tr', {}, h('td', { colSpan: 3 }, `And ${many(touched.length - 24, 'more field')}`))));
}
const effects = changes => effect(changes.flatMap(c => c.touched || []));

/* Taking it back. Ctrl+Z takes back the last thing that was done here. */
let undoable = [];
const ways = results => (results || []).map(r => r?.change).filter(Boolean).reverse();
const takeBack = oops(async changes => { if (!changes.length) return; const said = await commit(changes.map(change => ['take_back', { change }])); if (!said) return; await refresh(); toast(said.length === 1 ? said[0].done : `${said.length} changes were taken back.`); });
addEventListener('keydown', e => { if (e.key.toLowerCase() !== 'z' || !(e.metaKey || e.ctrlKey) || e.shiftKey || e.altKey || e.target.closest?.('input:not([type=checkbox]),textarea,select,iframe,[contenteditable]') || !undoable.length) return; e.preventDefault(); const last = undoable; undoable = []; takeBack(last); });

/* One line to say it in. `after` is called once it is done. */
function sayer(kind, id, { after = () => {}, all = true } = {}) {
  const me = { kind, id }, box = h('input', { class: 'say', placeholder: 'Say what should happen', 'aria-label': 'Say what should happen', autocomplete: 'off', spellcheck: false, maxLength: 1000 }), list = h('div', { class: 'offers' }), out = h('div', { class: 'out', 'aria-live': 'polite' }); let n = 0, timer, into = null, held = null, coming = null;
  const ask = body => { const at = ++n; held = null; return coming = api('/api/desk/point', { on: { ...me, ...(body.way ? { way: body.way } : {}) }, text: body.text || '', into: body.text ? into : null }).then(r => at === n ? r : null, e => at === n ? { kind: 'help', say: e.message } : null); };
  async function yes(r) { try { const said = await api('/api/desk/confirm', { id: r.id, yes: true }); held = null; undoable = ways(said.all); await refresh(); toast(said.done, false, undoable); after(); } catch (e) { show({ kind: 'help', say: e.message }); } }
  function show(r) {
    if (!r) return; held = r.kind === 'do' ? r : null; list.hidden = r.kind === 'do' || !!into;
    if (r.kind === 'offer') { list.replaceChildren(...r.ways.map(way => h('button', { type: 'button', onclick: () => pick(way) }, way))); out.replaceChildren(); return; }
    if (r.kind === 'more') { into = r.into; list.hidden = true; box.value = ''; box.placeholder = r.question; box.setAttribute('aria-label', r.question); out.replaceChildren(h('p', { class: 'asked' }, r.question)); return box.focus(); }
    if (r.kind === 'ask') return out.replaceChildren(h('p', { class: 'dim' }, 'That is a question.'), manual ? '' : button('Ask the assistant', () => { after(); launch('assistant', r.text); }, 'main'));
    if (r.kind !== 'do') return out.replaceChildren(h('p', { class: 'dim' }, r.say));
    const last = [...new Set(r.changes.map(c => c.final).filter(Boolean))]; out.replaceChildren(effects(r.changes) || '', last.length ? h('p', { class: 'dim' }, last.join(' ')) : '', button('Yes, do it', () => yes(r), 'main'));
  }
  // Clicking one of the offers does it at once. Only a paper is shown first.
  async function pick(way) { into = null; const r = await ask({ way }); if (r?.kind === 'do' && !r.changes.some(c => c.final)) return yes(r); show(r); }
  const type = async () => { const text = box.value; if (!text.trim() && into) return out.replaceChildren(h('p', { class: 'asked' }, box.placeholder)); show(await ask({ text })); };
  box.addEventListener('input', () => { held = null; clearTimeout(timer); timer = setTimeout(type, 110); });
  box.addEventListener('keydown', async e => { if (e.key === 'ArrowDown') { const to = root.querySelector('.offers:not([hidden]) button, .out button'); if (to) { e.preventDefault(); to.focus(); } return; } if (e.key !== 'Enter' || e.isComposing) return; e.preventDefault(); e.stopPropagation(); if (held) return yes(held); clearTimeout(timer); if (!box.value.trim()) return; const r = await ask({ text: box.value }); if (r?.kind === 'do' && !r.changes.some(c => c.final)) return yes(r); show(r); });
  list.addEventListener('keydown', e => { const at = [...list.children].indexOf(document.activeElement), to = { ArrowDown: at + 1, ArrowUp: at - 1 }[e.key]; if (to === undefined || at < 0) return; e.preventDefault(); if (to < 0) box.focus(); else list.children[to % list.children.length].focus(); });
  const root = h('div', { class: 'sayer' }, box, list, out); if (all) ask({}).then(show); else list.hidden = true;
  return { root, box, start: text => { box.value = text; box.focus(); type(); } };
}

/* The panel beside what was pointed at */
let pointing = null;
const leaveIt = back => { const p = pointing; pointing = null; if (!p) return; p.box.remove(); removeEventListener('pointerdown', p.out, true); p.el?.classList.remove('pointed'); if (back) p.el?.focus?.({ preventScroll: true }); };
function pointAt({ kind, id, el }, at, text, extra = []) {
  leaveIt(); const r = recordOf(kind, id); if (!r || manual && !r) return; const [name, line, src] = FACE[kind](r), say = sayer(kind, id, { after: () => leaveIt(true) });
  const rest = h('div', { class: 'offers rest', hidden: true }, extra.filter(Boolean).map(([t, go]) => h('button', { type: 'button', onclick: () => { leaveIt(); go(); } }, t))), more = extra.length > 0 && h('button', { type: 'button', class: 'plain', onclick: () => { rest.hidden = !rest.hidden; more.textContent = rest.hidden ? 'More' : 'Less'; put(); } }, 'More');
  const box = h('div', { id: 'at', role: 'dialog', 'aria-label': name, onkeydown: e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); leaveIt(true); } } }, h('header', {}, h('img', { src, alt: '', draggable: false }), h('div', {}, h('b', {}, name), h('small', {}, line)), h('button', { type: 'button', class: 'plain', onclick: () => { leaveIt(); launch(HOME[kind], ['order', 'invoice'].includes(kind) ? { find: `#${id}` } : kind === 'material' ? { material: r.name } : kind === 'job' ? { find: r.machine } : { find: r.name || String(id) }); } }, 'Open')), say.root, more, rest);
  const out = e => { if (!box.contains(e.target)) leaveIt(); }; pointing = { box, out, el, kind, id }; el?.classList.add('pointed'); $('world').append(box); addEventListener('pointerdown', out, true);
  // Beside the pointer, never over what was pointed at, and inside the screen while it grows.
  const spot = el?.getBoundingClientRect(), x = at?.x ?? (spot ? spot.left + Math.min(spot.width, 240) : innerWidth / 2 - 190), y = at?.y ?? (spot ? spot.bottom : innerHeight / 3), put = () => { box.style.left = `${Math.max(8, Math.min(x + 10, innerWidth - box.offsetWidth - 8))}px`; box.style.top = `${Math.max(8, Math.min(y + 6, innerHeight - box.offsetHeight - 48))}px`; };
  put(); new ResizeObserver(put).observe(box); if (text) say.start(text); else say.box.focus({ preventScroll: true });
}
// While a record has the focus, typing is about it. Space stays with the microphone.
addEventListener('keydown', e => { const at = document.activeElement; if (pointing || e.key.length !== 1 || e.key === ' ' || e.metaKey || e.ctrlKey || e.altKey || !at?.matches('[data-on]')) return; const t = aim(at); if (t) { e.preventDefault(); pointAt(t, null, e.key); } });
// What someone points at while they speak: under the pointer, or in focus.
const meantHere = () => pointing || aim([...document.querySelectorAll('[data-on]:hover')].pop()) || aim(document.activeElement);
