'use strict';
/* The way into RattleOS from any page. It asks the RattleOS on this computer and no other address, looks things up and changes nothing.
   Before each talk both sides show that they have the key, and the key itself is never sent again. */
const $ = id => document.getElementById(id), out = $('out'), HOME = 4180;
const h = (tag, props = {}, ...inside) => { const e = Object.assign(document.createElement(tag), props); e.append(...inside.flat(3).filter(x => x != null && x !== false && x !== '')); return e; };
const unhex = s => Uint8Array.from(String(s).match(/../g) || [], b => parseInt(b, 16)), hex = b => [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, '0')).join('');
let own = null, pass = '';

async function send(body, port = own?.port || HOME) {
  let r; try { r = await fetch(`http://127.0.0.1:${port}/api/panel`, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Token': pass }, body: JSON.stringify(body), credentials: 'omit', redirect: 'error', cache: 'no-store' }); }
  catch { throw Object.assign(Error('Mellobell isn’t running on this computer. Start it, and ask again.'), { away: true }); }
  const said = await r.json().catch(() => ({})); if (!r.ok) throw Object.assign(Error(said.error || 'Mellobell didn’t answer.'), { status: r.status }); return said;
}
// RattleOS shows first that it has the key, so another program at its address gets no question to read.
async function enter() {
  const key = await crypto.subtle.importKey('raw', unhex(own.secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign', 'verify']), mine = hex(crypto.getRandomValues(new Uint8Array(16)));
  const first = await send({ do: 'hello', id: own.id, mine }), words = side => new TextEncoder().encode(`${side} ${own.port} ${mine} ${first.nonce}`);
  if (!await crypto.subtle.verify('HMAC', key, unhex(first.proof), words('rattleos'))) throw Error('Another program answers at Mellobell’s address, so nothing was sent.');
  pass = (await send({ do: 'enter', id: own.id, nonce: first.nonce, proof: hex(await crypto.subtle.sign('HMAC', key, words('browser'))) })).key;
}
async function ask(body) {
  if (!pass) await enter();
  try { return await send(body); } catch (e) { if (e.status !== 401) throw e; pass = ''; await enter(); return send(body); }
}

const open_ = () => h('button', { className: 'plain', type: 'button', onclick: () => window.open(`http://127.0.0.1:${own.port}/`) }, 'Open Mellobell');
const file = t => h('article', {}, h('b', {}, t.name), h('p', {}, t.line), t.links.length > 0 && h('dl', {}, t.links.map(l => [h('dt', {}, l.how), h('dd', {}, l.to.map((x, i) => [i ? ', ' : '', h('button', { className: 'plain', type: 'button', onclick: () => show(x.name, { do: 'around', kind: x.kind, id: x.id }) }, x.name)]))])));
const answer = a => [a.who && h('p', { className: 'dim' }, `${a.who}, ${a.room}`), h('h1', {}, a.say), a.rows?.length > 0 && h('table', {}, a.rows.map(r => h('tr', {}, r.map(c => h('td', {}, c))))), a.how && h('p', { className: 'dim' }, a.how), a.things?.map(file), a.open && h('p', {}, open_())];
async function show(title, body) {
  const box = h('section', {}, h('h2', {}, title), h('p', { className: 'dim' }, 'Looking…')); out.append(box); box.scrollIntoView();
  try { const a = await ask(body); box.replaceChildren(h('h2', {}, title), ...answer(a).flat(3).filter(Boolean)); }
  catch (e) { if (e.status === 401) { await forget(); return; } box.replaceChildren(h('h2', {}, title), h('p', { className: 'bad' }, e.message)); }
  box.scrollIntoView();
}
async function forget() { own = null; pass = ''; await chrome.storage.local.remove('own'); start('Mellobell doesn’t know this panel any more. Pair it again.'); }

function start(note) {
  $('ask').hidden = !own; if (own) { out.replaceChildren(h('section', {}, h('h1', {}, 'What do you want to know?'), h('p', { className: 'dim' }, 'Or select a name or a number on any page, right-click it, and see what your records say.'))); return $('text').focus(); }
  const code = h('input', { placeholder: 'Code', ariaLabel: 'Code from Mellobell', maxLength: 20, autocomplete: 'off', spellcheck: false, required: true }), bad = h('p', { className: 'bad', hidden: true });
  out.replaceChildren(h('section', {}, h('h1', {}, 'Connect to your company'), h('p', {}, note || 'In Mellobell, go to Security, open Rules for AI and then Security. Choose “Connect a browser panel”, and type the code here.'),
    h('form', { onsubmit: async e => {
      e.preventDefault(); bad.hidden = true; const [word, port] = code.value.trim().toUpperCase().split(':');
      try { const at = Number(port) || HOME, made = await send({ do: 'pair', code: word.replace(/[^A-Z0-9]/g, '') }, at); own = { id: made.id, secret: made.secret, port: at }; pass = made.key; await chrome.storage.local.set({ own }); start(); picked(); }
      catch (x) { bad.textContent = x.message; bad.hidden = false; }
    } }, code, h('button', {}, 'Connect')), bad, h('p', { className: 'dim' }, 'The panel only looks things up. It sees no page, only what you select and send to it, and it never gets to see pay or leave.')));
  code.focus();
}
let last = 0;
async function picked() { const { picked: p } = await chrome.storage.session.get('picked'); if (!own || !p?.text || p.at === last) return; last = p.at; chrome.storage.session.remove('picked'); show(p.text.length > 80 ? `${p.text.slice(0, 80)}…` : p.text, { do: 'look', text: p.text }); }
$('ask').addEventListener('submit', e => { e.preventDefault(); const text = $('text').value.trim(); if (!text) return; $('text').value = ''; show(text, { do: 'ask', text }); });
chrome.storage.onChanged.addListener((changes, area) => { if (area === 'session' && changes.picked?.newValue) picked(); });
chrome.storage.local.get('own').then(held => { own = held.own || null; start(); picked(); });
