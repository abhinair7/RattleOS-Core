'use strict';
/* What people told RattleOS to remember. Each fact is a line in time: it begins on the day it was said, and ends where a newer one took
   its place or its time ran out. Which older fact a new sentence replaces is suggested by engine/src/facts.rs, and a person says yes. */
const DAY = 864e5, rest = ms => new Promise(r => setTimeout(r, ms)), dated = iso => new Date(`${iso}T12:00`), later = (iso, n) => new Date(+dated(iso) + n * DAY).toISOString().slice(0, 10);

// One sentence, as it is written. What it would take the place of and until when it holds stands beneath, before it is kept.
function rememberForm(w, given = {}) {
  let old = null, turn = 0, typed = !!given.until; const box = h('textarea', { rows: 3, required: true, maxLength: 500, placeholder: 'Hartwell wants paper invoices in the box now' }), until = h('input', { type: 'date', min: nowDay() }), swap = h('input', { type: 'checkbox', class: 'switch', checked: true }), beside = h('div', { 'aria-live': 'polite' });
  box.value = given.text || ''; until.value = given.until || ''; until.oninput = () => { typed = true; };
  const look = async () => { const mine = ++turn, said = box.value.trim(); if (given.id || said.split(/\s+/).length < 3) { old = null; return beside.replaceChildren(); } await rest(350); if (mine !== turn) return; try { const r = await api('/api/desk/memory', { text: said }); if (mine !== turn) return; old = r.old; if (!typed) until.value = r.until || ''; beside.replaceChildren(...old ? [h('label', { class: 'swap' }, swap, h('span', {}, 'It takes the place of'), h('q', {}, old.text))] : []); } catch { beside.replaceChildren(); } };
  box.oninput = look; look();
  const go = () => { const text = box.value.trim(); if (given.id) return call('correct_fact', { fact: given.id, text, until: until.value }); return call('remember', { text, ...(until.value && { until: until.value }), ...(old && swap.checked && { replaces: old.id }) }); };
  sheet(w, given.id ? 'Correct it' : 'What should Mellobell remember?', [], go, given.id ? 'Save' : 'Remember it', { show: h('div', { class: 'form2' }, h('label', {}, 'One sentence that makes sense by itself', box), beside, h('label', {}, 'Holds until, if it has an end', until)) }); box.focus();
}

