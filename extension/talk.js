'use strict';
/* How the extension talks to Mellobell on this computer, and to no other address. Before each talk both sides show that they have the key, and the key
   itself is never sent again. */
const HOME = 4180, unhex = s => Uint8Array.from(String(s).match(/../g) || [], b => parseInt(b, 16)), hex = b => [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, '0')).join('');
let own = null, pass = '';

async function send(body, port = own?.port || HOME) {
  let r; try { r = await fetch(`http://127.0.0.1:${port}/api/panel`, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Token': pass }, body: JSON.stringify(body), credentials: 'omit', redirect: 'error', cache: 'no-store' }); }
  catch { throw Object.assign(Error('Mellobell isn’t running on this computer. Start it, and ask again.'), { away: true }); }
  const said = await r.json().catch(() => ({})); if (!r.ok) throw Object.assign(Error(said.error || 'Mellobell didn’t answer.'), { status: r.status }); return said;
}
// Mellobell shows first that it has the key, so another program at its address gets no question to read.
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
// The sites on which somebody allowed help while they write.
const sites = async () => ((await chrome.permissions.getAll()).origins || []).filter(o => !o.startsWith('http://127.0.0.1'));
async function settle() {
  const matches = await sites(), held = await chrome.scripting.getRegisteredContentScripts({ ids: ['beside'] });
  if (held.length) await chrome.scripting.unregisterContentScripts({ ids: ['beside'] });
  if (matches.length) await chrome.scripting.registerContentScripts([{ id: 'beside', matches, js: ['beside.js'], runAt: 'document_idle' }]);
}
