'use strict';
/* Voice. Hold Space, or press Ctrl+Shift+Space or the microphone, and speak. In a text field the words are typed there.
   Sound goes only to the RattleOS that serves this page. A change is shown first, and done only after yes. */
const hear = { on: false, held: false, chain: Promise.resolve() }, spoken = { get on() { return localStorage.getItem('speak') !== 'off'; } };
const MIC = 'M12 15a3.500 3.500 0 0 0 3.500-3.500v-5a3.500 3.500 0 0 0-7 0v5A3.500 3.500 0 0 0 12 15zM5.500 11.500a6.500 6.500 0 0 0 13 0M12 18v3.500M8.500 21.500h7';
const EXAMPLES = ['Stop mill 2, spindle too hot', 'Seven star trackers left', 'Show overdue invoices', 'Search manuals for pump pressure', 'Open orders beside stock'];
const stage = h('section', { id: 'hear', hidden: true, role: 'dialog', 'aria-label': 'Voice' }), face = h('canvas', { class: 'dial', 'aria-hidden': 'true' }), asking = h('p', { class: 'asked-for' }), words = h('p', { class: 'words', 'aria-live': 'polite' }), more = h('div', { class: 'after' }), hint = h('small', { class: 'hint' });
const mute = h('button', { class: 'plain', onclick: () => { localStorage.setItem('speak', spoken.on ? 'off' : 'on'); speechSynthesis?.cancel(); label(); } }), label = () => { mute.textContent = spoken.on ? 'Turn spoken answers off' : 'Turn spoken answers on'; };
const mic = h('button', { id: 'mic', title: 'Speak (hold Space, or Ctrl+Shift+Space)', 'aria-label': 'Speak', 'aria-pressed': 'false', onpointerdown: e => e.preventDefault(), onclick: () => hear.on ? finish() : listen() }, icon(MIC));
stage.append(face, h('div', { class: 'talk' }, asking, words, more), h('footer', {}, hint, h('span', { class: 'gap' }), mute, h('button', { class: 'plain', onclick: () => leave() }, 'Close'))); $('world').append(stage); $('ask').after(mic); label(); mic.hidden = true;

/* The face. Nothing in it moves by itself for show: a tick is a piece of the voice, a second that is left, or the work that is going on. */
const TICKS = 120, still = matchMedia('(prefers-reduced-motion: reduce)'), sight = { mood: 'rest', since: 0, until: 0, word: 0, running: false, tall: new Float32Array(TICKS), sound: new Uint8Array(256) };
function mood(name, until = 0) {
  Object.assign(sight, { mood: name, until, since: performance.now() });
  if (!sight.running && !stage.hidden) { sight.running = true; requestAnimationFrame(draw); }
}
// Where the machine stands in the photograph, which covers the screen at any size.
function around(wide, high) {
  if (wide <= 820) return { x: wide / 2, y: high * .27, r: Math.min(wide * .32, high * .19) };
  const scale = Math.max(wide / 2560, high / 1440);
  const x = Math.min(wide * .8, wide / 2 + (.787 - .5) * 2560 * scale);
  return { x, y: high * .47, r: Math.min(high * .33, (wide - x) / 1.45) };  // The longest tick still has room beside the edge.
}
function draw(now) {
  if (stage.hidden) { sight.running = false; return; }
  const wide = face.clientWidth, high = face.clientHeight, sharp = devicePixelRatio || 1, pen = face.getContext('2d'), { x, y, r } = around(wide, high);
  if (face.width !== Math.round(wide * sharp) || face.height !== Math.round(high * sharp)) Object.assign(face, { width: Math.round(wide * sharp), height: Math.round(high * sharp) });
  pen.setTransform(sharp, 0, 0, sharp, 0, 0); pen.clearRect(0, 0, wide, high); pen.lineWidth = Math.max(1.5, r / 110); pen.lineCap = 'round';
  const scope = hear.on?.scope; if (scope) scope.getByteFrequencyData(sight.sound);
  const left = sight.mood === 'wait' ? Math.max(0, (sight.until - now) / 1000) : 0, head = still.matches ? 0 : (now - sight.since) / 1700 * TICKS % TICKS; sight.word *= .9;
  for (let i = 0; i < TICKS; i++) {
    const from = Math.abs((i + TICKS / 2) % TICKS - TICKS / 2), behind = (head - i + TICKS) % TICKS;  // The low tones are at the top, on both sides.
    const voice = scope ? sight.sound[2 + from] / 255 : sight.mood === 'speak' ? sight.word * (1 - from / TICKS) : 0;
    sight.tall[i] += (voice - sight.tall[i]) * .35;
    const lit = sight.mood === 'think' ? Math.max(.16, 1 - behind / 46) : sight.mood === 'wait' ? i < left ? 1 : .16 : .34 + sight.tall[i] * .66;
    const turn = i / TICKS * Math.PI * 2 - Math.PI / 2, far = r + r * (i % 10 ? .045 : .085) + sight.tall[i] * r * .3;
    pen.strokeStyle = `rgba(${lit > .5 ? '246,214,160' : '242,240,231'},${lit})`; pen.beginPath(); pen.moveTo(x + Math.cos(turn) * r, y + Math.sin(turn) * r); pen.lineTo(x + Math.cos(turn) * far, y + Math.sin(turn) * far); pen.stroke();
  }
  requestAnimationFrame(draw);
}

