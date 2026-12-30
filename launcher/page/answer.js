'use strict';
/* A question and what the records and documents say to it. No model is asked for this */
// A list says how many first, and its records stand below. "3 overdue invoices: Invoice 30, …" becomes "3 overdue invoices."
const headed = a => { const cut = a.text.indexOf(': '); return a.of > 1 && a.rows.length > 1 && cut > 0 && /^(\d|yes|no)/i.test(a.text) ? a.text.slice(0, cut) + '.' : a.text; };
const insteadOf = text => [button('Ask the assistant', () => launch('assistant', text)), button('Work on it in the Builder', () => solveFor(text))];
const heading = t => h('header', {}, h('h1', { class: t.length > 90 ? 'long' : null }, t));
// A column that says nothing in any of these rows is left out.
const rowsOf = a => a.rows.length > 0 && h('div', { 'data-secret': a.apart ? 'apart' : null }, grid(a.columns.map((c, i) => a.rows.some(r => r[i] != null && r[i] !== '') && [c, r => a.kinds ? shownAs(a.kinds[i], r[i]) : r[i], a.kinds ? ['number', 'whole'].includes(a.kinds[i]) ? 'num' : a.kinds[i] === 'date' ? 'date' : '' : a.rows.every(r => typeof r[i] === 'number' || /^\$?[\d,.]+( \w+)?$/.test(r[i])) ? 'num' : '']).filter(Boolean), a.rows));
const goThere = a => launch(a.window, a.go || (a.kind === 'decisions' ? 'decisions' : { find: a.find }));
// A question that is asked every morning stands on the start screen, answered anew each time it is shown.
const keepAsking = (text, a) => button('Show it when I open Mellobell', oops(async () => { pins.all = (await api('/api/desk/pins', { question: text, ...a.go?.sql && { base: a.go.id, table: a.go.table, sql: a.go.sql, was: a.go.was } })).pins; under(); toast('It is on the start screen, worked out anew each time.'); }), '');
const recordOfAnswer = (a, first, text) => [first ? heading(headed(a)) : h('h2', { class: 'also' }, headed(a)), h('p', { class: 'acts next' }, button(`Open in ${APPS[a.window].name}`, () => goThere(a), first ? 'main' : ''), first && text && keepAsking(text, a)), a.kind === 'table' && a.text.includes(': ') && h('p', {}, a.text.slice(a.text.indexOf(': ') + 2)), a.read && h('p', { class: 'dim' }, `${a.read} wrote your question down, and Mellobell worked out the answer.`), a.left?.length > 0 && h('p', { class: 'bad' }, `Nothing in it accounts for ${list3(a.left.slice(0, 5).map(l => `“${l}”`))}. Open it to see what was counted.`), (a.of > 1 || a.kind === 'table') && rowsOf(a), a.of > a.rows.length && h('p', { class: 'dim' }, `The first ${a.rows.length} of ${a.of}.`)];
const placeInDocument = d => h('section', { class: 'passage' }, h('blockquote', {}, d.quote), h('p', { class: 'dim' }, `${d.name}, ${whereIn(d).toLowerCase()}`, d.missing.length > 0 && `. It doesn’t mention ${anyOf(d.missing.map(m => `“${m}”`))}.`), h('p', { class: 'acts' }, button(d.at != null ? 'Play it' : d.what === 'note' ? 'Open the note' : 'Show the page', () => launch('documents', { passage: d.passage }))));
// What people told RattleOS to remember. The sentence stands as it was said, with its day.
const saidOn = f => f.past ? `This held until ${day(f.until)}. It was said on ${day(f.day)}.` : `${f.by === 'assistant' ? 'The assistant suggested it, and it was kept on' : 'Someone here said so on'} ${day(f.day)}${f.until ? `. It holds until ${day(f.until)}` : ''}.`;
const fromMemory = (all, first) => [first && heading(all[0].past ? 'Nothing that still holds.' : all[0].text), !first && h('h2', { class: 'also' }, 'Mellobell also remembers'), all.map((f, i) => h('section', { class: 'passage' }, !(first && i === 0 && !f.past) && h('blockquote', {}, f.text), h('p', { class: 'dim' }, saidOn(f)))), h('p', { class: 'acts' }, button('Open the memory', () => launch('memory', { fact: all[0].id })))];
function replies(a, text) {
  const [one, two] = a.records, near = a.documents, kept = a.facts || [], knows = kept.length > 0 && kept[0].share >= .5, sure = near.length > 0 && !near[0].missing.length, typo = a.read.length > 0 && h('p', { class: 'dim' }, a.read.map(([from, to]) => `“${from}” was read as “${to}”.`).join(' '));
  return (one ? [recordOfAnswer(one, true, text), typo, two && recordOfAnswer(two), kept.length > 0 && fromMemory(kept), near.length > 0 && part('Your documents also say', '', near.map(placeInDocument))]
    : knows ? [fromMemory(kept, true), near.length > 0 && sure && part('Your documents also say', '', near.map(placeInDocument))]
    : near.length ? [heading(sure ? 'Your documents say' : 'This comes closest in your documents.'), near.map(placeInDocument), kept.length > 0 && fromMemory(kept), !sure && part('Not what you meant?', '', h('p', { class: 'acts' }, insteadOf(text)))]
    : [heading('Neither the records nor the documents say.'), kept.length > 0 && fromMemory(kept), a.unknown.length > 0 && h('p', { class: 'dim' }, `The records don’t know ${anyOf(a.unknown.map(m => `“${m}”`))}.`), h('p', { class: 'acts next' }, insteadOf(text))]).flat(3).filter(Boolean);
}
function answered(w) {
  const box = h('input', { type: 'search', maxLength: 1000, placeholder: 'How many invoices are unpaid?', 'aria-label': 'Your question', autocomplete: 'off' }), body = h('div', { class: 'report', 'aria-live': 'polite' }); let turn = 0;
  async function go(text) {
    const mine = ++turn; box.value = text; body.replaceChildren(h('p', { class: 'dim' }, 'Looking…'));
    try {
      const a = await api('/api/desk/answer', { text }); if (mine === turn) body.replaceChildren(...replies(a, text));
    } catch (e) { if (mine === turn) body.replaceChildren(heading('That couldn’t be looked up.'), h('p', {}, e.message)); }
  }
  const form = h('form', { class: 'inquire', onsubmit: e => { e.preventDefault(); if (box.value.trim()) go(box.value.trim()); } }, box, h('button', { class: 'do main' }, 'Answer'));
  body.append(heading('What do you want to know?'), h('p', { class: 'dim' }, 'Your records and documents answer. No AI is asked.'));
  return { show: h('div', { class: 'body' }, form, body), go };
}
const anyOf = all => new Intl.ListFormat(undefined, { type: 'disjunction' }).format(all);
// While someone types, the answer already stands under the field.
const instant = { text: '', a: null, wait: 0 };
const askable = text => S.company && !text.startsWith('>') && text.split(/\s+/).length > 1;
async function lookUp(box, show) {
  clearTimeout(instant.wait); const text = box.value.trim();
  try { const a = await api('/api/desk/answer', { text }); if (box.value.trim() !== text || document.activeElement !== box) return; instant.text = text; instant.a = a; show(); } catch { /* The list stays as it is. */ }
}
function meanwhile(box, show) { clearTimeout(instant.wait); const text = box.value.trim(); if (instant.text !== text) instant.a = null; if (askable(text)) instant.wait = setTimeout(() => lookUp(box, show), 140); }
function instantly(text) {
  const a = instant.text === text.trim() && instant.a; if (!a) return null; const one = a.records[0], near = a.documents[0], short = t => t.length > 170 ? t.slice(0, 168).replace(/[\s,]+\S*$/, '') + ' …' : t;
  if (one) return { sign: 'answer', name: short(one.text), note: 'From your records', go: () => launch('answer', a.text) };
  const kept = a.facts?.[0]; if (kept && a.question && kept.share >= .5 && !kept.past) return { sign: 'memory', name: short(kept.text), note: `Remembered since ${day(kept.day)}`, go: () => launch('answer', a.text) };
  if (near && (a.question ? near.share >= .5 : near.share >= .75)) return { sign: 'answer', name: short(near.quote), note: near.missing.length ? `Closest place, in ${near.name}` : near.name, go: () => launch('answer', a.text) };
  return null;
}
