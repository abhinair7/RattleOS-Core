'use strict';
/* What fits the words in the one field: departments, pages, records, actions, a problem to solve or a question for the assistant */
const IDEAS = ['Scrap counts are on paper', 'Mill 2 keeps stopping', 'We retype orders from emails'];
function find(text) {
  if (text.trimStart().startsWith('>')) {
    const command = text.trimStart().slice(1).trim();
    return command ? [{ sign: 'overview', name: command, note: 'Do this. A change is shown before it counts', go: () => localCommand(command) }] : [];
  }
  const words = text.toLowerCase().trim(), all = []; if (!words) return all; const has = s => words.split(/\s+/).every(w => s.toLowerCase().includes(w));
  const add = (sign, name, note, go) => all.push({ sign, name, note, go });
  for (const r of office.rooms) if (has(`${r.name} department`)) add('overview', r.name, 'Walk over', () => walk(r.id));
  for (const [id, app] of Object.entries(APPS)) if (has(`${app.name} ${app.words || ''}`)) add(id, app.name, 'Page', () => launch(id));
  for (const t of Object.values(TOOLS)) if (has(`${t.name} ${t.about} ${t.words}`)) add(t, t.name, t.about, t.go);
  for (const [name, app, act] of [['New order', 'orders', () => orderForm(open.get('orders'))], ['Report parts made', 'production'], ['Record a machine stop', 'production'], ['Write down a decision', 'reports', () => decisionForm(open.get('reports'))], ['Add a customer', 'customers'], ['Add a product', 'stock']]) if (has(name)) add(app, name, 'Action', () => { launch(app); act?.(); });
  for (const c of S.customers.filter(c => has(`${c.name} ${c.contact}`)).slice(0, 3)) add('customers', c.name, `Customer, ${c.orders} orders`, () => launch('customers', { find: c.name }));
  for (const p of S.products.filter(p => has(`${p.name} ${p.sku}`)).slice(0, 3)) add('stock', p.name, p.counted ? `${p.stock} in stock` : 'Not counted yet', () => launch('stock', { find: p.name }));
  for (const m of S.machines.filter(m => has(`${m.name} ${m.kind}`)).slice(0, 3)) add('production', m.name, { running: 'Running', stopped: `Stopped: ${m.stopped}`, free: 'Free' }[m.status], () => launch('production', { find: m.name }));
  const solve = { sign: 'builder', name: `Solve: ${text}`, note: 'Find out what to build for it', go: () => solveFor(text) }, asks = { sign: 'assistant', name: `Ask: ${text}`, note: 'The assistant answers from your records', go: () => launch('assistant', text) };
  const question = /^(who|what|which|how (many|much)|when|where|do we|is |are |show|list)\b/i.test(text) || /\?$/.test(text); all.splice(7);
  const batch = text.match(/\b(?:batch|lot)\s+([\w./-]+)/i)?.[1]; if (batch) return [{ sign: 'supply', name: `Trace batch ${batch}`, note: 'Which orders have something from it', go: () => launch('supply', { batch }) }, asks, ...all];
  return all.length && words.split(/\s+/).length < 4 ? [...all, solve, asks] : question ? [asks, solve, ...all] : [solve, asks, ...all];
}
async function seekOpen() { if (!S.company) return; if (last()) await walk(office.room, office.drawer, office.file); need.focus(); need.select(); }