function show(text, extra = [], dim, over = '') { asking.textContent = over; words.textContent = text; words.classList.toggle('dim', !!dim); more.replaceChildren(...[extra].flat(3).filter(x => x != null && x !== false)); stage.hidden = false; if (!sight.running) mood(sight.mood); }
// What is worth knowing now, and what can be said, for as long as nobody has spoken.
function opening() {
  const first = S.summary?.needs?.[0], news = first && problem(null, first);
  return h('div', { class: 'brief' }, news && h('p', {}, h('b', {}, news.head), ` ${news.text}`), h('p', {}, `You could say “${tries()[0]}” or “${tries()[1]}”`));
}
function leave() { drop(); clearTimeout(hear.bye); speechSynthesis?.cancel(); if (hear.pending) { const { id } = hear.pending; hear.pending = null; api('/api/desk/confirm', { id, yes: false }).catch(() => {}); } hear.options = hear.before = null; stage.hidden = true; mood('rest'); }
const fade = ms => { clearTimeout(hear.bye); hear.bye = setTimeout(() => { if (!hear.on && !hear.pending) leave(); }, ms); };
// Only a voice that this computer has itself, so that no answer is sent away to be read out.
function speak(text) {
  return new Promise(done => { const s = window.speechSynthesis, voice = spoken.on && s?.getVoices().filter(v => v.localService).sort((a, b) => (b.lang === navigator.language) - (a.lang === navigator.language) || b.default - a.default)[0]; if (!voice || !text) return done(); s.cancel(); const u = new SpeechSynthesisUtterance(text.slice(0, 400)); u.voice = voice; u.lang = voice.lang; u.rate = 1.050; const end = () => { if (sight.mood === 'speak') mood('rest'); done(); }; u.onboundary = () => { sight.word = 1; }; u.onstart = () => { if (sight.mood !== 'wait') mood('speak'); }; u.onend = u.onerror = end; setTimeout(end, 25000); s.speak(u); });
}

