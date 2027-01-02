/* A conversation with Mello, signed in as the finance director. The answers are made in worker.js by the same code as in Rattle OS.
   The light comes from launcher/page/light.js, as on the desktop. */
import { APPS, STEPS } from './apps.js';
import { DOCK, MORE, MORNING } from './session.js';

const $ = id => document.getElementById(id);
const h = (tag, given, ...inside) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(given || {})) if (k.startsWith('on')) e[k] = v; else if (v != null && v !== false) e.setAttribute(k, v);
  e.append(...inside.flat(9).filter(x => x != null && x !== false && x !== '')); return e;
};
const still = matchMedia('(prefers-reduced-motion: reduce)'), wait = ms => new Promise(done => setTimeout(done, ms));
const asked = new Set(), told = new Set(), waits = new Map(); let n = 0, room = null, crew = null, late = '', held = '', approve = '', agree = false, playing = 0, ready = false;

$('stage').append(lit(Object.assign(document.createElement('canvas'), { className: 'small' })));
mood('think');
const worker = new Worker('worker.js', { type: 'module' });
const fail = why => { $('hello').textContent = 'The company didn’t open.'; $('state').hidden = false; $('state').textContent = `${why} Reload the page to try again.`; mood('rest'); };
worker.onmessage = ({ data }) => { if (data.ready) return greet(); if (data.failed) return fail(data.failed); waits.get(data.id)?.(data.answer); waits.delete(data.id); };
worker.onerror = () => fail('This browser can’t run it.');
const send = body => new Promise(done => { waits.set(++n, done); worker.postMessage({ id: n, ...body }); });

