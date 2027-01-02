// While somebody is on a call: listens, and puts up the record of whoever is named. The sound goes only to Mello on this computer,
// and nothing of the call is kept. Nobody is listened to before the person at this screen says that the caller has been told.
'use strict';
const calls = (() => {
  const CSS = `#call{--title:26px;position:fixed;inset:0;z-index:50;background:#fff;color:#1d1a12;overflow:auto;padding:20px 20px 48px;text-align:center}
#call>*{max-width:640px;margin-left:auto;margin-right:auto}#call header{display:flex;justify-content:space-between;align-items:center}
#call button{border:0;background:none;color:#8a5a00;font:inherit;cursor:pointer;min-height:40px;padding:0 12px}#call button.go{background:#8a5a00;color:#fff;border-radius:24px;padding:10px 28px}
#call .heard{color:#5c574a;min-height:1.5em}#call section{border:1px solid #e6d7ab;border-radius:16px;padding:16px 20px;margin-top:16px;text-align:left}#call section.old{opacity:.5}
#call h2{margin:0 0 8px;font-size:var(--title)}#call td{padding:4px 16px 4px 0;vertical-align:top}`;
  let on = null, styled = false;
  const el = (tag, text, more) => { const e = document.createElement(tag); if (text) e.textContent = text; return Object.assign(e, more); };
  const button = (text, go, more) => el('button', text, { type: 'button', onclick: go, ...more });

  function open() {
    if (on) return;
    if (!styled) { const sheet = new CSSStyleSheet(); sheet.replaceSync(CSS); document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet]; styled = true; }
    const c = on = { before: [], floor: .01, turn: null };
    c.say = el('p', 'Tell the caller that an assistant is listening. Nothing of the call is recorded or kept.');
    c.go = button('I’ve told them', () => listen(c), { className: 'go' });
    c.more = button('Add the call’s tab', () => tab(c), { hidden: true });
    c.heard = el('p', '', { className: 'heard' }); c.cards = el('div', '', { ariaLive: 'polite' });
    const head = el('header'); head.append(el('b', 'On a call'), button('End', shut));
    c.box = el('div', '', { id: 'call', role: 'dialog', ariaLabel: 'On a call' }); c.box.append(head, c.say, c.go, c.more, c.heard, c.cards);
    document.body.append(c.box); c.go.focus();
  }

  async function listen(c) {
    c.go.hidden = true;
    try {  // Echo cancellation would take out a caller who is on the speaker, so it is off.
      c.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: true } });
      c.audio = new AudioContext({ latencyHint: 'interactive' }); await c.audio.audioWorklet.addModule('/ears.js');
      if (on !== c) return close(c);
      c.node = new AudioWorkletNode(c.audio, 'ears', { numberOfOutputs: 0 }); c.node.port.onmessage = e => piece(c, e.data);
      c.audio.createMediaStreamSource(c.stream).connect(c.node);
      c.more.hidden = !navigator.mediaDevices.getDisplayMedia;
      c.say.textContent = 'Listening. With headphones on, I hear only you. If the call runs in a browser tab, add it so that I hear the caller.';
    } catch (e) { c.go.hidden = false; c.say.textContent = e.name === 'NotAllowedError' ? 'The microphone is blocked. Allow it for this page.' : e.message; }
  }

  async function tab(c) {
    let shared;
    try { shared = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: true }); } catch { return; }
    if (on !== c || !shared.getAudioTracks().length) { shared.getTracks().forEach(t => t.stop()); c.say.textContent = 'No sound came with it. Pick the tab of the call, and share its sound too.'; return; }
    c.tab = shared; c.audio.createMediaStreamSource(new MediaStream(shared.getAudioTracks())).connect(c.node);
    c.more.hidden = true; c.say.textContent = 'Listening to you and to the call’s tab.';
  }

  // A turn begins when somebody speaks, with the half second before it, and ends at a pause or after 15 seconds.
  function piece(c, { sound, level }) {
    if (on !== c) return;
    c.floor = Math.min(level, c.floor * 1.02 + .00005);
    const loud = level > Math.max(.012, c.floor * 3), bytes = new Uint8Array(sound), t = c.turn;
    if (!t) { c.before.push(bytes); if (c.before.length > 5) c.before.shift(); if (loud) c.turn = begin(c.before.splice(0)); return; }
    t.sent.push(bytes); t.pieces++; t.quiet = loud ? 0 : t.quiet + 100;
    if (t.quiet >= 700 || t.pieces >= 150) { c.turn = null; end(c, t); }
    else if (t.pieces % 5 === 0) send(t);
  }
  function begin(sent) {
    const t = { sent, pieces: 0, quiet: 0 };
    t.chain = post('/voice', { start: true, locale: navigator.language }).then(r => { t.id = r.id; }); t.chain.catch(() => {}); return t;
  }
  function packed(t) {
    let raw = ''; for (const a of t.sent.splice(0)) for (let i = 0; i < a.length; i += 8192) raw += String.fromCharCode(...a.subarray(i, i + 8192));
    return raw ? btoa(raw) : undefined;
  }
  function send(t) { t.chain = t.chain.then(() => t.sent.length && post('/voice', { id: t.id, sound: packed(t) })); t.chain.catch(() => {}); }
  async function end(c, t) {
    try {
      await t.chain;
      const { text } = await post('/voice', { id: t.id, sound: packed(t), end: true });
      if (!text || on !== c) return;
      c.heard.textContent = text;
      const { card } = await post('/call', { text });
      if (card && on === c) put(c, card);
    } catch (e) { if (on === c) c.heard.textContent = e.message; }
  }
  function put(c, card) {
    const s = [...c.cards.children].find(x => x.dataset.who === card.who) || el('section'); s.dataset.who = card.who;
    const table = el('table'); for (const row of card.rows) { const tr = table.insertRow(); for (const cell of row) tr.insertCell().textContent = cell; }
    s.replaceChildren(el('h2', card.who), table); c.cards.prepend(s);
    while (c.cards.children.length > 4) c.cards.lastChild.remove();
    [...c.cards.children].forEach((x, i) => { x.className = i ? 'old' : ''; });
  }

  function close(c) {
    c.node?.port.close(); for (const s of [c.stream, c.tab]) s?.getTracks().forEach(t => t.stop()); c.audio?.close().catch(() => {});
  }
  function shut() {
    const c = on; if (!c) return; on = null; close(c); c.box.remove();
    c.turn?.chain.then(() => post('/voice', { id: c.turn.id, cancel: true })).catch(() => {});
  }
  addEventListener('keydown', e => { if (e.key === 'Escape') shut(); });
  return { open };
})();