/* Listening */
// While a change waits for yes or no, trouble with the microphone may not cover it.
function trouble(text, ms = 8000) { if (hear.pending) hint.textContent = `${text} Click Yes or No.`; else { show(text); fade(ms); } }
const typing = e => e && (e.matches('textarea') || e.matches('input') && /^(text|search|email|tel|url|)$/.test(e.type)) && !e.closest('#ask,#menu');
async function listen(options = {}) {
  if (hear.on || hear.starting) return; speechSynthesis?.cancel(); clearTimeout(hear.bye); hear.starting = true; hear.release = false;
  const into = !options.answer && typing(document.activeElement) ? document.activeElement : null, turn = { into, sent: [], heard: false, quiet: 0, floor: .01, began: performance.now(), answer: options.answer, more: options.more };
  if (!options.answer) { hear.options = null; hear.about = into ? null : meantHere(); if (hear.pending) await no(true); }
  if (!options.answer && !options.more) show('I’m listening.', opening()); if (!options.answer) mood('listen'); hint.textContent = options.more ? 'Ask the next thing. It closes by itself when you say nothing' : into && into.id !== 'need' ? 'Your words are typed where the cursor is' : hear.held ? 'Let go of the key when you’re done. Esc cancels' : 'Stops by itself after a pause. Esc cancels';
  try {
    turn.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    turn.audio = new AudioContext({ latencyHint: 'interactive' }); await turn.audio.audioWorklet.addModule('/ears.js');
    const node = turn.node = new AudioWorkletNode(turn.audio, 'ears', { numberOfOutputs: 0 }), source = turn.audio.createMediaStreamSource(turn.stream); source.connect(turn.scope = new AnalyserNode(turn.audio, { fftSize: 512, smoothingTimeConstant: .6 })); node.port.onmessage = e => piece(turn, e.data); source.connect(node);
    hear.on = turn; mic.setAttribute('aria-pressed', 'true'); stage.classList.add('live');
    turn.ready = api('/api/desk/voice', { start: true, locale: navigator.language }).then(r => { turn.id = r.id; send(turn); }); turn.ready.catch(e => { drop(); trouble(e.message); });
  } catch (e) { close(turn); hear.on = false; trouble(e.name === 'NotAllowedError' ? 'The microphone is blocked. Allow it for this page in the browser, then try again.' : e.name === 'NotFoundError' ? 'No microphone was found.' : e.message); }
  finally { hear.starting = false; if (hear.release) { hear.release = false; finish(); } }
}
function piece(turn, { sound, level }) {
  if (hear.on !== turn) return; turn.sent.push(new Uint8Array(sound));
  // The quietest recent sound is the room. Speech is clearly louder than that, also beside a machine.
  turn.floor = Math.min(level, turn.floor * 1.020 + .00005); const talking = level > Math.max(.012, turn.floor * 3); if (talking) { turn.heard = true; turn.quiet = 0; } else turn.quiet += 100;
  if (turn.id) send(turn); if (hear.held) return; if (turn.heard ? turn.quiet > 1300 : performance.now() - turn.began > 8000) finish();
}
function send(turn, last) {
  return hear.chain = hear.chain.catch(() => {}).then(async () => {
    if (!turn.id || (!turn.sent.length && !last) || turn.gone) return; const all = turn.sent.splice(0), sound = new Uint8Array(all.reduce((n, a) => n + a.length, 0)); let at = 0; for (const a of all) { sound.set(a, at); at += a.length; }
    let text = ''; for (let i = 0; i < sound.length; i += 8192) text += String.fromCharCode(...sound.subarray(i, i + 8192));
    const r = await api('/api/desk/voice', { id: turn.id, sound: btoa(text) || undefined, ...(last ? { end: true, dictate: !!turn.into } : {}) }); if (r.text && !last && !turn.gone) { if (turn.answer) hint.textContent = `I hear: ${r.text}`; else show(r.text, [], true); } return r;
  });
}
function close(turn) { turn.node?.port.close(); turn.node?.disconnect(); turn.stream?.getTracks().forEach(t => t.stop()); turn.audio?.close().catch(() => {}); mic.setAttribute('aria-pressed', 'false'); stage.classList.remove('live'); }
function drop() { const turn = hear.on; hear.held = false; if (!turn) return; hear.on = false; turn.gone = true; close(turn); if (turn.id) api('/api/desk/voice', { id: turn.id, cancel: true }).catch(() => {}); }
async function finish() {
  const turn = hear.on; hear.held = false; if (!turn) { hear.release = hear.starting; return; } hear.on = false; close(turn); hint.textContent = ''; if (!hear.pending) mood('think');
  try { await turn.ready; const r = await send(turn, true); if (turn.gone) return; const text = r?.text; if (!text) { if (turn.answer && hear.pending) { hint.textContent = 'I heard nothing. Click Yes or No, or speak again.'; return; } if (turn.more) return leave(); mood('rest'); show('I didn’t hear anything. Try again a little closer.'); return fade(4000); }
    if (turn.into?.id === 'need') { const typed = need.value.trim(); need.value = ''; under(); return await understand(`${typed} ${text}`.trim(), true); } if (turn.into) { if (!turn.into.isConnected) return leave(); const i = turn.into, a = i.selectionStart ?? i.value.length, b = i.selectionEnd ?? a, gap = a && !/\s$/.test(i.value.slice(0, a)) ? ' ' : ''; if (i.selectionStart == null) i.value += gap + text; else i.setRangeText(gap + text, a, b, 'end'); i.dispatchEvent(new Event('input', { bubbles: true })); return leave(); }
    await understand(text, true);
  } catch (e) { trouble(e.message); }
}

