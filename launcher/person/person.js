'use strict';
/* A colleague's own start: the light, and behind it what matters to them. What somebody reads comes closer, and what can't wait never sinks below the
   second place. What they read is kept in their browser and told to nobody. */
const $ = id => document.getElementById(id), PLACES = [[.17, .3], [.83, .27], [.84, .54], [.16, .57], [.33, .08], [.69, .08]];
const read = JSON.parse(localStorage.getItem('read') || '{}'); let things = [], turn = null, telling = 0, key = localStorage.getItem('key') || '';
async function post(path, body = {}) {
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Key': key }, body: JSON.stringify(body) }), said = await r.json().catch(() => ({ error: 'That didn’t work.' }));
  if (r.status === 401) { key = ''; localStorage.removeItem('key'); } if (!r.ok) throw new Error(said.error); return said;
}
// Whoever has no key yet says their name, and waits until the owner has seen the same number and said yes.
let outside = false;
function welcome(why = '') {
  outside = true; key = ''; localStorage.removeItem('key'); $('field').hidden = false; $('mic').hidden = true; $('need').placeholder = $('need').ariaLabel = 'Your name'; $('need').value = localStorage.getItem('name') || ''; $('need').focus(); mood('rest');
  show('I’m Mellobell, the colleague who works on this computer.', [why, 'Tell me your name, and I’ll ask whoever runs me here to let you in.'].filter(Boolean).join(' '), [], true);
}
async function knock(name) {
  try {
    const { wait, number } = await post('/knock', { name }); localStorage.setItem('name', name); $('field').hidden = true; mood('think'); show(`Your number is ${number}.`, 'I’ve asked. They see the same number, and once they say yes, this page opens by itself.', [], true);
    for (;;) { await new Promise(r => setTimeout(r, 1500)); const said = await post('/knock', { wait }); if (said.key) { key = said.key; localStorage.setItem('key', key); break; } }
    outside = false; $('field').hidden = $('mic').hidden = false; $('need').placeholder = $('need').ariaLabel = 'What do you need?'; $('need').value = ''; start();
  } catch (e) { welcome(e.message); }
}
function end(label, does) { const el = document.createElement('button'); el.type = 'button'; el.textContent = label; el.onclick = () => does(el); return el; }
function show(say, more = '', rows = [], yours = false, a = {}) {
  $('say').textContent = say; $('say').classList.toggle('yours', yours); $('more').textContent = more; document.body.classList.toggle('told', !!say && !yours); $('letter').textContent = a.letter || ''; $('letter').hidden = !a.letter;
  $('ends').replaceChildren(...[a.act && end(a.act.label, () => ask('', false, { id: a.act.id, yes: true })), a.act && end('No', () => ask('', false, { id: a.act.id, yes: false })), a.offer && end(a.offer.label, () => ask(a.offer.text)),
    a.file && end('Save the files', () => save(a.file)), a.letter && end('Copy the letter', el => navigator.clipboard.writeText(a.letter).then(() => { el.textContent = 'Copied'; }, () => {})), ...(a.asks || []).map(x => end(x, () => ask(x)))].filter(Boolean));
  $('rows').replaceChildren(...rows.slice(0, 8).map(r => { const line = document.createElement('tr'); line.append(...r.map(c => { const one = document.createElement('td'); one.textContent = c; return one; })); return line; }));
}
function save(file) {
  const at = URL.createObjectURL(new Blob([Uint8Array.from(atob(file.zip), c => c.charCodeAt(0))], { type: 'application/zip' })), a = Object.assign(document.createElement('a'), { href: at, download: file.name });
  a.click(); setTimeout(() => URL.revokeObjectURL(at), 60000);
}
function ranked(all_, reads) {
  const all = [...all_].sort((a, b) => b.need + 3 * (reads[b.topic] || 0) - a.need - 3 * (reads[a.topic] || 0));
  all_.filter(x => x.soon).forEach((x, i) => { const at = all.indexOf(x); if (at > i + 1) { all.splice(at, 1); all.splice(i + 1, 0, x); } }); return all.slice(0, 6);
}
function place() {  // Whatever moves up stays on its side, so that nothing crosses the light.
  const all = ranked(things, read); for (let i = 0; i + 1 < all.length; i += 2) if ((all[i].at ?? 0) > (all[i + 1].at ?? 1)) [all[i], all[i + 1]] = [all[i + 1], all[i]];
  $('things').replaceChildren(...all.map((x, i) => { x.at = PLACES[i][0]; Object.assign(x.el.style, { left: `${PLACES[i][0] * 100}%`, top: `${PLACES[i][1] * 100}%`, fontSize: `${Math.max(15, Math.min(innerWidth / 48, 22) - i)}px` }); return x.el; }));
}
function voice(text, mine) {  // Only with a voice of this computer, so that no answer is sent away to be read out.
  const s = window.speechSynthesis, own = localStorage.getItem('speak') !== 'off' && s?.getVoices().filter(v => v.localService).sort((a, b) => (b.lang === navigator.language) - (a.lang === navigator.language) || b.default - a.default)[0];
  if (!own || !text) return mood('rest'); s.cancel(); const u = new SpeechSynthesisUtterance(text); u.voice = own; u.lang = own.lang; u.rate = 1.050; u.onstart = () => mood('speak'); u.onboundary = () => { sight.word = 1; }; u.onend = u.onerror = () => { if (telling === mine) mood('rest'); }; s.speak(u);
}
function take(list) {
  things = list.map(x => { const el = end(x.text, () => { read[x.topic] = Math.min(9, (read[x.topic] || 0) + 1); localStorage.setItem('read', JSON.stringify(read)); nod(); show(x.say, x.more, [], false, { offer: x.offer }); setTimeout(place, 900); }); el.className = x.soon ? 'soon' : ''; return { ...x, el }; });
}
async function ask(text, spoken, decided) {
  const mine = ++telling; window.speechSynthesis?.cancel(); show(text || 'One moment.', '', [], true); mood(decided?.yes ? 'work' : 'think');
  try { const a = await (decided ? post('/do', decided) : post('/ask', { text })); if (telling !== mine) return; if (a.done) { take(a.things); place(); done(); } else nod(); show(a.say, [a.more, a.private && spoken && 'I don’t read this one aloud.'].filter(Boolean).join(' '), a.rows, false, a); if (spoken && !a.private) voice(a.say, mine); else mood('rest'); }
  catch (e) { mood('rest'); show(e.message); }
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
async function finish() { const t = turn; if (!t) return; shut(t); mood('think'); try { const r = await send(t, true); if (r?.text) return ask(r.text, true); mood('rest'); show('I didn’t hear anything. Try again a little closer.'); } catch (e) { mood('rest'); show(e.message); } }
async function start() {
  if (!key && location.hash.length < 2) return welcome();
  try {
    if (location.hash.length > 1) { const code = location.hash.slice(1); history.replaceState(null, '', '/'); key = (await post('/in', { code })).key; localStorage.setItem('key', key); }
    const me = await post('/start'), hour = new Date().getHours(), first = me.name.split(' ')[0]; document.title = `Mellobell for ${me.name}`;
    take(me.things);
    if (me.new) {  // The first time it gets to know the work of this person, and tries itself before it says that it is ready.
      $('field').hidden = true; mood('think'); show(`Hello, ${first}. I’m Mellobell, your new colleague.`, 'Give me a moment to learn what your work needs. It never takes longer than 20 minutes.', [], true);
      const [a] = await Promise.all([post('/settle'), new Promise(r => setTimeout(r, 2600))]); $('field').hidden = false; ring(.6); mood('rest'); place(); return show(a.say, a.more);
    }
    place(); show(`Good ${hour < 12 ? 'morning' : hour < 18 ? 'afternoon' : 'evening'}, ${first}.`, things.length ? '' : 'Nothing needs you right now.', [], true);
  } catch (e) { if (!key) return welcome(e.message === 'I don’t know this browser yet.' ? '' : e.message); mood('rest'); $('field').hidden = true; show(e.message); }
}
lit($('sky')); sight.scope = () => turn?.scope; mood('rest'); addEventListener('resize', () => { if (things.length) place(); });
$('field').onsubmit = e => { e.preventDefault(); const text = $('need').value.trim(); if (text) { $('need').value = ''; outside ? knock(text) : ask(text); } }; $('mic').onclick = listen;
addEventListener('keydown', e => { if (e.key === 'Escape') { if (turn) shut(turn); window.speechSynthesis?.cancel(); telling++; mood('rest'); show(''); } }); start();
addEventListener('hashchange', () => { if (location.hash.length > 1) location.reload(); });  // A new link in the same window counts too.
