'use strict';
/* A colleague's own Mello: the light, one message and the field. It says the one thing that matters most to them, and a word is enough to answer. What
   they read is kept in their browser and told to nobody. Rattle OS behind it is for whoever looks after it, and this page has no way there. */
const $ = id => document.getElementById(id);
const read = JSON.parse(localStorage.getItem('read') || '{}'); let things = [], turn = null, telling = 0, last = null, asked = '', key = localStorage.getItem('key') || '';
async function post(path, body = {}) {
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Key': key }, body: JSON.stringify(body) }), said = await r.json().catch(() => ({ error: 'That didn’t work.' }));
  if (r.status === 401) { key = ''; localStorage.removeItem('key'); } if (!r.ok) throw new Error(said.error); return said;
}
// Whoever has no key yet says their name, and waits until the owner has seen the same number and said yes.
let outside = false;
function welcome(why = '') {
  outside = true; key = ''; localStorage.removeItem('key'); $('field').hidden = false; $('mic').hidden = true; $('need').placeholder = $('need').ariaLabel = 'Your name'; $('need').value = localStorage.getItem('name') || ''; $('need').focus(); mood('rest');
  show('I’m Mello, the colleague who works on this computer.', [why, 'Tell me your name, and I’ll ask whoever runs me here to let you in.'].filter(Boolean).join(' '), [], true);
}
async function knock(name) {
  try {
    const { wait, number } = await post('/knock', { name }); localStorage.setItem('name', name); $('field').hidden = true; mood('think'); show(`Your number is ${number}.`, 'I’ve asked. They see the same number, and once they say yes, this page opens by itself.', [], true);
    for (;;) { await new Promise(r => setTimeout(r, 1500)); const said = await post('/knock', { wait }); if (said.key) { key = said.key; localStorage.setItem('key', key); break; } }
    outside = false; $('field').hidden = $('mic').hidden = false; $('need').placeholder = $('need').ariaLabel = 'What do you need?'; $('need').value = ''; start();
  } catch (e) { welcome(e.message); }
}
const NEXT = a => a.act ? `${/[?]$/.test(a.act.label) ? a.act.label : `${a.act.label}?`} Yes or no?` : a.offer ? a.offer.asks || `${a.offer.label}?` : a.file ? 'Shall I save the files?' : '';
function show(say, more = '', rows = [], yours = false, a = {}) {
  last = yours ? null : { ...a, say }; if (yours) { $('mine').textContent = asked; return reply($('say'), [say, more].filter(Boolean).join(' ')); }
  const names = /\b(?:which|who|whom|list|what are|all)\b/i.test(asked) ? rows.map(r => r[0]) : [], list = names.length && !names.some(n => say.includes(n)) ? `${new Intl.ListFormat('en', { type: 'conjunction' }).format(names.length > 5 ? [...names.slice(0, 4), `${names.length - 4} more`] : names)}.` : '';
  $('mine').textContent = asked; reply($('say'), [say, list, more, NEXT(a)].filter(Boolean).join(' ')); $('letter').textContent = a.letter || ''; $('letter').hidden = !a.letter; $('rows').hidden = true;
  $('rows').replaceChildren(...rows.slice(0, 30).map(r => { const line = document.createElement('tr'); line.append(...r.map(c => { const one = document.createElement('td'); one.textContent = c; return one; })); return line; }));
}
// The tiles that whoever looks after IT chose. One tap runs its steps in order, and a step that needs a yes waits for it.
let queue = [], before_ = [], mine_ = [], label = '';
function picture(path) {
  const ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns, 'svg'), line = document.createElementNS(ns, 'path');  // The name of the drawing language. Nothing is loaded from it.
  svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('aria-hidden', 'true'); line.setAttribute('d', path); svg.append(line); return svg;
}
const roomy = matchMedia('(min-width: 1120px)');
roomy.addEventListener('change', () => dock(!!mine_.length && roomy.matches && localStorage.getItem('tiles') !== 'hidden'));
function dock(open) {
  $('tiles').hidden = !open; $('side').setAttribute('aria-expanded', open); $('side').title = open ? 'Hide the tiles' : 'Show the tiles'; $('side').setAttribute('aria-label', $('side').title); document.body.classList.toggle('docked', open);
}
let open_ = '';
function icon(t) { const i = document.createElement('i'); i.style.background = `linear-gradient(160deg, ${t.to}, ${t.from})`; i.append(picture(t.path)); return i; }
function button_(kind, ...inside) { const b = document.createElement('button'); b.type = 'button'; b.className = kind; b.append(...inside); return b; }
function text_(tag, words) { const e = document.createElement(tag); e.textContent = words; return e; }
function drawTiles() {
  const app = mine_.find(t => t.name === open_ && t.rows); $('tiles').classList.toggle('open', !!app);
  if (!app) return $('tiles').replaceChildren(...mine_.map(t => { const b = button_('app', icon(t), text_('span', t.name)); b.onclick = () => { if (t.rows) { open_ = t.name; drawTiles(); } else run(t); }; return b; }));
  const back = button_('back', picture('M15 5l-7 7 7 7'), icon(app), text_('b', app.name), text_('small', 'beta')); back.setAttribute('aria-label', `Back from ${app.name}`); back.onclick = () => { open_ = ''; drawTiles(); };
  $('tiles').replaceChildren(back, ...app.rows.map(r => { const b = button_('row', text_('span', r.name)); b.onclick = () => { if (!roomy.matches) dock(false); nod(); queue = []; before_ = []; label = ''; ask(r.ask, false, null, true); }; return b; }));
}
function hand(tiles) {
  mine_ = tiles || []; $('side').hidden = !mine_.length; if (!$('side').firstChild) $('side').append(picture('M5 5h5v5H5zM14 5h5v5h-5zM5 14h5v5H5zM14 14h5v5h-5z'));
  drawTiles(); dock(!!mine_.length && roomy.matches && localStorage.getItem('tiles') !== 'hidden');
}
$('side').onclick = () => { dock($('tiles').hidden); localStorage.setItem('tiles', $('tiles').hidden ? 'hidden' : 'shown'); };
function run(tile) { if (!roomy.matches) dock(false); nod(); queue = [...tile.asks]; before_ = []; label = tile.asks.length > 1 ? tile.name : ''; nextStep(); }
function nextStep() { const next = queue.shift(); if (next) ask(next, false, null, true); }
// A word stands for what Mello offered.
function word(text) {
  const t = plainly(text), a = last; if (!a) return false; if (SHOW.test(t) && a.rest) { asked = text; show(a.rest); return true; } if (SHOW.test(t) && $('rows').rows.length) { $('rows').hidden = false; return true; }
  if (/^copy (?:it|that|the letter)$/.test(t) && a.letter) { navigator.clipboard.writeText(a.letter).then(() => { asked = text; show('Copied.'); }, () => show('The browser didn’t let me copy it. Mark the text and copy it yourself.')); return true; }
  if (a.act && (YES.test(t) || NO.test(t))) { asked = text; ask('', false, { id: a.act.id, yes: YES.test(t) }); return true; }
  if (YES.test(t) && (a.offer || a.file)) { if (a.offer) { nod(); ask(a.offer.text); } else save(a.file); return true; } if (NO.test(t) && NEXT(a)) { asked = text; show('All right.'); return true; } return false;
}
function save(file) {
  const at = URL.createObjectURL(new Blob([Uint8Array.from(atob(file.zip), c => c.charCodeAt(0))], { type: 'application/zip' })), a = Object.assign(document.createElement('a'), { href: at, download: file.name });
  a.click(); setTimeout(() => URL.revokeObjectURL(at), 60000);
}
function ranked(all_, reads) {
  const all = [...all_].sort((a, b) => b.need + 3 * (reads[b.topic] || 0) - a.need - 3 * (reads[a.topic] || 0));
  all_.filter(x => x.soon).forEach((x, i) => { const at = all.indexOf(x); if (at > i + 1) { all.splice(at, 1); all.splice(i + 1, 0, x); } }); return all.slice(0, 6);
}
function voice(text, mine) {  // Only with a voice of this computer, so that no answer is sent away to be read out.
  const s = window.speechSynthesis, own = localStorage.getItem('speak') !== 'off' && s?.getVoices().filter(v => v.localService).sort((a, b) => (b.lang === navigator.language) - (a.lang === navigator.language) || b.default - a.default)[0];
  if (!own || !text) return mood('rest'); s.cancel(); const u = new SpeechSynthesisUtterance(text); u.voice = own; u.lang = own.lang; u.rate = 1.050; u.onstart = () => mood('speak'); u.onboundary = () => { sight.word = 1; }; u.onend = u.onerror = () => { if (telling === mine) mood('rest'); }; s.speak(u);
}
// The one thing that matters most is said, and counts as read.
function first(before) {
  const x = ranked(things, read)[0]; if (!x) return show(`${before} Nothing needs you right now.`); read[x.topic] = Math.min(9, (read[x.topic] || 0) + 1); localStorage.setItem('read', JSON.stringify(read)); show(`${before} ${x.say}`, x.more, [], false, { offer: x.offer });
}
async function ask(text, spoken, decided, tile) {
  const mine = ++telling, before = last; asked = text || asked; window.speechSynthesis?.cancel(); show('', '', [], true); mood(decided?.yes ? 'work' : 'think');
  try { const a = await (decided ? post('/do', decided) : post('/ask', { text, tile })); if (telling !== mine) return; if (a.call) calls.open(); if (a.done) { things = a.things || things; done(); } else nod();
    if (queue.length && !a.act) { before_.push(a.say); return nextStep(); }  // The next step, and then everything at once.
    if (before_.length) { a.say = [...before_, a.say].join('\n'); before_ = []; }
    show(a.say, [a.more, a.private && spoken && 'I don’t read this one aloud.'].filter(Boolean).join(' '), a.rows, false, a); if (label && !queue.length) { $('mine').textContent = label; label = ''; } if (spoken && !a.private) voice(a.say, mine); else mood('rest'); }
  catch (e) { queue = []; before_ = []; mood('rest'); show(e.message, '', [], false, decided && before?.act ? { act: before.act } : {}); }
}
async function listen() {
  if (turn) return finish(); window.speechSynthesis?.cancel(); telling++; const t = turn = { sent: [], quiet: 0, floor: .01, began: performance.now(), chain: Promise.resolve() };
  try {
    t.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } }); t.audio = new AudioContext({ latencyHint: 'interactive' }); await t.audio.audioWorklet.addModule('/ears.js');
    const from = t.audio.createMediaStreamSource(t.stream), node = t.node = new AudioWorkletNode(t.audio, 'ears', { numberOfOutputs: 0 }); from.connect(t.scope = new AnalyserNode(t.audio, { fftSize: 512 })); node.port.onmessage = e => piece(t, e.data); from.connect(node);
    show('I’m listening.', '', [], true); mood('listen'); $('mic').textContent = 'Done'; t.id = (await post('/voice', { start: true, locale: navigator.language })).id;
  } catch (e) { shut(t); mood('rest'); show(e.name === 'NotAllowedError' ? 'The microphone is blocked. Allow it for this page, or type.' : e.message); }
}
function piece(t, { sound, level }) {
  if (turn !== t) return; t.sent.push(new Uint8Array(sound)); t.floor = Math.min(level, t.floor * 1.020 + .00005); if (level > Math.max(.012, t.floor * 3)) { t.heard = true; t.quiet = 0; } else t.quiet += 100;
  if (t.quiet === 200 && t.text) nod(); send(t).catch(() => {}); if (t.heard ? t.quiet > patience(t.text) : performance.now() - t.began > 8000) finish();
}
const send = (t, end) => t.chain = t.chain.then(async () => {
  if (!t.id || !t.sent.length && !end) return; let raw = ''; for (const a of t.sent.splice(0)) for (let i = 0; i < a.length; i += 8192) raw += String.fromCharCode(...a.subarray(i, i + 8192));
  const r = await post('/voice', { id: t.id, sound: raw ? btoa(raw) : undefined, ...(end && { end: true }) }); if (r.text) { t.text = r.text; if (!end) show(r.text, '', [], true); } return r;
});
function shut(t) { turn = null; $('mic').textContent = 'Speak'; t.node?.port.close(); t.stream?.getTracks().forEach(x => x.stop()); t.audio?.close().catch(() => {}); }
async function finish() { const t = turn; if (!t) return; shut(t); mood('think'); try { const r = await send(t, true); if (r?.text) return word(r.text) || ask(r.text, true); mood('rest'); show('I didn’t hear anything. Try again a little closer.'); } catch (e) { mood('rest'); show(e.message); } }
async function start() {
  if (!key && location.hash.length < 2) return welcome();
  try {
    if (location.hash.length > 1) { const code = location.hash.slice(1); history.replaceState(null, '', '/'); key = (await post('/in', { code })).key; localStorage.setItem('key', key); }
    const me = await post('/start'), hour = new Date().getHours(), name = me.name.split(' ')[0]; document.title = `Mello for ${me.name}`;
    things = me.things; hand(me.tiles);
    if (me.new) {  // The first time it gets to know the work of this person, and tries itself before it says that it is ready.
      $('field').hidden = true; mood('think'); show(`Hello, ${name}. I’m Mello, your new colleague.`, 'Give me a moment to learn what your work needs. It never takes longer than 20 minutes.', [], true);
      const [a] = await Promise.all([post('/settle'), new Promise(r => setTimeout(r, 2600))]); $('field').hidden = false; ring(.6); mood('rest'); return show(a.say, '', [], false, { offer: things[0]?.offer, rest: a.more });
    }
    first(`Good ${hour < 12 ? 'morning' : hour < 18 ? 'afternoon' : 'evening'}, ${name}.`);
  } catch (e) { if (!key) return welcome(e.message === 'I don’t know this browser yet.' ? '' : e.message); mood('rest'); $('field').hidden = true; show(e.message); }
}
lit($('sky')); sight.scope = () => turn?.scope; mood('rest');
$('field').onsubmit = e => { e.preventDefault(); const text = $('need').value.trim(); if (text) { $('need').value = ''; outside ? knock(text) : word(text) || (queue = [], before_ = [], label = '', ask(text)); } }; $('mic').onclick = listen;
addEventListener('keydown', e => { if (e.key === 'Escape') { if (turn) shut(turn); window.speechSynthesis?.cancel(); telling++; mood('rest'); show(''); } }); start();
addEventListener('focus', () => { if (key && !outside) post('/start').then(me => hand(me.tiles), () => {}); });  // IT may have changed them.
addEventListener('hashchange', () => { if (location.hash.length > 1) location.reload(); });  // A new link in the same window counts too.