/* From words to an action. Typed commands (>) take the same way, without the microphone. */
async function understand(text, voice) {
  // On the start, what was typed is answered there, and so is a question that is still open there.
  if (!hear.pending && !hear.before && document.body.classList.contains('bare') && (!voice || talk.pending || talk.options || talk.into)) { leave(); return tell(text, voice); }
  if (!hear.pending && /^(undo|take (it|that) back)( that| it| please)*[.!]?$/i.test(text.trim())) { leave(); const last = undoable; undoable = []; return last.length ? takeBack(last) : toast('There is nothing to take back.'); }
  const named = text.toLowerCase().replace(/[.,!?]/g, '').replace(/^(please )?(open|show|start|go to|launch)( me)?( the)? /, '').trim(), t = !hear.pending && Object.values(TOOLS).find(t => t.name.toLowerCase() === named); if (t) { leave(); return t.go(); }
  const w = last(), cards = S.assistant?.cards.filter(c => c.state === 'waiting') || [], card = !hear.pending && w?.id === 'assistant' && cards.length === 1 ? cards[0] : null, before = hear.before, options = hear.options; hear.before = hear.options = null;
  const context = { app: w?.id, waiting: !!(hear.pending || card), options }, ask = (words, into) => api('/api/desk/say', { text: words, context, into }); if (!hear.pending) show(text);
  try {
    // What was pointed at while they spoke comes first, so that a few words are enough.
    const on = !hear.pending && !before && hear.about; hear.about = null; if (on) { const p = await api('/api/desk/point', { on: { kind: on.kind, id: on.id }, text }).catch(() => ({})); if (p.kind === 'do') return await propose({ ...p, label: p.changes[0].label, details: p.changes.flatMap(c => c.details), touched: p.changes.flatMap(c => c.touched) }, voice); }
    let a = before?.into ? await ask(text, before.into) : null; if (a?.kind !== 'do') a = await ask(before ? `${before.heard.replace(/[.?!]\s*$/, '')} ${text}` : text); if (before && a.kind !== 'do') { const alone = await ask(text); if (alone.kind !== 'solve') a = alone; }
    // A clear new request replaces the open question, and the change it asked about isn't made. Anything unclear leaves it open.
    if (hear.pending && !['yes', 'no', 'halt'].includes(a.kind)) { if (a.kind === 'stop') return no(); if (['help', 'more', 'choose', 'solve'].includes(a.kind) && voice) { hint.textContent = 'Say yes or no, or click.'; return; } await no(true); }
    await perform(a, text, voice, card);
  } catch (e) { trouble(e.message); }
}
const said = async (text, voice, ms = 2600) => { show(text); mood('rest'); if (voice) { await speak(text); if (goOn()) return; } fade(ms); };
// After an answer it listens once more, so that talking goes on without a key. It is plain to see, and silence ends it.
const goOn = () => { if (stage.hidden || hear.pending || hear.on || !spoken.on) return false; listen({ more: true }); return true; };
async function perform(a, text, voice, card) {
  const w = last(); const go = f => { leave(); return f(); };
  if (a.kind === 'halt') { await halt(true); return said('All AI is stopped.', voice, 5000); }
  if (a.kind === 'yes') { if (hear.pending) return yes(voice); if (card) { S.assistant = await api('/api/desk/decide', { id: card.id, approve: true }); await refresh(); return said(`${card.label}: ${S.assistant.cards.find(c => c.id === card.id)?.said || 'done'}`, voice); } }
  if (a.kind === 'no') { if (hear.pending) return no(); if (card) { S.assistant = await api('/api/desk/decide', { id: card.id, approve: false }); await refresh(); return said('Declined.', voice); } return leave(); }
  if (a.kind === 'pair') {
    const [left, right] = a.apps;
    if (![left, right].every(id => Object.hasOwn(APPS, id)) || left === right) return said('Choose two different apps.', voice);
    if (!S.company) return said('Set up your company first.', voice);
    if ($('windows').clientWidth < 760) return said('Make the desktop wider to fit two windows.', voice);
    if ([left, right].some(id => open.has(id) && open.get(id).room !== room)) return said('One window is on another desktop. Bring it here first.', voice);
    return go(() => {
      launch(left); launch(right);
      fill(open.get(left).el, 'left'); fill(open.get(right).el, 'right');
    });
  }
  if (a.kind === 'open' && Object.hasOwn(APPS, a.app)) return go(() => launch(a.app, a.find ? { find: a.find, ...a.given } : undefined));
  if (a.kind === 'do') return propose(a, voice);
  if (a.kind === 'look') return go(() => setLook({ [a.key]: a.value }));
  if (a.kind === 'control') return go(() => control({ what: a.what, value: a.value }));
  if (a.kind === 'window') { if (a.what === 'desktop') return go(() => enter(a.value)); if (a.what === 'all') return go(() => spread(true)); if (!w) return said('No window is open.', voice);
    return go(() => a.what === 'close' ? shut(w.id) : a.what === 'minimize' ? away(w.id) : a.what === 'maximize' ? w.el.classList.contains('full') || fill(w.el) : fill(w.el, a.what)); }
  if (a.kind === 'ask') { return go(() => { launch('assistant', a.text || text); if (voice) aloud(); }); }
  if (a.kind === 'answer') {
    if (!voice) { launch('answer', a.text); return said(a.say, false, 9000); }
    const found = await api('/api/desk/answer', { text: a.text }); show('', replies(found, text), false, text); mood('rest'); more.onclick = e => { if (e.target.closest('button')) setTimeout(() => { more.onclick = null; leave(); }); };
    await speak(a.say); if (!goOn()) fade(30000); return;
  }
  // An agent works on the start, where every step of it can be seen.
  if (a.kind === 'agent') return go(() => { [...open.values()].filter(w => w.room === room).forEach(w => away(w.id)); tell(text, voice); });
  if (a.kind === 'industry') return go(() => launch('industry', { text: a.text || text }));
  if (a.kind === 'solve') return go(() => solveFor(a.text || text));
  if (a.kind === 'stop') return leave();
  if (a.kind === 'choose' || a.kind === 'more') {
    const pick = o => perform2(o.then, voice); hear.options = a.options || null; hear.before = a.kind === 'more' && a.field !== 'text' ? { heard: a.heard || text, into: a.then?.kind === 'do' ? { name: a.then.name, arguments: a.then.arguments, field: a.field } : null } : null; const question = a.question || a.say;
    show(question, a.options ? h('div', { class: 'ends' }, a.options.map((o, i) => button(`${i + 1}. ${o.label}`, () => pick(o), ''))) : []); if (voice) { await speak(question); if (!stage.hidden) listen({ answer: true }); } return;
  }
  show(a.say || 'Try one of these.', h('div', { class: 'tries' }, EXAMPLES.map(t => h('button', { class: 'plain', onclick: () => understand(t) }, t)))); if (voice) speak(a.say); fade(12000);
}
// A picked option is what was understood before, so it only has to be prepared and shown.
const perform2 = (then, voice) => { hear.options = null; return then.kind === 'do' ? understand2(then, voice) : perform(then, then.heard || '', voice); };
async function understand2(then, voice) { try { await propose(await api('/api/desk/say', { text: '1', context: { options: [{ label: '1', then }] } }), voice); } catch (e) { show(e.message); fade(8000); } }
async function propose(a, voice) {
  if (!a.id) return said(a.say, voice, 7000); hear.pending = a; clearTimeout(hear.bye); const until = performance.now() + 120000;
  show(`${a.label}?`, [...asked(a.touched, a.details).filter(Boolean), h('div', { class: 'ends' }, button('No', () => no(), ''), button('Yes, do it', () => yes(), 'main'))]); hint.textContent = 'Nothing changes until you say yes. The dial shows the seconds left'; mood('wait', until);
  if (voice) { await speak(`${a.label}. ${a.details.map(([k, v]) => `${k}, ${v}`).join('. ')}. Yes or no?`); if (hear.pending === a && !stage.hidden) listen({ answer: true }); } else more.querySelector('.main').focus();
}
async function yes(voice) { const a = hear.pending; if (!a) return; hear.pending = null; drop(); speechSynthesis?.cancel(); try { const r = await api('/api/desk/confirm', { id: a.id, yes: true }); undoable = ways(r.all); await refresh(); if (undoable.length) toast(r.done, false, undoable); await said(r.done, voice); } catch (e) { show(e.message); fade(8000); } }
async function no(quiet) { const a = hear.pending; hear.pending = null; drop(); speechSynthesis?.cancel(); if (a) await api('/api/desk/confirm', { id: a.id, yes: false }).catch(() => {}); if (!quiet) said('Nothing was changed.'); }
// Read the assistant's answer out once it is there.
function aloud() { const count = S.assistant.chat.length; let tries = 0; const look = () => { const c = S.assistant.chat, t = c[c.length - 1]; if (c.length > count - 1 && t?.who === 'assistant' && t.text && !S.assistant.busy) return void speak(t.text); if (++tries < 600) setTimeout(look, 700); }; setTimeout(look, 700); }
const localCommand = text => understand(text, false);

