'use strict';
/* The company on a stick: the screen that waits for it, and the window where a person makes one.
   Two sheets of dots, each as random as the other. Laid on each other, a dot is lit where they differ, and a name appears. That is the
   arithmetic that the records are split with. The first sheet is this computer's own part, byte for byte, once there is one. */
const dots = async () => { const { noise } = await api('/api/desk/stick/noise').catch(() => ({})); return noise ? Uint8Array.from(atob(noise), c => c.charCodeAt(0)) : crypto.getRandomValues(new Uint8Array(32768)); };

function sheets(noise) {
  const canvas = h('canvas', { 'aria-hidden': 'true' }), pen = canvas.getContext('2d'), CELL = 3; let cols = 0, rows = 0, one, two, name, apart = 1, moving, ink = [242, 240, 231];
  const root = h('div', { class: 'sheets' }, canvas), bit = i => noise[(i >> 3) % noise.length] >> (i & 7) & 1;
  function paint() {
    if (!cols) return; const out = pen.createImageData(cols, rows), shift = Math.round(apart * cols), met = 1 - Math.min(1, Math.abs(shift) / 60);
    for (let y = 0, i = 0; y < rows; y++) for (let x = 0; x < cols; x++, i++) { const there = x - shift, both = there >= 0 && there < cols, lit = both ? one[i] ^ two[i - shift] : one[i], o = i * 4; out.data[o] = ink[0]; out.data[o + 1] = ink[1]; out.data[o + 2] = ink[2]; out.data[o + 3] = lit ? shift ? 88 + 90 * met * met : 255 : 0; }
    pen.putImageData(out, 0, 0); root.classList.toggle('met', shift === 0 && !!name);
  }
  // `word` is the element that has the name, so that the dots stand where its letters are.
  function fit(word) {
    const w = root.clientWidth, t = root.clientHeight; if (!w || !t) return; cols = Math.ceil(w / CELL); rows = Math.ceil(t / CELL); canvas.width = cols; canvas.height = rows; ink = (getComputedStyle(root).color.match(/[\d.]+/g) || ink).slice(0, 3).map(Number);
    one = new Uint8Array(cols * rows); for (let i = 0; i < one.length; i++) one[i] = bit(i); two = one.slice(); name = word?.textContent;
    if (name) { const s = getComputedStyle(word), box = word.getBoundingClientRect(), own = root.getBoundingClientRect(), k = box.width / (word.offsetWidth || 1), c = document.createElement('canvas'), p = c.getContext('2d', { willReadFrequently: true }); c.width = cols; c.height = rows; const size = parseFloat(s.fontSize) / CELL; p.font = `${s.fontWeight} ${size}px ${s.fontFamily}`; if ('letterSpacing' in p) p.letterSpacing = `${parseFloat(s.letterSpacing) / CELL || 0}px`; p.textBaseline = 'middle'; const line = parseFloat(s.lineHeight) / CELL;
      name.split('\n').forEach((text, i) => p.fillText(text, (box.left - own.left) / k / CELL, (box.top - own.top) / k / CELL + line * (i + .5))); const seen = p.getImageData(0, 0, cols, rows).data; for (let i = 0; i < two.length; i++) two[i] ^= seen[i * 4 + 3] > 127 ? 1 : 0; }
    paint();
  }
  function go(to, ms = 1500) { cancelAnimationFrame(moving); if (matchMedia('(prefers-reduced-motion:reduce)').matches) ms = 1; const from = apart; let began; return new Promise(done => { const step = t => { began ??= t; const k = Math.min(1, (t - began) / ms); apart = from + (to - from) * (1 - (1 - k) ** 4); if (k === 1) apart = to; paint(); if (k < 1) moving = requestAnimationFrame(step); else done(); }; moving = requestAnimationFrame(step); }); }
  // Pull the second sheet aside, and the name is gone. Let go, and it comes back.
  canvas.onpointerdown = e => { if (!name) return; canvas.setPointerCapture(e.pointerId); cancelAnimationFrame(moving); const from = apart, x = e.clientX; root.classList.add('held'); canvas.onpointermove = m => { apart = Math.max(-1, Math.min(1, from + (m.clientX - x) / root.clientWidth)); paint(); }; canvas.onpointerup = canvas.onpointercancel = () => { canvas.onpointermove = null; root.classList.remove('held'); go(0, 700); }; };
  return { root, fit, go, get apart() { return apart; }, set apart(v) { apart = v; paint(); } };
}