const button = (name, go) => h('button', { type: 'button', onclick: go }, name);
const number = x => /^[-−]?[$€£]?[\d.,]+( ?%)?$/.test(x), overdue = x => /^(late|overdue)$/i.test(x);
function table(rows, head) {
  if (!rows?.length) return null; const right = rows[0].map((_, i) => i > 0 && rows.every(r => number(r[i]) || !r[i]));
  const cell = (tag, x, i) => h(tag, { class: right[i] ? 'num' : overdue(x) ? 'needs' : null, scope: tag === 'th' ? 'col' : null }, x);
  return h('div', { class: 'wide' }, h('table', {}, head && h('thead', {}, h('tr', {}, head.map((x, i) => cell('th', x, i)))), h('tbody', {}, rows.map(r => h('tr', {}, r.map((x, i) => cell('td', x, i)))))));
}
const list = names => names.length < 2 ? names[0] || '' : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`;

// What is offered when a question leads nowhere. tests/test_site.py asks each of them.
const OFFERS = ['What needs me today?', 'Who owes us money?', 'How were sales last month?', 'What is running low?', 'What can’t you do?'];
function answer(a) {
  const news = (a.beside || []).filter(x => !told.has(x.say)).slice(0, 2); news.forEach(x => told.add(x.say));  // Said once is enough.
  if (a.wrong) return [h('p', {}, a.wrong)];
  if (a.crew) return talked(a.crew);
  if (a.plan) return [h('h2', {}, `I’d start with “${a.plan.name}”.`), h('p', {}, a.plan.hurts, ' ', a.plan.why), h('ol', {}, a.plan.steps.map(s => h('li', {}, h('b', {}, s.name), ' ', s.say)))];
  if (!a.say) return [h('h2', {}, 'The records don’t say.'), h('p', {}, 'I’d rather tell you that than guess. These I can answer:'), h('p', { class: 'ends' }, OFFERS.map(q => button(q, () => tell(q))))];
  const tried = a.id === 'instinct', head = a.head || (a.table?.[0]?.[0] === 'Month' ? a.table[0] : null), rows = head && !a.head ? a.table.slice(1) : a.table;
  return [h('h2', {}, a.say), a.more && h('p', {}, a.more),
    a.card && [table(a.card), h('p', { class: 'ends' }, button(a.against ? 'Do it anyway' : 'Yes', () => tell(a.against ? 'Do it anyway' : 'Yes')), button('No', () => tell('No')))],
    a.letter && h('details', {}, h('summary', {}, 'Read what I wrote'), h('pre', {}, a.letter)),
    a.paper && h('p', {}, h('a', { href: `data:${a.paper.type};base64,${a.paper.file}`, download: a.paper.name }, a.paper.label)),
    tried ? h('details', {}, h('summary', {}, 'What I guessed, and what broke'), a.table.map(([guess, came]) => h('p', {}, guess, ' ', h('b', {}, came))), h('p', { class: 'dim' }, a.how)) : table(rows, head),
    !tried && a.how && h('p', { class: 'dim' }, a.how), a.asks?.length > 0 && h('p', { class: 'ends' }, a.asks.map(q => button(q, () => tell(q)))),
    a.by?.length > 0 && h('p', { class: 'by' }, `Asked of ${list(a.by.map(w => w.guest || w.who === w.for ? w.who : `${w.who} in ${w.for}`))}`),
    news.length > 0 && h('aside', {}, h('p', { class: 'dim' }, 'You didn’t ask, but it touches this'), news.map(f => h('p', {}, f.say, ' ', h('b', {}, f.so))))];
}
// Something large is talked through first: one question at a time, and then one plan.
function talked(c) {
  crew = c.ask ? c : null;
  if (c.ask) return [h('h2', {}, c.ask.asks), h('p', { class: 'ends' }, c.ask.ways.map(w => button(w, () => tell(w))))];
  return [h('h2', {}, c.verdict.say), c.verdict.against.map(t => h('p', {}, t)), h('ol', {}, c.steps.map(s => h('li', {}, h('b', {}, `${s.who}: ${s.part}`), ` About ${s.hours} hours.`)))];
}

const filled = text => text.replace('{late}', late).replace('{held}', held).replace('{approve}', approve);
function next() {
  const offer = agree ? (agree === 'against' ? ['But they always pay', 'No', 'Do it anyway'] : ['Yes', 'No']) : approve && !asked.has(approve) ? [approve] : [...MORNING, ...MORE].map(filled).filter(t => t !== 'Yes' && t && !t.includes('{') && !asked.has(t)).slice(0, 3);
  $('tries').replaceChildren(...offer.map(t => h('button', { type: 'button', class: 'ask', onclick: () => tell(t) }, t)), playing ? button('Stop', stop) : button('Play my morning', play), voice());
}

async function tell(text, by) {
  if (!ready || !(text = text.trim())) return $('need').focus();
  if (!by) stop();
  asked.add(text); $('need').value = ''; document.body.classList.add('talking');
  const out = h('div', { class: 'mello' }, h('p', { class: 'working' }, h('i', { 'aria-hidden': 'true' }), reading(text))), said = h('p', { class: 'you' }, text); $('turns').append(said, out); mood('think');
  said.scrollIntoView({ block: 'start', behavior: still.matches ? 'auto' : 'smooth' });
  const body = crew ? { text: crew.text, given: { ...crew.given, [crew.ask.id]: text } } : { text, room };
  const [a] = await Promise.all([send({ do: 'talk', ...body }), wait(still.matches ? 0 : 450)]); if (!a.crew) crew = null;  // Long enough to see that it worked on it.
   room = a.room || null;
  out.replaceChildren(...answer(a).flat(9).filter(Boolean)); const words = one_by_one(out.querySelector('h2'));
  agree = a.card ? (a.against ? 'against' : true) : a.waiting && agree; approve = `${a.say || ''}`.match(/approve \d+/)?.[0] || '';
  speaks(words + (a.more || '').split(' ').length); if (a.changed) { nod(); shelves(); }
  aloud([a.say, a.more].filter(Boolean).join(' '));
  said.scrollIntoView({ block: 'start', behavior: still.matches ? 'auto' : 'smooth' }); next();
}

// What it is reading for this question.
const reading = text => /invoice|cash|owe|money|paid|came in|chase/i.test(text) ? 'Reading the invoices' : /order|ship/i.test(text) ? 'Reading the orders' : /suppli|purchase/i.test(text) ? 'Reading the purchases' : /access|payroll|get into/i.test(text) ? 'Looking at who may' : 'Thinking';
// The first sentence appears as somebody would say it.
function one_by_one(head) {
  if (!head) return 0; const parts = head.textContent.split(/(?<=\s)/);
  head.replaceChildren(...parts.map((w, i) => { const s = h('span', {}, w); s.style.setProperty('--i', Math.min(i, 60)); return s; })); return parts.length;
}

// The tiles: at the side on a wide screen, and behind the button on a narrow one.
function picture(path) {
  const ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns, 'svg'), line = document.createElementNS(ns, 'path');  // The name of the drawing language. Nothing is loaded from it.
  svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('aria-hidden', 'true'); line.setAttribute('d', path); svg.append(line); return svg;
}
const roomy = matchMedia('(min-width: 1120px)');
function dock(open) {
  $('tiles').hidden = !open; $('side').setAttribute('aria-expanded', open); $('side').setAttribute('aria-label', open ? 'Hide the tiles' : 'Show the tiles'); $('side').title = open ? 'Hide the tiles' : 'Show the tiles';
  document.body.classList.toggle('docked', open);
}
$('side').append(picture('M5 5h5v5H5zM14 5h5v5h-5zM5 14h5v5H5zM14 14h5v5h-5z'));
const icon = (dark, light, path) => { const i = h('i', {}, picture(path)); i.style.background = `linear-gradient(160deg, ${light}, ${dark})`; return i; };
function apps(open) {
  const app = APPS.find(a => a.name === open); $('tiles').classList.toggle('open', !!app);
  if (!app) return $('tiles').replaceChildren(
    ...DOCK.map(n => APPS.find(a => a.name === n)).map(a => h('button', { type: 'button', class: 'app', onclick: () => apps(a.name) }, icon(a.from, a.to, a.path), h('span', {}, a.name))),
    h('button', { type: 'button', class: 'app', onclick: () => { if (!roomy.matches) dock(false); play(); } }, icon(...STEPS), h('span', {}, 'Morning')));
  $('tiles').replaceChildren(h('button', { type: 'button', class: 'back', 'aria-label': `Back from ${app.name}`, onclick: () => apps('') }, picture('M15 5l-7 7 7 7'), icon(app.from, app.to, app.path), h('b', {}, app.name), h('small', {}, 'beta')),
    ...app.rows.map(r => h('button', { type: 'button', class: 'row', onclick: () => { if (!roomy.matches) dock(false); tell(r.ask); } }, h('span', {}, r.name))));
}
apps('');
$('side').onclick = () => dock($('tiles').hidden);
dock(roomy.matches); roomy.addEventListener('change', () => dock(roomy.matches));

// The morning, asked one after the other. Whoever types or presses something else takes over.
async function play() {
  const turn = ++playing; asked.clear(); next();
  for (const step of MORNING) {
    const text = filled(step); if (playing !== turn) return; if (!text || text.includes('{')) continue;
    for (let i = 1; !still.matches && i <= text.length; i++) { if (playing !== turn) return; $('need').value = text.slice(0, i); await wait(28); }
    await wait(350); if (playing !== turn) return;
    await tell(text, turn); await wait(2600 + Math.min(2600, $('turns').lastElementChild.innerText.length * 8));
  }
  if (playing === turn) stop();
}
function stop() { if (!playing) return; playing = 0; $('need').value = ''; next(); }

// Mello can say it, with a voice that is on this computer. A voice that would send the words elsewhere is never used.
const own = () => window.speechSynthesis?.getVoices().find(v => v.localService && v.lang.startsWith('en'));
let speaking = false;
function voice() { return own() ? button(speaking ? 'Be quiet' : 'Read aloud', () => { speaking = !speaking; speechSynthesis.cancel(); next(); }) : ''; }
function aloud(words) { const v = own(); if (!speaking || !v || !words) return; speechSynthesis.cancel(); const u = new SpeechSynthesisUtterance(words); u.voice = v; u.lang = v.lang; speechSynthesis.speak(u); }

async function shelves() {
  const { drawers } = await send({ do: 'drawers' }); $('records').hidden = false; $('drawer').replaceChildren();
  $('drawers').replaceChildren(...drawers.map(d => button(`${d.name} ${d.count}`, async () => { const { table: rows, head } = await send({ do: 'drawer', drawer: d.id }); $('drawer').replaceChildren(table(rows, head)); })));
}
async function greet() {
  const [cash, chase, bills, orders] = await Promise.all([send({ do: 'talk', text: 'What’s our cash position?' }), send({ do: 'talk', text: 'Who should I chase first?' }), send({ do: 'drawer', drawer: 'invoice' }), send({ do: 'drawer', drawer: 'order' })]);
  const at = bills.head.indexOf('Status'), owing = bills.table.filter(r => r[at] === 'overdue'); late = owing[0]?.[0] || '';
  const open = orders.table.filter(r => r[orders.head.indexOf('Status')] === 'open'); held = (open.find(r => r[1] === chase.table?.[0]?.[0]) || open.find(r => owing.some(b => b[1] === r[1])))?.[0] || '';  // Of whoever owes most.
  $('hello').textContent = 'Good morning, Grace.';
  $('state').textContent = `${cash.say}${chase.table?.length ? ` Most of that is ${chase.table[0][0]}.` : ''}`;
  ready = true; mood('rest'); nod(); next(); shelves(); if (matchMedia('(pointer: fine)').matches) $('need').focus({ preventScroll: true });
}

$('form').onsubmit = e => { e.preventDefault(); tell($('need').value); };
$('need').onkeydown = () => stop();
$('copy').onclick = async () => { try { await navigator.clipboard.writeText($('install').textContent); $('copy').textContent = 'Copied'; } catch { $('copy').textContent = 'Select and copy it'; } setTimeout(() => { $('copy').textContent = 'Copy'; }, 2500); };
window.speechSynthesis?.addEventListener('voiceschanged', () => ready && next());