/* Keys. Space works while nothing is being typed or pressed with it. */
let press; const idle = () => { const e = document.activeElement; return !e || e.id === 'need' && !e.value || !e.matches('input,select,textarea,button,a,iframe,summary,[contenteditable]') && !e.closest('.sheet'); };
addEventListener('keydown', e => {
  if (mic.hidden) return; if (e.code === 'Escape' && !stage.hidden) { e.stopImmediatePropagation(); return leave(); }
  const chord = e.code === 'Space' && e.ctrlKey && e.shiftKey, bare = e.code === 'Space' && !e.ctrlKey && !e.metaKey && !e.altKey && !e.shiftKey && idle(); if (!chord && !bare) return; e.preventDefault(); if (e.repeat || press) return;
  if (hear.on) { finish(); return; } press = { chord, at: performance.now() }; if (chord) { hear.held = true; listen(); } else press.timer = setTimeout(() => { press.going = hear.held = true; listen(); }, 180);
}, true);
addEventListener('keyup', e => { if (!press || e.code !== 'Space') return; const p = press; press = null; clearTimeout(p.timer); if (p.chord && performance.now() - p.at < 500) { hear.held = false; hint.textContent = 'Stops by itself after a pause. Esc cancels'; } else if (p.chord || p.going) finish(); }, true);
addEventListener('blur', () => { if (press) { press = null; if (hear.held) drop(), leave(); } });
api('/api/desk/voice').then(v => { mic.hidden = false; if (!v.ready) { mic.classList.add('off'); mic.title = v.why; } hear.why = v.ready ? null : v.why; }).catch(() => {}); mic.addEventListener('click', e => { if (hear.why) { e.stopImmediatePropagation(); toast(hear.why, true); } }, true);
