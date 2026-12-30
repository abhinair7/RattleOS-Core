'use strict';
/* The way into Mellobell from any page. It asks the Mellobell on this computer and no other address, looks things up and changes nothing. */
const $ = id => document.getElementById(id), out = $('out');
const h = (tag, props = {}, ...inside) => { const e = Object.assign(document.createElement(tag), props); e.append(...inside.flat(3).filter(x => x != null && x !== false && x !== '')); return e; };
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
  $('ask').hidden = !own; if (own) { out.replaceChildren(h('section', {}, h('h1', {}, 'What do you want to know?'), h('p', { className: 'dim' }, 'Or select a name or a number on any page, right-click it, and see what your records say. To get help while you write, right-click in the field where you type.'), h('p', { id: 'sites', className: 'dim' }))); allowed(); return $('text').focus(); }
  const code = h('input', { placeholder: 'Code', ariaLabel: 'Code from Mellobell', maxLength: 20, autocomplete: 'off', spellcheck: false, required: true }), bad = h('p', { className: 'bad', hidden: true });
  out.replaceChildren(h('section', {}, h('h1', {}, 'Connect to your company'), h('p', {}, note || 'In Mellobell, go to Security, open Rules for AI and then Security. Choose “Connect a browser panel”, and type the code here.'),
    h('form', { onsubmit: async e => {
      e.preventDefault(); bad.hidden = true; const [word, port] = code.value.trim().toUpperCase().split(':');
      try { const at = Number(port) || HOME, made = await send({ do: 'pair', code: word.replace(/[^A-Z0-9]/g, '') }, at); own = { id: made.id, secret: made.secret, port: at }; pass = made.key; await chrome.storage.local.set({ own }); start(); picked(); placed(); }
      catch (x) { bad.textContent = x.message; bad.hidden = false; }
    } }, code, h('button', {}, 'Connect')), bad, h('p', { className: 'dim' }, 'It only looks things up. It sees what you select and send to it, and what you type on sites that you allow for that. It never gets to see pay or leave.')));
  code.focus();
}
let last = 0;
async function picked() { const { picked: p } = await chrome.storage.session.get('picked'); if (!own || !p?.text || p.at === last) return; last = p.at; chrome.storage.session.remove('picked'); show(p.text.length > 80 ? `${p.text.slice(0, 80)}…` : p.text, { do: 'look', text: p.text }); }
$('ask').addEventListener('submit', e => { e.preventDefault(); const text = $('text').value.trim(); if (!text) return; $('text').value = ''; show(text, { do: 'ask', text }); });
// Help while somebody writes is allowed for one site at a time, by the browser's own question, and taken back here.
async function allowed() {
  const at = $('sites'), all = await sites(); if (!at) return;
  at.replaceChildren(...all.length ? ['I help while you write on ', ...all.flatMap((o, i) => [i ? ', ' : '', new URL(o.replace('/*', '')).host, ' ', h('button', { className: 'plain', type: 'button', onclick: async () => { await chrome.permissions.remove({ origins: [o] }); await settle(); allowed(); } }, 'Stop')]), '.'] : []);
}
async function placed() {
  const { place } = await chrome.storage.session.get('place'); if (!own || !place) return; chrome.storage.session.remove('place');
  const origins = [`${place.origin}/*`], name = new URL(place.origin).host, box = h('section'), on = async () => { await settle(); await chrome.scripting.executeScript({ target: { tabId: place.tab }, files: ['beside.js'] }).catch(() => {}); box.replaceChildren(h('h1', {}, `I’m with you on ${name}.`), h('p', {}, 'Write as always. If a date or an amount of an order or invoice differs from your records, a thin line stands under it. Type ?? where you don’t know one, and I fill it in.')); allowed(); };
  if (await chrome.permissions.contains({ origins })) await on();
  else box.replaceChildren(h('h1', {}, `Shall I help while you write on ${name}?`), h('p', {}, 'Then I read the field in which you type there, and compare it with your records on this computer. Nothing goes anywhere else, nothing is kept, and nothing changes without your click.'), h('p', {}, h('button', { type: 'button', onclick: async () => { if (await chrome.permissions.request({ origins })) await on(); } }, 'Allow it there'), ' ', h('button', { type: 'button', className: 'plain', onclick: () => box.remove() }, 'Not now')));
  out.append(box); box.scrollIntoView();
}
chrome.storage.onChanged.addListener((changes, area) => { if (area !== 'session') return; if (changes.picked?.newValue) picked(); if (changes.place?.newValue) placed(); });
chrome.storage.local.get('own').then(held => { own = held.own || null; start(); picked(); placed(); });
