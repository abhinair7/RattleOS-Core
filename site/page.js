/* One field to ask in, and what comes of it. The answers are made in worker.js by the same code as in RattleOS. */
const $ = id => document.getElementById(id);
const h = (tag, given, ...inside) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(given || {})) if (k.startsWith('on')) e[k] = v; else if (v != null && v !== false) e.setAttribute(k, v);
  e.append(...inside.flat(9).filter(x => x != null && x !== false && x !== '')); return e;
};
const TRIES = ['What am I missing?', 'What should I do today?', 'Who owes us money?', 'What speed do I need to orbit at 500 km?'];
const MORE = { production: ['Which machine stops most?', 'Which work orders are late?'], finance: ['How is business?', 'Which invoices are overdue?'], purchasing: ['Which supplier is late?', 'What should we order next?'], sales: ['Which orders can ship?', 'Who are our best customers?'], people: ['Who is off next week?', 'How many vacation days are left?'], stock: ['What is running low?', 'What should we order next?'] };
const asked = new Set(), waits = new Map(); let n = 0, room = null, crew = null;

const worker = new Worker('worker.js', { type: 'module' });
const fail = why => { $('state').hidden = false; $('state').textContent = `The company didn’t open: ${why} Reload the page to try again.`; for (const [, done] of waits) done({ wrong: 'The company didn’t open.' }); waits.clear(); };
worker.onmessage = ({ data }) => { if (data.ready) { $('state').hidden = true; return shelves(); } if (data.failed) return fail(data.failed); waits.get(data.id)?.(data.answer); waits.delete(data.id); };
worker.onerror = () => fail('This browser can’t run it.');
const send = body => new Promise(done => { waits.set(++n, done); worker.postMessage({ id: n, ...body }); });

