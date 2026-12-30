// The RattleOS desktop: windows, and the business apps in them. Records reach the page only as text, never as HTML.
'use strict';
// The link that RattleOS opens by itself signs this browser in for good. It then has a key that scripts can use and can't read, and that is never
// sent. At each start RattleOS shows first that it has the same key, and then this page does. What the page gets for it ends with that start, so
// another program at this address learns nothing that opens anything. The Mac app gets a link of its own each time and keeps nothing.
let token = '', entering;
const hex = b => [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, '0')).join(''), unhex = s => Uint8Array.from(s.match(/../g) || [], x => parseInt(x, 16));
const shelf = go => new Promise((yes, no) => { const r = indexedDB.open('rattle', 1); r.onupgradeneeded = () => r.result.createObjectStore('keys'); r.onerror = () => no(r.error); r.onsuccess = () => { const db = r.result, t = db.transaction('keys', 'readwrite'), q = go(t.objectStore('keys')); t.oncomplete = () => { db.close(); yes(q.result); }; t.onerror = t.onabort = () => { db.close(); no(t.error); }; }; });
const pass = key => { token = key; sessionStorage.setItem('token', key); return true; }; // AI setup and the monitor read it there.
async function comeBack() {
  const own = await shelf(s => s.get('own')).catch(() => null); if (!own || !crypto.subtle) return false;
  const send = body => fetch('/api/enter', { method: 'POST', body: JSON.stringify({ id: own.id, ...body }) }).then(r => r.ok ? r.json() : null), mine = hex(crypto.getRandomValues(new Uint8Array(16)));
  const first = await send({ mine }); if (!first) return false; const words = side => new TextEncoder().encode(`${side} ${location.port} ${mine} ${first.nonce}`);
  if (!await crypto.subtle.verify('HMAC', own.key, unhex(String(first.proof)), words('rattleos'))) throw Object.assign(Error('Another program answers at RattleOS’s address. Open RattleOS again, and it takes a new one.'), { stranger: true });
  const said = await send({ nonce: first.nonce, proof: hex(await crypto.subtle.sign('HMAC', own.key, words('browser'))) }); return !!said && pass(said.key);
}
const again = () => entering ||= comeBack().finally(() => entering = null);
const signed = (async () => {
  // RattleOS leaves no script of its own between its pages. One that is there came from another program that had this address before.
  const left = await navigator.serviceWorker?.getRegistrations().catch(() => []) || []; if (left.length) { // Asking for its newer one tells RattleOS, which makes the link and all that was given with it worthless.
    await Promise.all(left.map(r => r.update().catch(() => {}).then(() => r.unregister()))); history.replaceState(null, '', location.pathname); location.reload(); await new Promise(() => {});
  }
  const given = location.hash.slice(1); localStorage.removeItem('token'); if (given) history.replaceState(null, '', location.pathname);
  if (given && window.rattleApp) return pass(given);
  if (await again().catch(() => false) || !given) return;
  const r = await fetch('/api/browser', { method: 'POST', headers: { 'X-Token': given }, body: JSON.stringify({ do: 'let' }) }).catch(() => null); if (!r?.ok) return; const made = await r.json(); pass(made.key);
  // A private window may refuse to keep it. Then the next start takes one click.
  try { const key = await crypto.subtle.importKey('raw', unhex(made.secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign', 'verify']); await shelf(s => s.put({ id: made.id, key }, 'own')); localStorage.setItem('signed', Date.now()); } catch { /* As above. */ }
})();
const $ = id => document.getElementById(id), calm = matchMedia('(prefers-reduced-motion:reduce)').matches;
let S = {}, layer = 10, room = 1;

function h(tag, props, ...inside) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else if (k === 'class') e.className = v; else if (k in e && k !== 'list') e[k] = v; else e.setAttribute(k, v);
  }
  e.append(...inside.flat(Infinity).filter(x => x != null && x !== false)); return e;
}
const SVG = 'http://www.w3.org/2000/svg';
const icon = path => { const s = document.createElementNS(SVG, 'svg'), p = document.createElementNS(SVG, 'path'); s.setAttribute('viewBox', '0 0 24 24'); s.setAttribute('aria-hidden', 'true'); p.setAttribute('d', path); s.append(p); return s; };
const tile = app => h('img', { class: 'thing', src: `/art/icons/${app === APPS.companymodel ? 'memory' : app === APPS.predictions ? 'train' : Object.keys(APPS).find(id => APPS[id] === app)}.webp`, alt: '', draggable: false });
// The makers' own logos, in their own colors. A maker without one here gets its first letter, never a made-up sign.
const LOGOS = [[/claude|anthropic/i, 'claude', '#d97757'], [/gemini/i, 'googlegemini', '#8e75b2'], [/gmail|google/i, 'google', '#4285f4'], [/mistral/i, 'mistralai', '#fa520f'], [/ollama/i, 'ollama'], [/hugging ?face/i, 'huggingface', '#ffb000'],
  [/github/i, 'github'], [/^git\b/i, 'git', '#f05032'], [/postgres/i, 'postgresql', '#4f7fee'], [/grafana/i, 'grafana', '#f46800'], [/parquet/i, 'apacheparquet', '#50abf1'], [/sqlite/i, 'sqlite', '#4a9fd4'], [/python/i, 'python', '#4b8bbe'], [/mcp/i, 'modelcontextprotocol']];
const OURS = { Files: 'documents', Notes: 'memory', 'Web pages': 'connections', 'Factory machines': 'machine' };
function logo(name) {
  if (OURS[name]) return h('img', { class: 'logo', src: `/art/icons/${OURS[name]}.webp`, alt: '' });
  const known = LOGOS.find(([pattern]) => pattern.test(name));
  if (!known) return h('span', { class: 'logo letter', 'aria-hidden': 'true' }, name.trim()[0] || '');
  return h('span', { class: 'logo', style: `--logo:url(/art/logos/${known[1]}.svg)${known[2] ? `;background:${known[2]}` : ''}`, 'aria-hidden': 'true' });
}
// A photograph that shows the kind of machine or part, found by its name.
const KINDS = [['machines', 'mill', /mill|machining cent/i], ['machines', 'lathe', /lathe|turn/i], ['machines', 'laser', /laser|cutter/i], ['machines', 'clean', /clean/i], ['machines', 'oven', /oven|autoclave|cur(e|ing)|furnace/i], ['machines', 'printer', /print|additive/i], ['machines', 'tester', /test|vacuum|chamber/i],
  ['materials', 'screws', /screw|bolt|\bnuts?\b|fasten|rivet|washer/i], ['materials', 'magnetwire', /magnet wire|copper|winding/i], ['materials', 'wire', /wire|cable/i], ['materials', 'solar', /solar/i], ['materials', 'glass', /glass|lens|optic/i], ['materials', 'sensor', /sensor|cmos/i], ['materials', 'processor', /process|chip|fpga|controller|memory/i], ['materials', 'plug', /connector|plug|pin\b/i], ['materials', 'cell', /cell|batter/i],
  ['materials', 'fiber', /fib(er|re)|prepreg|cloth|fabric/i], ['materials', 'film', /film|foil|tape/i], ['materials', 'amplifier', /amplifier|module/i], ['materials', 'spring', /spring/i], ['materials', 'bearing', /bearing/i], ['materials', 'plate', /plate|sheet|slab/i], ['materials', 'bar', /\bbars?\b|\brods?\b|billet|tube|titanium|steel|alumin/i], ['goods', 'tracker', /tracker|camera/i], ['goods', 'wheel', /wheel|gyro/i], ['goods', 'radio', /radio|transceiver|transmitter/i], ['goods', 'sun', /sensor/i], ['goods', 'battery', /batter|cell/i], ['goods', 'panel', /panel|solar/i], ['goods', 'magnet', /magnet|torque/i], ['goods', 'harness', /harness|cable|wir/i], ['goods', 'blanket', /blanket|insulation|foil/i], ['goods', 'computer', /computer|board|controller/i], ['goods', 'ring', /ring|flange|adapter/i], ['goods', 'antenna', /antenna|dish/i]];
const photo = (folder, words) => { const found = KINDS.find(([f, , like]) => f === folder && like.test(words)); return found ? `/art/${folder}/${found[1]}.${folder === 'machines' ? 'jpg' : 'webp'}` : null; };
async function api(path, body, twice) {
  await signed; const r = await fetch(path, { method: body ? 'POST' : 'GET', headers: { 'X-Token': token }, body: body && JSON.stringify(body) }).catch(() => { throw Object.assign(Error('RattleOS is closed. Open it again and this page goes on by itself.'), { closed: true }); });
  if (r.status === 401) { if (!twice && !window.rattleApp && await again()) return api(path, body, true); locked(); throw Error('This browser isn’t signed in to RattleOS yet.'); }
  const data = await r.json(); if (!r.ok) throw Error(data.error); return data;
}
let toastTimer;
// `back` holds the changes that can be taken back, so that this can offer it.
function toast(text, bad, back = []) { $('toast').replaceChildren(text, back.length ? h('button', { class: 'plain', type: 'button', title: `${cmd}Z`, onclick: () => { $('toast').hidden = true; undoable = []; takeBack(back); } }, 'Undo') : ''); $('toast').className = bad ? 'bad' : ''; $('toast').hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(() => $('toast').hidden = true, back.length ? 12000 : bad ? 8000 : 3500); }
// What goes wrong is told to the person, in the words that came with it.
const oops = go => async (...a) => { try { return await go(...a); } catch (e) { toast(e.message, true); } };
const money = v => new Intl.NumberFormat(undefined, { style: 'currency', currency: S.company.currency }).format(v / 100);
const day = d => new Date(d + 'T00:00').toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: d.slice(0, 4) == new Date().getFullYear() ? undefined : 'numeric' });
const mark = (kind, text, more = '') => h('span', { class: `mark ${kind} ${more}` }, text);
async function refresh() { S = await api('/api/desk'); if (S.company) { known(); if (launch.wants) { const [id, go] = launch.wants; launch.wants = null; setTimeout(() => launch(id, go)); } for (const w of open.values()) w.update(); tray(); } return S; }
// Do one thing to the records, say what happened and show it everywhere.
async function act(name, args) { try { const r = await call(name, args); if (!r) return false; await refresh(); toast(r.done, false, ways([r])); return true; } catch (e) { toast(e.message, true); return false; } }
// Every change takes two steps. The first says exactly what would happen. The second does all of it, once, and is refused if the records
// changed in between. Whatever can be taken back is simply done, and says so. A paper that stays as it is comes with a look at it first.
// The answer is null if the person went back.
async function commit(wanted, title) {
  const meant = await api('/api/desk/do', { changes: wanted.map(([name, args]) => ({ name, arguments: args })) });
  const yes = !meant.changes.some(m => m.final) || await agree(meant.changes, title || meant.changes[0].label);
  const said = await api('/api/desk/confirm', { id: meant.id, yes });
  if (yes) undoable = ways(said.all); return yes ? said.all : null;
}
const call = async (name, args) => (await commit([[name, args]]))?.[0] ?? null;
// What would happen, line by line, with dates as people write them.
const facts = pairs => h('dl', {}, pairs.flatMap(([k, v], i) => [h('dt', {}, i && pairs[i - 1][0] === k ? '' : k), h('dd', {}, v.replace(/\b\d{4}-\d\d-\d\d\b/g, day))]));
const agree = (meant, title) => new Promise(tell => {
  const box = h('dialog', { class: 'agree', 'aria-label': title, onclose: () => { box.remove(); tell(box.returnValue === 'yes'); } }, h('form', { method: 'dialog' },
    h('h3', {}, title), meant.map(m => m.touched?.length ? effect(m.touched) : facts(m.details)), h('p', { class: 'dim' }, [...new Set(meant.map(m => m.final).filter(Boolean))].join(' ')),
    h('div', { class: 'ends' }, h('button', { class: 'do', value: 'no', formNoValidate: true }, 'Go back'), h('button', { class: 'do main', value: 'yes', autofocus: true }, title))));
  document.body.append(box); box.showModal();
});
// A name that opens the app it belongs to, at that record.
const see = (app, text, find = text) => h('button', { class: 'see', type: 'button', title: `Open in ${APPS[app].name}`, onclick: e => { e.stopPropagation(); launch(app, { find }); } }, text);
const button = (text, go, kind = 'small') => h('button', { class: 'do ' + kind, type: 'button', onclick: async e => { const b = e.currentTarget; b.disabled = true; try { await go(); } finally { b.disabled = false; } } }, text);