function memories(w) {
  const at = standing(w, { label: 'What Mellobell remembers' }); let d = null, find = '';
  // A fact and all that it took the place of are one matter: one row, the oldest first.
  const matters = all => { const by = new Map(all.map(f => [f.id, f])), taken = new Set(all.map(f => f.took).filter(Boolean)); return all.filter(f => !taken.has(f.id)).map(f => { const row = [f]; while (row[0].took && by.has(row[0].took)) row.unshift(by.get(row[0].took)); return row; }); };
  const whole = f => `“${f.text}”`, since = f => `${f.by === 'assistant' ? 'The assistant suggested it on' : 'Said on'} ${day(f.day)}${f.until ? `, holds until ${day(f.until)}` : ''}`;

  function lines(rows) {
    const today = nowDay(), all = rows.flat(), first = [...all.map(f => f.day), later(today, -28)].sort()[0], long = Math.max(28, (dated(today) - dated(first)) / DAY), last = later(today, Math.round(Math.min(Math.max(long * .12, ...all.filter(f => f.until > today).map(f => (dated(f.until) - dated(today)) / DAY)), long * .4))), x = iso => Math.max(0, Math.min(100, (dated(iso) - dated(first)) / (dated(last) - dated(first)) * 100));
    const months = []; for (let m = new Date(dated(first).getFullYear(), dated(first).getMonth() + 1, 1, 12); m < dated(last); m = new Date(m.getFullYear(), m.getMonth() + 1, 1, 12)) months.push(m.toISOString().slice(0, 10)); const every = Math.ceil(months.length / 6), shown = months.filter((_, i) => i % every === 0);
    const piece = f => { const end = f.ended || (f.until && f.until < last ? f.until : last), from = x(f.day), to = x(end), now = f.state === 'now'; return h('i', { class: `held ${now ? '' : 'was'} ${!f.ended && !f.until ? 'open' : ''}`, style: `left:${from}%;width:${Math.max(.8, to - from)}%`, onpointerenter: e => tip(e, [f.text, since(f), f.ended ? `Replaced on ${day(f.ended)}` : f.state === 'over' ? 'Its time is over' : ''].filter(Boolean)), onpointerleave: () => $('tip').hidden = true }, (f.ended || f.until && f.until <= last) && h('b')); };
    return h('div', { class: 'told-on' }, h('div', { class: 'axis', 'aria-hidden': 'true' }, h('span'), h('div', {}, shown.filter(m => Math.abs(x(m) - x(today)) > 9).map(m => h('span', { style: `left:${x(m)}%` }, dated(m).toLocaleDateString('en', { month: 'short' }))), h('b', { style: `left:${x(today)}%` }, 'Today'))),
      rows.map(row => { const f = row.at(-1); return h('button', { type: 'button', onclick: () => one(row) }, h('span', {}, h('b', {}, f.text), h('small', {}, since(f), row.length > 1 && `, in place of ${many(row.length - 1, 'older one')}`)), h('span', { class: 'time' }, h('i', { class: 'today', style: `left:${x(today)}%` }), row.map(piece))); }));
  }

  // One matter: what holds, what held before, who may read it, and the two things that can be done with it.
  function one(row) {
    const f = row.at(-1), may = h('input', { type: 'checkbox', class: 'switch', checked: !f.stays, onchange: async () => { may.disabled = true; if (!await act('share_fact', { fact: f.id, stays: !may.checked })) may.checked = !may.checked; else await load(); may.disabled = false; } }), shutIt = () => w.el.querySelector('.sheet')?.remove();
    sheet(w, 'What Mellobell remembers', [], () => { rememberForm(w, f); }, 'Correct it', { keep: 'Close', show: h('div', { class: 'form2' }, h('p', { class: 'word' }, whole(f)), h('p', { class: 'dim' }, `${since(f)}.`), row.length > 1 && h('dl', {}, row.slice(0, -1).reverse().flatMap(o => [h('dt', {}, `Until ${day(o.ended)}`), h('dd', {}, o.text)])),
      h('label', { class: 'swap' }, may, h('span', {}, 'Models on other computers may read it')), h('p', {}, h('button', { class: 'plain', type: 'button', onclick: async () => { if (await act('forget', { fact: f.id })) { shutIt(); await load(); } } }, 'Forget it'))) });
  }

  function reads(now) {
    return [h('p', {}, 'A model on this computer gets the few facts that fit a question, and never one that was replaced or has run out. A model anywhere else only gets those that you switch on. One that names a customer or supplier you keep here never leaves.'),
      h('div', { class: 'may-read' }, now.map(f => { const on = h('input', { type: 'checkbox', class: 'switch', checked: !f.stays, 'aria-label': `Models on other computers may read: ${f.text}`, onchange: async () => { on.disabled = true; if (await act('share_fact', { fact: f.id, stays: !on.checked })) await load(); else { on.checked = !on.checked; on.disabled = false; } } }); return h('label', {}, h('span', {}, f.text), on); }))];
  }

  function draw() {
    if (!d) return; const now = d.facts.filter(f => f.state === 'now'), over = d.facts.filter(f => f.state === 'over'), rows = matters(d.facts).filter(r => r.at(-1).state === 'now'), newest = now[0], add = button('Remember something', () => rememberForm(w), 'main');
    at.scene({ word: 'Memory', thing: 'ledger', alt: 'A ledger with a strap', line: newest ? h('span', {}, whole(newest)) : 'Nothing is remembered yet. Say “Remember that Hartwell wants paper invoices”, here or anywhere you can type or talk.', acts: [add] });
    const shown = () => { const words = find.toLowerCase().split(/\s+/).filter(Boolean); return rows.filter(r => words.every(x => r.at(-1).text.toLowerCase().includes(x))); };
    const place = h('div', {}), fill = () => { const some_ = shown(); place.replaceChildren(some_.length ? lines(some_) : h('p', { class: 'none' }, 'Nothing matches.')); }, search = rows.length > 8 && h('input', { type: 'search', placeholder: 'Search', 'aria-label': 'Search what is remembered', value: find, oninput: e => { find = e.target.value; fill(); } });
    at.chapters([now.length > 0 && ['now', 'What holds now', many(now.length, 'fact'), '', () => { fill(); return [search, place]; }, false, true],
      over.length > 0 && ['over', 'Its time is over', `${many(over.length, 'fact')}, no longer used`, '', () => [h('p', {}, 'No answer rests on these any more. If one still holds, take its end away.'), h('div', { class: 'may-read' }, over.map(f => h('div', {}, h('span', {}, f.text, h('small', {}, `Until ${day(f.until)}`)), button('It still holds', async () => { if (await act('correct_fact', { fact: f.id, until: '' })) load(); }, ''), button('Forget it', async () => { if (await act('forget', { fact: f.id })) load(); }, ''))))]],
      now.length > 0 && ['reads', 'Who may read it', now.every(f => f.stays) ? 'Only models on this computer' : `${now.filter(f => !f.stays).length} of ${now.length} may leave`, '', () => reads(now)]]);
  }
  async function load() { try { d = await api('/api/desk/memory'); draw(); } catch (e) { toast(e.message, true); } }
  load();
  return { show: at.root, update: load, go: k => { if (k?.find) { find = k.find; draw(); at.open('now'); } else if (k?.fact) { const row = d && matters(d.facts).find(r => r.some(f => f.id === k.fact)); if (row) one(row); } else if (k?.add) rememberForm(w, { text: k.add }); else if (typeof k === 'string') at.open(k); } };
}
