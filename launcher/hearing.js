'use strict';
/* Voice. Hold Space, or press Ctrl+Shift+Space or the microphone, and speak. In a text field the words are typed there.
   Sound goes only to the Rattle OS that serves this page. A change is shown first, and done only after yes. */
const hear = { on: false, held: false, chain: Promise.resolve() }, spoken = { get on() { return localStorage.getItem('speak') !== 'off'; } };
const MIC = 'M12 15a3.500 3.500 0 0 0 3.500-3.500v-5a3.500 3.500 0 0 0-7 0v5A3.500 3.500 0 0 0 12 15zM5.500 11.500a6.500 6.500 0 0 0 13 0M12 18v3.500M8.500 21.500h7';
const EXAMPLES = ['Stop mill 2, spindle too hot', 'Seven star trackers left', 'Show overdue invoices', 'Search manuals for pump pressure', 'Open the orders'];
const stage = h('section', { id: 'hear', hidden: true, role: 'dialog', 'aria-label': 'Voice' }), face = lit(), asking = h('p', { class: 'asked-for' }), words = h('p', { class: 'words', 'aria-live': 'polite' }), more = h('div', { class: 'after' }), hint = h('small', { class: 'hint' });
sight.scope = () => hear.on?.scope;
const mute = h('button', { class: 'plain', onclick: () => { localStorage.setItem('speak', spoken.on ? 'off' : 'on'); speechSynthesis?.cancel(); label(); } }), label = () => { mute.textContent = spoken.on ? 'Turn spoken answers off' : 'Turn spoken answers on'; };
const mic = h('button', { id: 'mic', title: 'Speak (hold Space, or Ctrl+Shift+Space)', 'aria-label': 'Speak', 'aria-pressed': 'false', onpointerdown: e => e.preventDefault(), onclick: () => hear.on ? finish() : listen() }, icon(MIC));
stage.append(face, h('div', { class: 'talk' }, asking, words, more), h('footer', {}, hint, h('span', { class: 'gap' }), better.offer, mute, h('button', { class: 'plain', onclick: () => leave() }, 'Close'))); $('world').append(stage); $('tray').before(mic); label(); mic.hidden = true;

function show(text, extra = [], dim, over = '') { asking.textContent = over; words.textContent = text; words.classList.toggle('dim', !!dim); more.replaceChildren(...[extra].flat(3).filter(x => x != null && x !== false)); stage.hidden = false; move(); }
// What is worth knowing now, and what can be said, for as long as nobody has spoken.
function opening() {
  const first = S.summary?.needs?.[0], news = first && problem(null, first);
  return h('div', { class: 'brief' }, news && h('p', {}, h('b', {}, news.head), ` ${news.text}`), h('p', {}, `You could say “${tries()[0]}” or “${tries()[1]}”`));
}
// The first time on a day that somebody talks to it, it says good morning and what needs them, as a colleague would.
const today_ = () => { const now = new Date(), day = now.toDateString(), first = S.summary?.needs?.[0]; if (!S.company || localStorage.getItem('spoke') === day) return ''; localStorage.setItem('spoke', day); const news = first && problem(null, first); return `Good ${now.getHours() < 12 ? 'morning' : now.getHours() < 18 ? 'afternoon' : 'evening'}. ${news ? `${news.head} ${news.text}` : 'Nothing needs you right now.'} What can I do for you?`; };
function leave() { drop(); if (need.placeholder === LISTENS) need.placeholder = 'Ask anything'; clearTimeout(hear.bye); speechSynthesis?.cancel(); if (hear.pending) { const { id } = hear.pending; hear.pending = null; api('/api/desk/confirm', { id, yes: false }).catch(() => {}); } hear.options = hear.before = null; stage.hidden = true; mood('rest'); hear.asks?.(null); }
const fade = ms => { clearTimeout(hear.bye); hear.bye = setTimeout(() => { if (!hear.on && !hear.pending) leave(); }, ms); };
// Only a voice that this computer has itself, so that no answer is sent away to be read out.
const voices = () => new Promise(done => { const s = window.speechSynthesis; if (!s || s.getVoices().length) return done(); s.addEventListener('voiceschanged', done, { once: true }); setTimeout(done, 700); });
async function speak(text, goesOn) {
  await voices(); if (text && spoken.on && !goesOn) nod(); return new Promise(done => { const s = window.speechSynthesis, voice = spoken.on && s?.getVoices().filter(v => v.localService).sort((a, b) => (b.lang === navigator.language) - (a.lang === navigator.language) || b.default - a.default)[0]; if (!voice || !text) return done(); if (!goesOn) s.cancel(); const u = new SpeechSynthesisUtterance(text.slice(0, 400)); u.voice = voice; u.lang = voice.lang; u.rate = 1.050; const end = () => { if (sight.mood === 'speak') mood('rest'); done(); }; u.onboundary = () => { sight.word = 1; }; u.onstart = () => { if (sight.mood !== 'wait') mood('speak'); }; u.onend = u.onerror = end; setTimeout(end, 25000); s.speak(u); });
}