/* Windows */
const open = new Map();
const LINES = { min: 'M5 13h14', max: 'M6 6h12v12H6z', close: 'M6 6l12 12M18 6L6 18' };
function launch(id, go) {
  $('menu').hidden = true; $('start').setAttribute('aria-expanded', 'false'); spread(false);
  if (!S.company && id !== 'setup') { launch.wants = [id, go]; return; } // Opened before the records are here. It opens as soon as they are.
  let w = open.get(id); const app = APPS[id]; seekShut(); if (w && w.room !== room) enter(w.room);
  if (!w) {
    const el = h('section', { class: 'win', 'aria-label': app.name, tabIndex: -1 }), stage = $('windows').getBoundingClientRect(), n = open.size % 5;
    const width = Math.min(app.size[0], stage.width - 24), height = Math.min(app.size[1], stage.height - 24);
    Object.assign(el.style, { width: width + 'px', height: height + 'px', left: Math.max(12, Math.min((stage.width - width) / 2 + n * 24, stage.width - width - 12)) + 'px', top: Math.max(12, Math.min((stage.height - height) / 3 + n * 24, stage.height - height - 12)) + 'px' });
    const head = h('header', {}, h('h2', {}, app.bare ? '' : app.name), !['assistant', 'setup', 'mailreport', 'mcpdraft', 'predictions', 'companymodel'].includes(id) && h('button', { class: 'ai', title: `Ask about what this window shows (${cmd}J)`, onclick: () => beside(w) }, 'Ask AI'), !['proof', 'setup'].includes(id) && h('button', { class: 'ai rat', title: 'What the Rattle kernel allows and decided here', onclick: () => rattle(w) }, 'Rattle'), h('button', { title: 'Minimize', 'aria-label': 'Minimize', onclick: () => away(id) }, icon(LINES.min)), h('button', { class: 'size', title: 'Maximize', 'aria-label': 'Maximize', onclick: () => fill(el) }, icon(LINES.max)), h('button', { title: 'Close', 'aria-label': 'Close', onclick: () => shut(id) }, icon(LINES.close)));
    el.append(head, h('div', { class: 'grip' })); const ends = []; w = { el, id, room, update: () => {}, set closed(f) { ends.push(f); }, get closed() { return () => ends.splice(0).forEach(f => f()); } }; open.set(id, w);
    const parts = app.make(w); el.insertBefore(h('div', { class: 'parts' }, parts.show), el.lastChild); w.update = parts.update || w.update; w.go = parts.go;
    drag(head, el, false); drag(el.lastChild, el, true); head.ondblclick = e => e.target.closest('button') || fill(el);
    el.addEventListener('pointerdown', () => { if ($('windows').classList.contains('spread')) spread(false); front(id); }, true); $('windows').append(el); if (app.full) fill(el); w.update();
  }
  w.el.classList.remove('away'); front(id); w.el.focus({ preventScroll: true }); if (go && w.go) w.go(go); dock();
}
function front(id) { for (const w of open.values()) w.el.classList.toggle('front', w.id === id); const w = open.get(id); if (w) w.el.style.zIndex = ++layer; dock(); }
const last = () => [...open.values()].filter(w => w.room === room && !w.el.classList.contains('away')).sort((a, b) => b.el.style.zIndex - a.el.style.zIndex)[0];
function away(id) { open.get(id).el.classList.add('away'); front(last()?.id); }
function shut(id) { const w = open.get(id); w.closed(); open.delete(id); w.el.remove(); front(last()?.id); }
function place(el, l, t, w, hh) { Object.assign(el.style, { left: l + 'px', top: t + 'px', width: w + 'px', height: hh + 'px' }); }
function fill(el, side) {
  const b = $('windows').getBoundingClientRect(), now = [el.offsetLeft, el.offsetTop, el.offsetWidth, el.offsetHeight];
  el.classList.remove('full'); if (el.was && !side) { place(el, ...el.was); el.was = null; return; }
  el.was ||= now; if (side === 'left') place(el, 0, 0, b.width / 2, b.height); else if (side === 'right') place(el, b.width / 2, 0, b.width / 2, b.height); else { place(el, 0, 0, b.width, b.height); el.classList.add('full'); }
}
addEventListener('resize', () => { const b = $('windows').getBoundingClientRect(); for (const { el } of open.values()) if (el.classList.contains('full')) place(el, 0, 0, b.width, b.height); else { const wide = Math.min(el.offsetWidth, b.width - 24), high = Math.min(el.offsetHeight, b.height - 24); place(el, Math.max(12, Math.min(el.offsetLeft, b.width - wide - 12)), Math.max(12, Math.min(el.offsetTop, b.height - high - 12)), wide, high); } });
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
