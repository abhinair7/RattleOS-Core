'use strict';
/* A question and what the records and documents say to it. No model is asked for this */
// A list says how many first, and its records stand below. "3 overdue invoices: Invoice 30, …" becomes "3 overdue invoices."
const headed = a => { const cut = a.text.indexOf(': '); return a.of > 1 && a.rows.length > 1 && cut > 0 && /^(\d|yes|no)/i.test(a.text) ? a.text.slice(0, cut) + '.' : a.text; };
const insteadOf = text => [button('Ask the assistant', () => launch('assistant', text)), button('Work on it in the Builder', () => solveFor(text))];
const heading = t => h('header', {}, h('h1', { class: t.length > 90 ? 'long' : null }, t));
const rowsOf = a => a.rows.length > 0 && grid(a.columns.map((c, i) => [c, r => r[i], a.rows.every(r => typeof r[i] === 'number' || /^\$?[\d,.]+( \w+)?$/.test(r[i])) ? 'num' : '']), a.rows);
const recordOfAnswer = (a, first) => [first ? heading(headed(a)) : h('h2', { class: 'also' }, headed(a)), h('p', { class: 'acts next' }, button(`Open in ${APPS[a.window].name}`, () => launch(a.window, a.kind === 'decisions' ? 'decisions' : { find: a.find }), first ? 'main' : '')), a.of > 1 && rowsOf(a), a.of > a.rows.length && h('p', { class: 'dim' }, `The first ${a.rows.length} of ${a.of}.`)];
const placeInDocument = d => h('section', { class: 'passage' }, h('blockquote', {}, d.quote), h('p', { class: 'dim' }, `${d.name}, page ${d.page}`, d.missing.length > 0 && `. It doesn’t mention ${anyOf(d.missing.map(m => `“${m}”`))}.`), h('p', { class: 'acts' }, button('Show the page', () => launch('documents', { passage: d.passage }))));
function replies(a, text) {
  const [one, two] = a.records, near = a.documents, sure = near.length > 0 && !near[0].missing.length, typo = a.read.length > 0 && h('p', { class: 'dim' }, a.read.map(([from, to]) => `“${from}” was read as “${to}”.`).join(' '));
  return (one ? [recordOfAnswer(one, true), typo, two && recordOfAnswer(two), near.length > 0 && part('Your documents also say', '', near.map(placeInDocument))]
    : near.length ? [heading(sure ? 'Your documents say' : 'This comes closest in your documents.'), near.map(placeInDocument), !sure && part('Not what you meant?', '', h('p', { class: 'acts' }, insteadOf(text)))]
    : [heading('Neither the records nor the documents say.'), a.unknown.length > 0 && h('p', { class: 'dim' }, `The records don’t know ${anyOf(a.unknown.map(m => `“${m}”`))}.`), h('p', { class: 'acts next' }, insteadOf(text))]).flat(3).filter(Boolean);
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
  if (near && (a.question ? near.share >= .5 : near.share >= .75)) return { sign: 'answer', name: short(near.quote), note: near.missing.length ? `Closest place, in ${near.name}` : near.name, go: () => launch('answer', a.text) };
  return null;
}