const button = (name, go) => h('button', { type: 'button', onclick: go }, name);
const number = x => /^[-−]?[$€£]?[\d.,]+( ?%)?$/.test(x), late = x => /^(late|overdue)$/.test(x);
function table(rows, head) {
  if (!rows?.length) return null; const right = rows[0].map((_, i) => i > 0 && rows.every(r => number(r[i]) || !r[i]));
  const cell = (tag, x, i) => h(tag, { class: right[i] ? 'num' : late(x) ? 'needs' : null, scope: tag === 'th' ? 'col' : null }, x);
  return h('div', { class: 'wide' }, h('table', {}, head && h('thead', {}, h('tr', {}, head.map((x, i) => cell('th', x, i)))), h('tbody', {}, rows.map(r => h('tr', {}, r.map((x, i) => cell('td', x, i)))))));
}
const list = names => names.length < 2 ? names[0] || '' : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`;
const by = a => a.by?.length > 0 && h('p', { class: 'dim' }, `Mellobell asked ${list(a.by.map(w => w.guest ? `${w.who} about ${w.for.toLowerCase()}` : `${w.who} in ${w.for}`))}`);
const copy = (text, name) => { const b = button(name, async () => { try { await navigator.clipboard.writeText(text); b.textContent = 'Copied'; } catch { b.textContent = 'This browser doesn’t let me copy'; } setTimeout(() => { b.textContent = name; }, 2500); }); return b; };

function answer(a) {
  if (a.wrong) return [h('p', {}, a.wrong)];
  if (a.crew) return talked(a.crew);
  if (a.plan) return planned(a);
  if (!a.say) return [h('h3', {}, 'The records don’t say.'), h('p', {}, 'I’d rather tell you that than guess. Try one of the questions below.')];
  const tried = a.id === 'instinct', head = a.head || (a.table?.[0]?.[0] === 'Month' ? a.table[0] : null), rows = head && !a.head ? a.table.slice(1) : a.table;
  return [by(a), h('h3', {}, a.say), a.more && h('p', {}, a.more),
    tried ? h('details', {}, h('summary', {}, 'What I guessed, and what broke'), a.table.map(([guess, came]) => h('p', {}, guess, ' ', h('b', {}, came))), h('p', { class: 'dim' }, a.how)) : table(rows, head),
    a.of > rows?.length && h('p', { class: 'dim' }, `${a.of - rows.length} more are in the records below.`), a.copy && h('div', { class: 'ends' }, copy(a.copy, a.press?.[0] || 'Copy it for your AI')), !tried && a.how && h('p', { class: 'dim' }, a.how), a.asks?.length > 0 && h('div', { class: 'ends' }, a.asks.map(q => button(q, () => tell(q)))),
    a.beside?.length > 0 && h('section', { class: 'beside' }, h('p', { class: 'dim' }, 'You didn’t ask, but it touches this'), a.beside.map(f => h('p', {}, f.say, ' ', h('b', {}, f.so))))];
}
const planned = ({ plan: p, ...a }) => [by(a), h('h3', {}, `I’d start with “${p.name}”.`), h('p', {}, p.hurts, ' ', h('b', {}, p.why)), h('ol', {}, p.steps.map(s => h('li', {}, h('b', {}, s.name), ' ', s.say))), h('p', { class: 'dim' }, 'Where it fails: ', p.fails)];
// Something large is talked through first: one question at a time, and then one plan.
function talked(c) {
  crew = c.ask ? c : null; const says = all => all.map(r => h('p', {}, h('b', {}, `${r.who}: `), r.says, ' ', r.so)), [first, ...rest] = c.rounds;
  if (c.ask) return [h('p', {}, c.say), first && h('p', {}, first.says, ' ', h('b', {}, first.so)), rest.length > 0 && h('details', {}, h('summary', {}, `${list([...new Set(rest.map(r => r.who))])} looked at it too`), says(rest)), h('h3', {}, c.ask.asks),
    h('div', { class: 'ends' }, c.ask.ways.map(w => button(w, () => tell(w))), button('Decide the rest for me', () => tell('Decide the rest for me', { text: c.text, given: c.given, rest: true }))), h('p', { class: 'dim' }, c.ask.left === 1 ? 'This is the last question.' : `${c.ask.left} questions at most, and then there is a plan.`)];
  return [h('h3', {}, c.verdict.say), c.verdict.against.map(t => h('p', {}, t)), h('p', {}, c.verdict.lasts), h('details', {}, h('summary', {}, 'Where they disagreed'), says(c.instincts)),
    c.money && h('p', {}, `It brings about ${c.money.month} a month and costs roughly ${c.money.cost} to build, so it is paid back after ${c.money.back}. `, h('span', { class: 'dim' }, `${c.money.how[0].toUpperCase()}${c.money.how.slice(1)}. Data, servers and models cost extra.`)),
    h('ol', {}, c.steps.map(s => h('li', {}, h('b', {}, `${s.who}: ${s.part}`), ` About ${s.hours} hours${s.after.length ? `, after ${list(s.after)}` : ''}.`))), h('div', { class: 'ends' }, copy(c.brief, 'Copy it for a coding AI'))];
}

function next() { if (crew) return $('tries').replaceChildren(button('Stop this', () => tell('Stop this'))); const all = [...(MORE[room] || []), ...TRIES, 'Why does Mill 2 keep stopping?', 'What are the right words for a landing page?', 'Build a trading terminal'].filter(t => !asked.has(t)); $('tries').replaceChildren(...[...new Set(all)].slice(0, 4).map(t => button(t, () => tell(t)))); }

async function tell(text, more) {
  if (!(text = text.trim())) return $('need').focus();
  asked.add(text); $('need').value = ''; document.body.classList.add('talking');
  const out = h('article', {}, h('h2', {}, text), h('p', { class: 'dim' }, $('state').hidden ? 'Looking…' : 'The company is still opening. Your answer comes right after.')); $('turns').append(out); next();
  if (crew && !more && /\?$/.test(text)) crew = null;  // A question starts something new.
  if (crew && /^decide the rest/i.test(text)) more = { text: crew.text, given: crew.given, rest: true };
  const stop = crew && /^(stop( this)?|cancel|never ?mind|forget it)[.!]?$/i.test(text), body = more || (crew && !stop ? { text: crew.text, given: { ...crew.given, [crew.ask.id]: text } } : { text, room });
  if (stop) { crew = null; next(); return out.replaceChildren(h('h2', {}, text), h('p', {}, 'All right. Nothing was started.')); }
  const a = await send({ do: 'talk', ...body }); if (!a.crew) crew = null; room = a.room || null;
  out.replaceChildren(h('h2', {}, text), ...answer(a).flat(9).filter(Boolean)); next();
  out.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
}

async function shelves() {
  const { drawers } = await send({ do: 'drawers' }); $('records').hidden = false;
  $('drawers').replaceChildren(...drawers.map(d => { const b = h('button', { type: 'button', 'aria-pressed': 'false', onclick: async () => {
    const shut = b.getAttribute('aria-pressed') === 'true'; for (const x of $('drawers').children) x.setAttribute('aria-pressed', String(x === b && !shut));
    if (shut) return $('drawer').replaceChildren(); const { table: rows, head } = await send({ do: 'drawer', drawer: d.id }); $('drawer').replaceChildren(table(rows, head)); } }, d.name, h('small', {}, d.count)); return b; }));
}
$('form').onsubmit = e => { e.preventDefault(); tell($('need').value); };
next(); if (matchMedia('(pointer: fine)').matches) $('need').focus({ preventScroll: true });