/* A question of Mello's own. It asks aloud and takes what is said or typed. Gives {text, voice}, one of `offers`, or null if the person leaves. */
function wonder(question, about, placeholder, offers = {}) {
  return new Promise(done => {
    hear.asks?.(null); const end = given => { if (hear.asks !== end) return; hear.asks = null; drop(); speechSynthesis?.cancel(); done(given); }; hear.asks = end;
    const again = () => { if (hear.why) return toast(hear.why, true); field.blur(); listen({ answer: true, then: text => { if (hear.asks !== end) return; if (text) end({ text, voice: true }); else hint.textContent = 'I heard nothing. Say it again, or type it.'; } }); };
    const field = h('input', { maxLength: 400, placeholder, 'aria-label': question, autocomplete: 'off', oninput: () => { drop(); speechSynthesis?.cancel(); } });
    show(question, [about && h('p', { class: 'brief' }, about), h('form', { class: 'reply', onsubmit: e => { e.preventDefault(); if (field.value.trim()) end({ text: field.value.trim() }); } }, field, h('button', { class: 'do main' }, 'Go on'), !hear.why && h('button', { type: 'button', class: 'do', onclick: again }, 'Say it')),
      Object.keys(offers).length > 0 && h('div', { class: 'tries' }, Object.entries(offers).map(([name, given]) => h('button', { class: 'plain', type: 'button', onclick: () => end(given) }, name)))]);
    hint.textContent = ''; speak(question).then(() => { if (hear.asks !== end) return; if (hear.why || field.value) field.focus(); else again(); });
  });
}
// "Our company is called Fjord Bikes." is an answer, and only the last two words are the name.
const nameIn = text => text.trim().replace(/[.!?,\s]+$/, '').replace(/^(?:(?:well|hi|hello|hey|yes|okay|um|uh)\b[,. ]*)*(?:(?:it|that|this)(?:['’]s| is)(?: called| named)? |(?:my|our|the) (?:company|business|firm|shop|name)(?:['’]s name)?(?:['’]s| is)(?: called| named)? |(?:we|i)(?:['’]re| are|['’]m| am)(?: called| named| from| at| with)? |(?:i|we) work (?:at|for) |call (?:it|us) )/i, '').slice(0, 80);
// The first day. Like any new colleague it says who it is, asks where it is and what is done there, and then what to do first.
async function meet() {
  const example = { example: true }, spell = { spell: true };
  let given = await wonder('Hello. I’m Mello, your new colleague. What is your company called?', 'What you tell me stays on this computer.', 'The name of your company', { 'Show me an example first': example });
  if (!given) return; if (given === example || /\b(?:an|the) example\b/i.test(given.text)) { leave(); return sample(); }
  try { S = await api('/api/desk/start', { name: nameIn(given.text) || given.text, currency: money5(), tax: '0', sample: false }); } catch (e) { return show(e.message); }
  $('hello').hidden = true; localStorage.setItem('spoke', new Date().toDateString()); await ready();
  do {
    given = await wonder(`Good to meet you. What do you do at ${S.company.name}?`, null, 'We service rooftop units, with 40 technicians', { [`The name isn’t ${S.company.name}`]: spell });
    if (given === spell) { const name = await wonder('How is it spelled?', null, S.company.name); if (name) S = await api('/api/desk/start', { rename: true, name: nameIn(name.text) || name.text }).catch(e => { toast(e.message, true); return S; }); if (!name) given = null; }
  } while (given === spell);
  if (!given) return; await api('/api/desk/industry', { do: 'say', text: given.text }).catch(() => null);
  given = await wonder('Thank you. And what is your own work there?', null, 'Supply chain, finance, customer service…', { 'Hand over a file': 'file', 'Show me your database': 'base' });
  if (!given) return; if (given === 'file' || given.text && wantsIn(given.text)) { leave(); return given === 'file' ? chooseList() : tell(given.text, given.voice); } if (given === 'base') { leave(); return theirs(); }
  leave(); try { await firstDay(given.text, given.voice); } catch { talk.turns.lastChild?.remove(); await tell(given.text, given.voice); }
}

/* Listening */
// While a change waits for yes or no, trouble with the microphone may not cover it.
function trouble(text, ms = 8000) { if (hear.pending) hint.textContent = `${text} Click Yes or No.`; else if (hear.asks) hint.textContent = `${text} You can type it as well.`; else { show(text); fade(ms); } }
const typing = e => e && (e.matches('textarea') || e.matches('input') && /^(text|search|email|tel|url|)$/.test(e.type)) && !e.closest('#ask,#menu');
async function listen(options = {}) {
  if (hear.on || hear.starting) return void (hear.starting && speechSynthesis?.cancel()); hear.telling = null; speechSynthesis?.cancel(); clearTimeout(hear.bye); hear.starting = true; hear.release = false;
  const into = !options.answer && typing(document.activeElement) ? document.activeElement : null, turn = { into, sent: [], heard: false, quiet: 0, floor: .01, began: performance.now(), answer: options.answer, more: options.more, then: options.then };
  if (!options.answer) { hear.options = null; hear.about = into ? null : meantHere(); if (hear.pending) await no(true); }
  const day_ = !options.answer && !options.more && !into && !hear.held && !hear.pending && today_(); if (day_) { show(day_); await speak(day_); if (stage.hidden) { hear.starting = false; return; } }
  if (!options.answer && !options.more) show('I’m listening.', opening()); if (!options.answer) mood('listen'); hint.textContent = options.more ? 'Ask the next thing. It closes by itself when you say nothing' : into && into.id !== 'need' ? 'Your words are typed where the cursor is' : hear.held ? 'Let go of the key when you’re done. Esc cancels' : 'Stops by itself after a pause. Esc cancels';
  try {
    turn.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    turn.audio = new AudioContext({ latencyHint: 'interactive' }); await turn.audio.audioWorklet.addModule('/ears.js');
    const node = turn.node = new AudioWorkletNode(turn.audio, 'ears', { numberOfOutputs: 0 }), source = turn.audio.createMediaStreamSource(turn.stream); source.connect(turn.scope = new AnalyserNode(turn.audio, { fftSize: 512, smoothingTimeConstant: .6 })); node.port.onmessage = e => piece(turn, e.data); source.connect(node);
    hear.on = turn; mic.setAttribute('aria-pressed', 'true'); stage.classList.add('live');
    turn.ready = api('/api/desk/voice', { start: true, locale: navigator.language }).then(r => { turn.id = r.id; turn.live = r.live; send(turn); }); turn.ready.catch(e => { drop(); trouble(e.message); });
  } catch (e) { close(turn); hear.on = false; trouble(e.name === 'NotAllowedError' ? 'The microphone is blocked. Allow it for this page in the browser, then try again.' : e.name === 'NotFoundError' ? 'No microphone was found.' : e.message); }
  finally { hear.starting = false; if (hear.release) { hear.release = false; finish(); } }
}
function piece(turn, { sound, level }) {
  if (hear.on !== turn) return; turn.sent.push(new Uint8Array(sound));
  // The quietest recent sound is the room. Speech is clearly louder than that, also beside a machine.
  turn.floor = Math.min(level, turn.floor * 1.020 + .00005); const talking = level > Math.max(.012, turn.floor * 3); if (talking) { turn.heard = true; turn.quiet = 0; } else turn.quiet += 100;
  if (turn.quiet === 200 && (turn.text || turn.live === false && turn.heard) && !hear.held) nod();  // It shows at once that it noticed.
  if (turn.id) send(turn); if (hear.held) return; if (turn.heard ? turn.quiet > (turn.live === false ? 900 : patience(turn.text, turn.answer)) : performance.now() - turn.began > 8000) finish();
}
function send(turn, last) {
  return hear.chain = hear.chain.catch(() => {}).then(async () => {
    if (!turn.id || (!turn.sent.length && !last) || turn.gone) return; const all = turn.sent.splice(0), sound = new Uint8Array(all.reduce((n, a) => n + a.length, 0)); let at = 0; for (const a of all) { sound.set(a, at); at += a.length; }
    let text = ''; for (let i = 0; i < sound.length; i += 8192) text += String.fromCharCode(...sound.subarray(i, i + 8192));
    const r = await api('/api/desk/voice', { id: turn.id, sound: btoa(text) || undefined, ...(last ? { end: true, dictate: !!turn.into } : {}) }); if (r.text) turn.text = r.text; if (r.text && !last && !turn.gone) { if (turn.answer) hint.textContent = `I hear: ${r.text}`; else show(r.text, [], true); } return r;
  });
}
function close(turn) { turn.node?.port.close(); turn.node?.disconnect(); turn.stream?.getTracks().forEach(t => t.stop()); turn.audio?.close().catch(() => {}); mic.setAttribute('aria-pressed', 'false'); stage.classList.remove('live'); }
function drop() { const turn = hear.on; hear.held = false; if (!turn) return; hear.on = false; turn.gone = true; close(turn); if (turn.id) api('/api/desk/voice', { id: turn.id, cancel: true }).catch(() => {}); }
async function finish() {
  const turn = hear.on; hear.held = false; if (!turn) { hear.release = hear.starting; return; } hear.on = false; close(turn); hint.textContent = ''; if (!hear.pending) mood('think');
  try { await turn.ready; const r = await send(turn, true); if (turn.gone) return; const text = r?.text; if (!text || turn.floor > .015) offerBetter(); if (turn.then) { mood('rest'); return turn.then(text || ''); } if (!text) { if (turn.answer && hear.pending) { hint.textContent = 'I heard nothing. Click Yes or No, or speak again.'; return; } if (turn.more) return leave(); mood('rest'); show('I didn’t hear anything. Try again a little closer.'); return fade(4000); }
    if (turn.into?.id === 'need') { const typed = need.value.trim(); need.value = ''; under(); return await understand(`${typed} ${text}`.trim(), true); } if (turn.into) { if (!turn.into.isConnected) return leave(); const i = turn.into, a = i.selectionStart ?? i.value.length, b = i.selectionEnd ?? a, gap = a && !/\s$/.test(i.value.slice(0, a)) ? ' ' : ''; if (i.selectionStart == null) i.value += gap + text; else i.setRangeText(gap + text, a, b, 'end'); i.dispatchEvent(new Event('input', { bubbles: true })); return leave(); }
    await understand(text, true);
  } catch (e) { trouble(e.message); }
}

/* From words to an action. Typed commands (>) take the same way, without the microphone. */
async function understand(text, voice) {
  // On the start, what was typed is answered there, and so is a question that is still open there.
  if (!hear.pending && !hear.before && document.body.classList.contains('bare') && (!voice || alone() || talk.pending || talk.options || talk.into)) { leave(); return tell(text, voice); }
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
  if (a.kind === 'open' && Object.hasOwn(APPS, a.app)) return go(() => launch(a.app, a.find ? { find: a.find, ...a.given } : undefined));
  if (a.kind === 'do') return propose(a, voice);
  if (a.kind === 'look') return go(() => setLook({ [a.key]: a.value }));
  if (a.kind === 'window') return go(() => a.what === 'close' && w ? shut(w.id) : walk(null));
  if (a.kind === 'ask') { return go(() => { launch('assistant', a.text || text); if (voice) aloud(); }); }
  if (a.kind === 'answer') {
    if (!voice) { launch('answer', a.text); return said(a.say, false, 9000); }
    const found = await api('/api/desk/answer', { text: a.text }); show('', replies(found, text), false, text); mood('rest'); more.onclick = e => { if (e.target.closest('button')) setTimeout(() => { more.onclick = null; leave(); }); };
    await speak(a.say); if (!goOn()) fade(30000); return;
  }
  // An agent works on the start, where every step of it can be seen.
  if (a.kind === 'agent') return go(async () => { await walk(office.room, office.drawer); tell(text, voice); });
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
  show(`${a.label}?`, [...asked(a.touched, a.details).filter(Boolean), h('div', { class: 'ends' }, button('No', () => no(), ''), button('Yes, do it', () => yes(), 'main'))]); hint.textContent = 'Nothing changes until you say yes. The ring shows the time that is left'; mood('wait', until);
  if (voice) { await speak(`${a.label}. ${a.details.map(([k, v]) => `${k}, ${v}`).join('. ')}. Yes or no?`); if (hear.pending === a && !stage.hidden) listen({ answer: true }); } else more.querySelector('.main').focus();
}
async function yes(voice) { const a = hear.pending; if (!a) return; hear.pending = null; drop(); speechSynthesis?.cancel(); try { const r = await api('/api/desk/confirm', { id: a.id, yes: true }); undoable = ways(r.all); done(); await refresh(); if (undoable.length) toast(r.done, false, undoable); await said(r.done, voice); } catch (e) { show(e.message); fade(8000); } }
async function no(quiet) { const a = hear.pending; hear.pending = null; drop(); speechSynthesis?.cancel(); if (a) await api('/api/desk/confirm', { id: a.id, yes: false }).catch(() => {}); if (!quiet) said('Nothing was changed.'); }
// Read the assistant's answer out while it is still being written, sentence by sentence. A new question ends it.
function aloud() {
  const count = S.assistant.chat.length, mine = hear.telling = {}; let at = 0, tries = 0, line = Promise.resolve();
  const look = () => {
    if (hear.telling !== mine) return; const c = S.assistant.chat, t = c[c.length - 1], busy = S.assistant.busy;
    if (c.length > count - 1 && t?.who === 'assistant' && t.text) {
      const rest = t.text.slice(at), end = busy ? sayable(rest) : rest.length, part = rest.slice(0, end), first = !at; at += end;
      if (part.trim()) line = line.then(() => hear.telling === mine && speak(part.trim(), !first)); if (!busy) return;
    }
    // Nobody in an office stands there in silence. If it takes a moment, it says so, and what it says next has been checked.
    else if (tries === 4 && busy) line = line.then(() => hear.telling === mine && speak(['Let me look.', 'One moment, I’m checking.', 'Let me see what the records say.'][count % 3], false));
    if (++tries < 3000) setTimeout(look, 140);
  }; setTimeout(look, 140);
}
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