// The name as large as fits, on two lines if it has several words.
function lettered(el, root, text) {
  const cut = text.length > 9 ? text.lastIndexOf(' ', Math.ceil(text.length * .7)) : -1, lines = cut > 0 ? [text.slice(0, cut), text.slice(cut + 1)] : [text], pen = document.createElement('canvas').getContext('2d'); if (el.textContent === lines.join('\n')) return false;
  el.textContent = lines.join('\n'); pen.font = `600 100px ${getComputedStyle(el).fontFamily}`; root.style.setProperty('--em', Math.max(1, ...lines.map(l => pen.measureText(l).width / 100 - .05 * l.length)).toFixed(3)); root.style.setProperty('--lines', lines.length); return true;
}

/* Before anything can be opened. Nothing of the company is on this page, since nothing of it is in this computer. */
const THIRDS = { ab: 'This computer’s half', bc: 'The stick', ca: 'The spare' }, past = t => { const m = ago(t * 1000); return m < 1 ? 'just now' : `${span(m)} ago`; }, saidAt = t => `${clock(t * 1000)}, ${past(t)}`, weighs = n => n < 1e6 ? `${Math.max(1, Math.round(n / 1e3))} KB` : n < 1e9 ? `${(n / 1e6).toFixed(1)} MB` : `${(n / 1e9).toFixed(1)} GB`;
async function door(first, stale) {
  const box = $('hello'), noise = await dots(), pair = sheets(noise), line = h('p', {}), acts = h('div', { class: 'acts' }), list = h('nav', { 'aria-label': 'What is here' }), word = h('div', { class: 'giant', 'aria-hidden': 'true' }), root = h('div', { class: 'standing photo staged halved gate' }, h('div', { class: 'stage3' }, word, pair.root), h('header', { 'aria-live': 'polite' }, h('h1', { class: 'unseen' }, 'Your records are closed'), line, acts), list);
  document.body.classList.add('shut'); box.classList.add('whole'); box.replaceChildren(root); box.hidden = false; const see = new ResizeObserver(() => pair.fit(word)); see.observe(pair.root); let told, d = first;
  const ask = body => oops(async () => { await api('/api/desk/stick', body); told = ''; })();
  function draw() {
    const l = d?.locked, old = d?.old, now = JSON.stringify([l?.state, l?.said, l?.trouble, l?.sticks, old]); if (now === told) return; told = now; const ours = l?.sticks.filter(s => s.ours) || [], others = l?.sticks.filter(s => s.holds && !s.ours) || [], here = ours.find(s => s.holds === 'bc'), spare = ours.find(s => s.holds === 'ca');
    line.textContent = !l || l.state === 'closing' || l.state === 'moving' ? `${l?.said || 'Closing everything'}.`.replace('..', '.') : l.trouble ? l.trouble : old ? `${THIRDS[old.behind ? old.with : old.here]} is from ${saidAt(old.at)}. ${many(old.missed, 'later save')} ${old.missed === 1 ? 'isn’t' : 'aren’t'} on it.` : others.length && !ours.length ? 'This stick belongs to other records.' : ours.length ? l.said || 'Opening your records.' : l.said?.startsWith('Everything is closed') ? l.said : 'Plug your stick in.';
    acts.replaceChildren(old ? button('Open it as it was then', () => ask({ do: 'open', older: old.save }), 'main') : l?.trouble && ours.length ? button('Try again', () => ask({ do: 'open' }), 'main') : l?.state === 'closed' && ours.length && l.said ? button('Open', () => ask({ do: 'open' }), 'main') : '');
    list.replaceChildren(...[['This computer', l ? 'Its half. It says nothing by itself' : ''], ['The stick', here ? `${here.name}, here` : 'Not here'], ['The spare', spare ? `${spare.name}, here` : l?.spare ? `Last brought up to date ${past(l.spare.at)}` : 'None was made', !l?.spare && l]].map(([a, b, bad]) => h('button', { type: 'button', disabled: true }, h('b', {}, a), h('span', { class: bad ? 'bad' : '' }, b))));
  }
  draw();
  while (box.classList.contains('whole')) {
    await new Promise(r => setTimeout(r, 700)); let now; try { now = await api('/api/desk'); } catch { d = null; stale = true; draw(); continue; }
    if (stale && now.locked && now.locked.state !== 'closing') return location.reload(); // What this page still remembered goes with it.
    if (now.locked) { d = now; draw(); continue; } if (stale) return location.reload();
    S = now; lettered(word, root, S.company?.name || 'Mellobell'); pair.fit(word); line.textContent = ''; acts.replaceChildren(); list.replaceChildren(); await pair.go(0, 1700); await new Promise(r => setTimeout(r, 900));
    see.disconnect(); look = await api('/api/desk/look').catch(() => look); wear(); box.classList.remove('whole'); box.replaceChildren(); box.hidden = true; document.body.classList.remove('shut'); if (!S.company) return hello(); known(); begin(); return tellOnce();
  }
}
// What RattleOS has to say about how it opened, once.
function tellOnce() { const said = S.carried?.said; if (said && sessionStorage.getItem('stick') !== said) toast(said); sessionStorage.setItem('stick', said || ''); }
// On a computer that has no company yet. Two of a company's three places open it there, and this computer gets a part of its own.
async function onSticks(box) {
  const at = h('div', { class: 'onsticks', hidden: true }); box.querySelector('form').prepend(at); let told;
  while (at.isConnected && !box.hidden) {
    const d = await api('/api/desk/stick').catch(() => null), held = d?.sticks?.filter(s => s.holds) || [], now = `${d?.two} ${held.length}`;
    if (now !== told) { told = now; at.hidden = !held.length; at.replaceChildren(h('h1', {}, d?.two ? held.length > 2 ? 'There are companies on these sticks.' : 'Your company is on these two sticks.' : 'This stick has one half of a company.'), h('p', { class: 'dim' }, d?.two ? `${list3(held.map(s => s.name))}. This computer gets a half of its own, so either of them opens it here from then on.` : 'Plug the spare in too, and it opens here.'), d?.two ? button('Open it here', async () => { await api('/api/desk/stick', { do: 'adopt' }).catch(e => toast(e.message, true)); const then = await api('/api/desk'); then.locked ? door(then) : location.reload(); }, 'main') : ''); }
    await new Promise(r => setTimeout(r, 1500));
  }
}
// While the company is on a stick, the page looks often whether it is still there. Once it isn't, nothing stays on the screen.
async function guardPage() {
  if (S.carried || S.locked) { let there; try { there = (await api('/api/desk/stick/there')).state === 'open'; } catch { there = false; } if (!there && !document.body.classList.contains('shut')) { for (const id of [...open.keys()]) open.get(id).el.remove(); open.clear(); S = {}; $('toast').hidden = true; document.title = 'Mellobell'; $('dock').replaceChildren(); $('icons').replaceChildren(); $('jobs').replaceChildren(); return door(null, true); } }
  setTimeout(guardPage, 700);
}

