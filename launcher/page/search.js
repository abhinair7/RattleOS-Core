'use strict';
/* The one field: apps, records, actions, settings, a problem to solve or a question for the assistant */
const IDEAS = ['Scrap counts are on paper', 'Mill 2 keeps stopping', 'We retype orders from emails'];
let picked = 0, results = [];
function find(text) {
  if (text.trimStart().startsWith('>')) {
    const command = text.trimStart().slice(1).trim();
    return command ? [{ sign: 'overview', name: command, note: 'Do this. A change is shown before it counts', go: () => localCommand(command) }] : [];
  }
  const words = text.toLowerCase().trim(), all = []; if (!words) return all; const has = s => words.split(/\s+/).every(w => s.toLowerCase().includes(w));
  const add = (sign, name, note, go) => all.push({ sign, name, note, go });
  for (const [id, app] of Object.entries(APPS)) if (has(`${app.name} ${app.words || ''}`)) add(id, app.name, 'App', () => launch(id));
  for (const t of Object.values(TOOLS)) if (has(`${t.name} ${t.about} ${t.words}`) || GROUPS.some(([g, l]) => l.includes(t) && has(`${g} engineer tools`))) add(t, t.name, t.about, t.go);
  for (const [name, app, act] of [['New order', 'orders', () => orderForm(open.get('orders'))], ['Report parts made', 'production'], ['Record a machine stop', 'production'], ['Write down a decision', 'reports', () => decisionForm(open.get('reports'))], ['Add a customer', 'customers'], ['Add a product', 'stock']]) if (has(name)) add(app, name, 'Action', () => { launch(app); act?.(); });
  for (const [name, id] of [['Wi-Fi settings wifi internet network', 'wifi'], ['Bluetooth settings headphones', 'bluetooth'], ['Sound settings volume speaker', 'sound'], ['Display settings screen brightness', 'display'], ['Battery settings power', 'battery'], ['Printer settings print scanner', 'printers']]) if (has(name)) add(SIGNS.plug, name.split(' settings')[0] + ' settings', 'This computer', () => control({ what: 'settings', value: id }));
  for (const c of S.customers.filter(c => has(`${c.name} ${c.contact}`)).slice(0, 3)) add('customers', c.name, `Customer, ${c.orders} orders`, () => launch('customers', { find: c.name }));
  for (const p of S.products.filter(p => has(`${p.name} ${p.sku}`)).slice(0, 3)) add('stock', p.name, `${p.stock} in stock`, () => launch('stock', { find: p.name }));
  for (const m of S.machines.filter(m => has(`${m.name} ${m.kind}`)).slice(0, 3)) add('production', m.name, { running: 'Running', stopped: `Stopped: ${m.stopped}`, free: 'Free' }[m.status], () => launch('production', { find: m.name }));
  const solve = { sign: 'builder', name: `Solve: ${text}`, note: 'Find out what to build for it', go: () => solveFor(text) }, asks = { sign: 'assistant', name: `Ask: ${text}`, note: 'The assistant answers from your records', go: () => launch('assistant', text) };
  const question = /^(who|what|which|how (many|much)|when|where|do we|is |are |show|list)\b/i.test(text) || /\?$/.test(text); all.splice(7);
  const batch = text.match(/\b(?:batch|lot)\s+([\w./-]+)/i)?.[1]; if (batch) return [{ sign: 'supply', name: `Trace batch ${batch}`, note: 'Which orders have something from it', go: () => launch('supply', { batch }) }, asks, ...all];
  return all.length && words.split(/\s+/).length < 4 ? [...all, solve, asks] : question ? [asks, solve, ...all] : [solve, asks, ...all];
}
function seek() {
  const box = h('input', { placeholder: 'Search, ask or describe a problem', 'aria-label': 'Search, ask or describe a problem', role: 'combobox', 'aria-controls': 'found', 'aria-expanded': 'false', autocomplete: 'off', maxLength: 4000, oninput: () => { picked = 0; show(); meanwhile(box, show); }, onkeydown: async e => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { if (results.length) { e.preventDefault(); picked = (picked + (e.key === 'ArrowDown' ? 1 : -1) + results.length) % results.length; show(); } } else if (e.key === 'Enter') { e.preventDefault(); if (!picked && askable(box.value.trim()) && instant.text !== box.value.trim()) await lookUp(box, show); run(results[picked]); } else if (e.key === 'Escape') { e.stopPropagation(); if (box.value) { box.value = ''; show(); } else { seekShut(); box.blur(); } } } });
  const list = h('div', { id: 'found', role: 'listbox', hidden: true, onpointerdown: e => e.preventDefault() }); box.onblur = () => { list.hidden = true; }; box.onfocus = () => show(); const run = r => { if (!r) return; box.value = ''; show(); seekShut(); r.go(); };
  function show() { results = S.company ? find(box.value) : []; const known = S.company && instantly(box.value); if (known) results.splice(['App', 'Action', 'This computer'].includes(results[0]?.note) || results[0]?.name.startsWith('Trace batch') ? 1 : 0, 0, known); list.hidden = !results.length; box.setAttribute('aria-expanded', String(!list.hidden)); list.replaceChildren(...results.map((r, i) => h('button', { role: 'option', id: 'r' + i, tabIndex: -1, 'aria-selected': String(i === picked), onpointermove: () => { if (picked !== i) { picked = i; list.querySelectorAll('button').forEach((b, n) => b.setAttribute('aria-selected', String(n === i))); } }, onclick: () => run(r) }, r.sign.id ? h('img', { class: 'thing', src: `/art/icons/${r.sign.id}.webp`, alt: '' }) : APPS[r.sign] ? tile(APPS[r.sign]) : h('span', { class: 'tile' }, icon(r.sign)), h('span', { class: r.sign.id === 'answer' || r.sign === 'answer' ? 'said' : null }, h('b', {}, r.name), h('small', {}, r.note)), i === picked ? h('kbd', {}, 'Enter') : ''))); if (results.length) box.setAttribute('aria-activedescendant', 'r' + picked); else box.removeAttribute('aria-activedescendant'); list.children[picked]?.scrollIntoView({ block: 'nearest' }); }
  $('ask').replaceChildren(h('div', { class: 'field' }, icon('M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM16 16l4.500 4.500'), box, h('kbd', {}, cmd + 'K')), list); $('ask').hidden = false;
}
function seekOpen() { if (!S.company) return; if (document.body.classList.contains('bare')) return need.focus(); $('menu').hidden = $('panel').hidden = true; const box = $('ask').querySelector('input'); box.focus(); box.select(); }
function seekShut() { const box = $('ask').querySelector('input'); if (box && document.activeElement === box) box.blur(); const list = document.getElementById('found'); if (list) list.hidden = true; }