/* The window */
function stick(w) {
  const at = standing(w, { label: 'The stick' }), place = at.root.querySelector('.stage3'), word = h('div', { class: 'giant', 'aria-hidden': 'true' }); let d, pair, shown, timer, halvesNow;
  at.root.classList.remove('photo'); at.root.classList.add('staged', 'halved'); place.replaceChildren(word); const name = () => S.company?.name || 'Mellobell';
  const see = new ResizeObserver(() => { pair?.fit(word); }); w.closed = () => { see.disconnect(); clearTimeout(timer); };
  const send = body => oops(async () => { d = await api('/api/desk/stick', body); draw(); if (d.state !== 'open' && d.state !== 'whole') S = { locked: d }; })();
  const pick = (title, does, text, go, fits = () => true) => { const all = d.sticks.filter(fits); const named = Object.fromEntries(all.map(s => [`${s.name}, ${weighs(s.free)} free${s.holds ? ', has a part of these records' : ''}`, s.path])); sheet(w, title, all.length ? [['stick', 'Stick', { choices: Object.keys(named) }]] : [], async v => { if (all.length) await go(named[v.stick]); else { d = await api('/api/desk/stick'); draw(); } }, all.length ? does : 'Look again', { show: h('p', { class: 'dim' }, all.length ? text : 'No USB stick is plugged in. Plug one in, and look again.') }); };
  const make = () => pick('Which stick gets the other half?', 'Split the records', 'Mellobell closes for a moment, splits the records and compares every byte. Your present folder stays until you remove it. What else is on the stick isn’t touched.', p => send({ do: 'make', stick: p }), s => !s.holds);
  const spare = () => pick('Which stick becomes the spare?', 'Bring it up to date', 'Keep it somewhere else. It opens your records together with this computer or with the first stick.', p => send({ do: 'spare', stick: p }), s => s.holds !== d.with && (!s.holds || s.ours));
  const renew = () => pick('Which stick replaces the lost one?', 'Make new halves', 'Every place gets new random halves. The lost stick opens nothing after that, not even with this computer.', p => send({ do: 'renew', stick: p }), s => s.holds !== 'ca' && (!s.holds || s.ours));
  const sure = (title, text, does, body) => sheet(w, title, [], async () => send(body), does, { show: h('p', { class: 'dim' }, text) });
  const rows = list => h('dl', { class: 'facts' }, list.filter(Boolean).map(([a, b, bad]) => [h('dt', {}, a), h('dd', { class: bad ? 'bad' : '' }, b)]).flat());
  function onStick() {
    return [h('p', { class: 'word' }, d.with === 'ca' ? 'You opened your records with the spare. If the stick is lost, make a new one.' : `Pull ${d.stick} out, and everything closes. Plug it in, and everything opens where you left it.`),
      rows([['Last save on both', saidAt(d.last)], ['Saves so far', d.saves.toLocaleString()], ['The open files', 'Only in this computer’s memory'], d.swap && ['This computer’s swap space', 'Isn’t encrypted. Open files could reach the disk through it', true], d.trouble && ['Trouble', d.trouble, true]]),
      h('div', { class: 'acts' }, button('Close everything, so I can take the stick', () => send({ do: 'lock' }), 'main'), button('Replace a lost stick', renew, ''), button('Go back to whole files', () => sure('Put whole files back on this computer?', 'Your records become plain files on this disk again, readable by anyone who can open it. The stick opens nothing after that.', 'Put them back', { do: 'back', yes: true }), ''))];
  }
  const onSpare = () => [h('p', { class: 'word' }, d.spare ? d.spare.same ? 'If the stick breaks or gets lost, the spare opens everything as it is now.' : `If the stick breaks today, you get back what was saved by ${saidAt(d.spare.at)}.` : 'A stick can break. Without a spare, your records would go with it.'), h('p', { class: 'dim' }, 'A spare that is plugged in is brought up to date by itself. Keep it in another place than the stick.'), h('div', { class: 'acts' }, button(d.spare ? 'Bring the spare up to date' : 'Make a spare', spare, 'main'))];
  const onHalves = () => { const out = h('div', {}, h('p', { class: 'dim' }, 'Reading them')); api('/api/desk/stick/peek').then(p => out.replaceChildren(...p.places.map((two, i) => [part(i ? d.with === 'ca' ? 'On the spare' : 'On the stick' : 'On this computer'), h('pre', { class: 'raw' }, two.join('\n'))]).flat(), part('Both together'), h('pre', { class: 'raw' }, p.together))).catch(e => out.replaceChildren(h('p', { class: 'bad' }, e.message))); return [h('p', { class: 'word' }, 'Each place has two of three parts. Here are the same 96 bytes of your last save in each.'), out]; };
  const onLoss = () => [h('p', { class: 'word' }, 'Any two of the three open your records. One alone opens nothing.'), grid([['What happens', r => r[0]], ['What you do', r => r[1]], ['What you have', r => r[2]]], [['The stick is lost or breaks', 'Plug the spare in, and make a new stick', 'Everything up to the spare’s last update'], ['This computer is lost or breaks', 'Plug the stick and the spare into another one', 'Everything up to the spare’s last update'], ['Someone takes the stick', 'The same. Then the old one opens nothing', 'They have noise'], ['Someone takes this computer, without the stick', 'The same as when it breaks', 'They have noise'], ['Someone takes both', 'Change what was in the records: keys, prices, passwords', 'They can open them'], ['Someone is in this computer while it is open', 'Pull the stick out', 'They could read what was open']])];
  const onProof = () => [h('p', { class: 'word' }, 'For whatever is on the stick, any company’s records fit it equally well. So it can’t say which ones are yours.'), h('p', {}, 'The checker went through this for every file of every length. A faster computer or a better model doesn’t change it, because there is nothing to work out.'), h('p', { class: 'dim' }, 'The proof takes the random numbers as truly random. Here they come from this computer’s operating system. A stick also shows how much was saved and when.'), h('div', { class: 'acts' }, button('Run the proof checker', () => launch('proof', { at: 'proofs' }), ''))];
  const onBefore = () => [h('p', { class: 'word' }, 'The folder from before is still on this computer, and anyone who opens it can read it.'), h('p', { class: 'dim' }, `${d.before.folder}, ${weighs(d.before.size)}. Look at your records first, and make sure that everything is there. A disk may keep traces of a deleted file until it is written over, so a computer that already held secrets should also have its disk encrypted.`), h('div', { class: 'acts' }, button('Remove the old folder', () => sure('Remove the old folder for good?', d.spare ? 'It can’t be brought back. Your records stay on this computer, the stick and the spare.' : 'Make a spare first. Without it, a stick that breaks takes the records with it.', d.spare ? 'Remove it' : 'Make a spare', d.spare ? { do: 'clean', yes: true } : { do: 'view' }), d.spare ? 'main' : ''))];
  const kitted = () => d.sticks.some(s => s.name === d.stick && s.kit);
  const onAlong = () => [h('p', { class: 'word' }, kitted() ? 'Mellobell is on this stick too. A new computer needs the stick, the spare and nothing else.' : 'Put Mellobell and a model on the stick too, and a new computer needs nothing else, not even the internet.'), h('p', { class: 'dim' }, 'Those parts aren’t secret, so they lie on the stick as they are. Mellobell checks each file before it takes one.'), h('div', { class: 'acts' }, button(kitted() ? 'Bring them up to date' : 'Pick what comes along', () => launch('connections', { at: 'kit' }), 'main'))];
  function draw() {
    const words = at.root.querySelector(':scope>header'), split = d.state === 'open', late = d.spare && !d.spare.same;
    if (lettered(word, at.root, name())) pair?.fit(word);
    words.replaceChildren(h('h1', { class: 'unseen' }, split ? 'Your records are on two places' : 'Split your records'), h('p', {}, split ? d.trouble || `Half of it is noise in this computer, half is noise on ${d.stick}.` : 'Split your records between this computer and a USB stick. Whoever has only one of them has noise.'),
      h('div', { class: 'acts' }, split ? [d.spare ? button('Close everything', () => send({ do: 'lock' }), 'main') : button('Make a spare', spare, 'main')] : button('Pick a stick', make, 'main'), button(halvesNow ? 'Put them together' : 'Pull them apart', () => { halvesNow = !halvesNow; pair.go(halvesNow ? .62 : 0, 1100); draw(); }, '')));
    at.chapters([split && ['stick', 'The stick', `${d.stick}, saved ${past(d.last)}`, d.trouble ? 'bad' : '', onStick], split && ['spare', 'The spare', d.spare ? d.spare.same ? 'Up to date' : `Behind since ${clock(d.spare.at * 1000)}` : 'None yet', !d.spare || late && Date.now() / 1000 - d.spare.at > 604800 ? 'bad' : '', onSpare], split && d.before && ['before', 'The old folder', 'Still readable', 'bad', onBefore],
      split && ['along', 'Mellobell itself', kitted() ? 'On the stick too' : 'Not on the stick', '', onAlong], split && ['halves', 'What each one holds', 'The same bytes in both', '', onHalves, true], ['loss', 'If something is lost', 'Any two of three open it', '', onLoss, true, true], ['proof', 'Why one says nothing', 'Proven, with its limits', '', onProof, true]]);
  }
  async function load() { clearTimeout(timer); try { d = await api('/api/desk/stick'); } catch (e) { return d || at.root.querySelector(':scope>header').replaceChildren(h('p', {}, 'Open Mellobell itself to split your records. This is its small company desktop.')); } if (open.get('stick') !== w) return; const now = JSON.stringify({ ...d, last: 0 }); if (now !== shown) { shown = now; if (!document.querySelector('.sheet')) draw(); } timer = setTimeout(load, 3000); }
  dots().then(n => { pair = sheets(n); place.append(pair.root); see.observe(pair.root); return load(); }).then(() => { pair.fit(word); pair.go(0, 1700); });
  return { show: at.root, update: () => pair && load(), go: k => at.open(k.at) };
}
