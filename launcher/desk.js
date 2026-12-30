// Which apps there are, the desktop, the Start menu and the keyboard. Every app is a file in page/.
'use strict';
/* The apps */
const APPS = {
  companymodel: { name: 'Company model', size: [820, 720], icon: 'M4 4h16v16H4z', make: companyModel.make },
  overview: { name: 'Overview', size: [1100, 700], full: true, icon: 'M4 19V11M10 19V5M16 19v-6M21 19H3', make: overview },
  predictions: { name: 'Predictions', size: [960, 760], icon: 'M4 4v16h16M7 15l4-5 4 2 5-7', make: predictionWindow },
  mailreport: { name: "Monthly email findings", size: [1000, 740], icon: "M4 5h16v14H4zM4 6l8 6 8-6", make: mailReportWindow },
  mcpdraft: { name: 'Build an MCP', size: [900, 730], icon: 'M4 8h16v11H4zM9 8V5h6v3', make: mcpDraftWindow },
  builder: { name: 'Builder', size: [1120, 760], icon: 'M9 18h6M10 21h4M12 3a6 6 0 0 0-3.600 10.800c.7.5 1.100 1.300 1.100 2.200h5c0-.9.4-1.700 1.100-2.200A6 6 0 0 0 12 3z', make: w => builder(w) },
  supply: { name: 'Supply chain', size: [1240, 800], full: true, icon: 'M3 7h11v9H3zM14 10h4l3 3v3h-7M7 19a1.500 1.500 0 1 0 0-3 1.500 1.500 0 0 0 0 3zM17 19a1.500 1.500 0 1 0 0-3 1.500 1.500 0 0 0 0 3z', make: w => supplyChain(w) },
  production: { name: 'Production', size: [1240, 800], full: true, icon: 'M3 20V10l5 3.500V10l5 3.500V10l5 3.500V20zM18 13V4h3v16M7 17h2M12 17h2', make: production },
  planning: { name: 'Planning', size: [1240, 800], full: true, icon: 'M4 6h16M4 12h16M4 18h16M7 4v4M13 10v4M10 16v4', make: w => planning(w) },
  maintenance: { name: 'Maintenance', size: [1240, 800], full: true, icon: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 3v3M12 18v3M3 12h3M18 12h3', make: w => maintenance(w) },
  quality: { name: 'Quality', size: [1240, 800], full: true, icon: 'M3 17l5-6 4 3 4-7 5 4M3 21h18M3 4h18', make: w => quality(w) },
  reports: { name: 'Reports', size: [1180, 800], icon: 'M5 20V9M12 20V4M19 20v-7', make: w => reports(w) },
  customers: { name: 'Customers', size: [1160, 720], icon: 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20c.3-4 3-6 6.500-6s6.200 2 6.500 6M16 4.500a3.500 3.500 0 0 1 0 6.500M18 14.500c2 .8 3.300 2.600 3.500 5.500', make: w => customers(w) },
  orders: { name: 'Orders', size: [1160, 720], icon: 'M3 7.500l9-4.500 9 4.500v9L12 21l-9-4.500zM3 7.500l9 4.500 9-4.500M12 12v9', make: w => orders(w) },
  stock: { name: 'Stock', size: [1160, 740], icon: 'M4 10l8-6 8 6v10H4zM8 20v-7h8v7M8 16.500h8', make: w => stock(w) },
  invoices: { name: 'Invoices', size: [1160, 740], icon: 'M6 3h9l4 4v14l-3-1.700L13 21l-3-1.700L7 21l-1-.6zM9 9h6M9 13h7M9 16.500h4', make: w => invoices(w) },
  work: { name: 'AI at work', size: [1240, 760], icon: 'M4 4h5v16H4zM10 4h5v16h-5zM16 4h4v16h-4z', make: w => atWork(w) },
  assistant: { name: 'Assistant', size: [660, 680], icon: 'M12 3l1.900 5.600L19.500 10.500l-5.600 1.900L12 18l-1.900-5.600L4.500 10.500l5.600-1.900zM19 16v4M17 18h4', make: assistant },
  permissions: { name: 'Permissions', size: [1180, 780], icon: 'M12 3l8 3v5.500c0 4.700-3.300 8-8 9.500-4.700-1.500-8-4.800-8-9.500V6zM8.500 12l2.500 2.500 4.500-5', make: permissions },
  shield: { name: 'Security', size: [980, 760], icon: 'M12 3l8 3v5.500c0 4.700-3.300 8-8 9.500-4.700-1.500-8-4.800-8-9.500V6zM12 9v4M12 16h.01', make: w => shield(w) },
  industry: { name: 'Where AI pays', size: [1240, 800], full: true, icon: 'M4 20V10M10 20V4M16 20v-8M22 20H2', make: w => industry(w) },
  stick: { name: 'USB stick', size: [1240, 800], full: true, icon: 'M8 11h8v10H8zM9.500 3h5v8h-5zM11.500 6h1', make: w => stick(w) },
  proof: { name: 'Rattle kernel', size: [1180, 780], icon: 'M12 3l8 3v5.500c0 4.700-3.300 8-8 9.500-4.700-1.500-8-4.800-8-9.500V6zM8.500 12l2.500 2.500 4.500-5', make: proof },
  compute: { name: 'Compute', size: [1160, 740], icon: 'M4 5h16v6H4zM4 13h16v6H4zM8 8h.01M8 16h.01', make: compute },
  prompts: { name: 'Prompt tests', size: [1120, 760], icon: 'M12 4V20M7 20H17M5 7H19M5 7L2.5 13H7.5ZM19 7L16.5 13H21.5Z', make: w => prompts(w) },
  tune: { name: 'Best setup', size: [1060, 760], icon: 'M4 7H14M18 7H20M4 17H8M12 17H20M16 5V9M10 15V19', make: w => tune(w) },
  scale: { name: 'Scale', size: [1060, 760], icon: 'M4 20V14M10 20V10M16 20V6M22 20H2', make: w => scale(w) },
  machine: { name: 'Machining', size: [1240, 800], icon: 'M4 20h16M6 20V8h12v12M9 4h6v7h-6zM12 11v5', make: w => machining(w) },
  pcb: { name: 'Board designer', size: [1240, 800], icon: 'M4 5h16v14H4zM8 9h5v5H8zM13 11h4M8 17h9M17 8v3', make: w => pcbDesk(w) },
  boards: { name: 'Boards', size: [1000, 760], icon: 'M7 7h10v10H7zM10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4', make: w => boards(w) },
  bring: { name: 'Bring in a file', words: 'import csv excel xlsx spreadsheet sheet upload load export erp orders parts products customers machines suppliers list', size: [1180, 760], full: true, icon: 'M12 3v11M7.500 9.500l4.500 4.500 4.500-4.500M4 15v5h16v-5', make: w => bring(w) },
  data: { name: 'Company data', size: [1000, 660], icon: 'M5 6c0-1.700 3.100-3 7-3s7 1.300 7 3-3.100 3-7 3-7-1.300-7-3zM5 6v12c0 1.700 3.100 3 7 3s7-1.300 7-3V6', make: records },
  bases: { name: 'Databases', size: [1180, 760], icon: 'M5 6c0-1.700 3.100-3 7-3s7 1.300 7 3-3.100 3-7 3-7-1.300-7-3zM5 6v12c0 1.700 3.100 3 7 3s7-1.300 7-3V6', make: w => bases(w) },
  flows: { name: 'Workflows', size: [1320, 820], icon: 'M4 5h6v5H4zM14 14h6v5h-6zM10 7.500h4a3 3 0 0 1 3 3V14', make: w => flows(w) },
  agents: { name: 'Agents', size: [1180, 780], icon: 'M12 3l1.900 5.600L19.500 10.500l-5.600 1.900L12 18l-1.900-5.600L4.500 10.500l5.600-1.900z', make: w => agents(w) },
  tools: { name: 'Tools', size: [1080, 720], icon: 'M4 8h16v11H4zM9 8V5h6v3M4 13h16', make: w => tools(w) },
  answer: { name: 'Answer', size: [980, 700], icon: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM16 16l4.500 4.500', make: w => answered(w) },
  health: { name: 'Health', size: [980, 760], icon: 'M3 12h4l3-8 4 16 3-8h4', make: w => health(w) },
  documents: { name: 'Documents', size: [1180, 760], icon: 'M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h7', make: documents },
  memory: { name: 'Memory', size: [1080, 720], icon: 'M5 4h13v16H5zM8 4v16M11 8h4M11 12h4', make: memories },
  traces: { name: 'AI cost and speed', size: [1180, 760], icon: 'M3 6h8M7 12h9M12 18h9', make: metered },
  accounts: { name: 'Accounts', size: [820, 660], icon: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.500 20.500c.5-4 3.500-6 7.500-6s7 2 7.500 6', make: accounts },
  setup: { name: 'AI setup', size: [1180, 760], icon: 'M12 8.500a3.500 3.500 0 1 0 0 7 3.500 3.500 0 0 0 0-7zM12 2.500v3M12 18.500v3M2.500 12h3M18.500 12h3M5.300 5.300l2.100 2.100M16.600 16.600l2.100 2.100M18.700 5.300l-2.100 2.100M7.400 16.600l-2.100 2.100', make: () => ({ show: h('iframe', { src: '/setup', title: 'AI setup', onload: wear }) }) },
};
const stockForm = (w, p) => sheet(w, `${p.name}: how many are there now?`, [['stock', 'In stock', { type: 'number', min: 0, value: p.stock, required: true }]], v => call('set_stock', { product: p.name, stock: v.stock }), 'Save');

/* The right mouse button, or the menu key: what can be done with the thing under it */
function offer(e, items) {
  document.getElementById('right')?.remove(); items = items.filter(Boolean); while (items.length && items[0] === '-') items.shift(); if (!items.length) return; e.preventDefault(); const from = document.activeElement;
  const shutIt = back => { box.remove(); removeEventListener('pointerdown', out, true); if (back) from?.focus?.({ preventScroll: true }); }, out = x => { if (!box.contains(x.target)) shutIt(); };
  const box = h('div', { id: 'right', role: 'menu', oncontextmenu: x => x.preventDefault(), onkeydown: x => { const all = [...box.querySelectorAll('button:not(:disabled)')], at = all.indexOf(document.activeElement), to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: -1 }[x.key]; x.stopPropagation(); if (to !== undefined) { x.preventDefault(); all.at(to % all.length).focus(); } else if (x.key === 'Escape' || x.key === 'Tab') { x.preventDefault(); shutIt(true); } } }, items.map(i => i === '-' ? h('hr') : h('button', { role: 'menuitem', disabled: i[2], onclick: () => { shutIt(); i[1](); } }, i[0], i[3] && h('kbd', {}, i[3]))));
  $('world').append(box); const r = e.target.getBoundingClientRect(), x = e.clientX || r.left + 24, y = e.clientY || r.bottom; Object.assign(box.style, { left: Math.max(4, Math.min(x, innerWidth - box.offsetWidth - 4)) + 'px', top: Math.max(4, Math.min(y, innerHeight - box.offsetHeight - 4)) + 'px' }); box.querySelector('button:not(:disabled)')?.focus({ preventScroll: true }); addEventListener('pointerdown', out, true);
}
const move = (w, n) => { w.room = n; w.el.hidden = n !== room; front(last()?.id); };
const windowMenu = w => [w.el.classList.contains('away') || w.id !== last()?.id ? ['Show', () => launch(w.id)] : ['Minimize', () => away(w.id), 0, 'Ctrl+Alt+↓'], ['Maximize or restore', () => { launch(w.id); fill(w.el); }, 0, 'Ctrl+Alt+↑'], ['Left half', () => { launch(w.id); fill(w.el, 'left'); }, 0, 'Ctrl+Alt+←'], ['Right half', () => { launch(w.id); fill(w.el, 'right'); }, 0, 'Ctrl+Alt+→'], '-', ...[1, 2, 3].filter(n => n !== w.room).map(n => [`Move to desktop ${n}`, () => move(w, n)]), '-', ['Close', () => shut(w.id)]];
addEventListener('contextmenu', e => {
  const t = e.target, on = s => t.closest(s), w = [...open.values()].find(w => w.el.contains(t)); if (!S?.company || on('input,textarea,pre,.sheet,#film,#hello') || String(getSelection())) return;
  const id = on('[data-app]')?.dataset.app; if (id) return offer(e, open.has(id) ? windowMenu(open.get(id)) : [['Open', () => launch(id)]]);
  if (w && on('.win>header')) return offer(e, windowMenu(w));
  const about = aim(t), row = on('tbody tr'); if (about && !row) { e.preventDefault(); return pointAt(about, e.clientX && { x: e.clientX, y: e.clientY }); } if (row) { const press = b => [b.getAttribute('aria-label') || b.title && !b.classList.contains('see') && b.title || b.textContent, () => b.click(), b.disabled], text = [...row.cells].filter(c => !c.classList.contains('acts')).map(c => c.innerText.trim().replace(/\s+/g, ' ')).filter(Boolean).join('\t');
    const rest = [...givings(row), '-', ...[...row.querySelectorAll('button.see')].map(b => [`${b.title}: ${b.textContent}`, () => b.click()]), '-', text && ['Copy this row', () => copy(text)], ['Save this table as CSV', () => { const table = row.closest('table'), cells = r => [...r.cells].filter((c, i) => !table.tBodies[0].rows[0].cells[i].matches('.acts,.pic')).map(c => c.innerText.trim().replace(/\s+/g, ' ')); save('table.csv', comma([...table.rows].map(cells))); }]];
    if (about?.el === row) { e.preventDefault(); return pointAt(about, e.clientX && { x: e.clientX, y: e.clientY }, '', rest.filter(r => r && r !== '-')); }
    return offer(e, [...[...row.querySelectorAll('button:not(.see)')].map(press), '-', ...rest]); }
  if (on('#wall,#icons,#front,#index') || t.id === 'windows' || t.id === 'world') return offer(e, [['Show all windows', () => spread(true), !open.size, 'Ctrl+Alt+Tab'], ['Close all windows', () => [...open.keys()].forEach(shut), !open.size], '-', [look.theme === 'dark' ? 'Light' : 'Dark', () => setLook({ theme: look.theme === 'dark' ? 'light' : 'dark' })], ...[['hall', 'Assembly hall'], ['servers', 'Data hall'], ['plain', 'No picture']].filter(([v]) => v !== look.wallpaper).map(([v, n]) => [`Wallpaper: ${n}`, () => setLook({ wallpaper: v })])]);
});

let changes, lastIncident, warned, judged, born, agentWaits = 0, flowWaits = 0, atOnce = 0; async function follow() {
  if (!document.hidden && S.company && !document.querySelector('.sheet')) try { const news = await api('/api/desk/changed'), now = JSON.stringify({ ...news, kernel: 0 }); $('closed').hidden = true;
    // RattleOS was started again, maybe a newer one. The page starts again with it, but never while someone is typing.
    if (born && news.born !== born && !document.activeElement?.value) return location.reload(); born ||= news.born; agentWaits = news.agent; flowWaits = news.flow; if (atOnce !== news.running) { atOnce = news.running; tray(); } if (news.kernel !== judged) { judged = news.kernel; for (const f of [...verdicts]) f(); } if (news.incident && news.incident !== lastIncident) toast('An AI used a decoy and was stopped. Open Security to see which.', true);
    lastIncident = news.incident;
    if (news.trouble && news.trouble !== warned) toast(news.trouble + ' Open Company data, Backups to try again.', true); warned = news.trouble; if (changes && now !== changes) await refresh(); changes = now; } catch (e) { $('closed').hidden = !e.closed; }
  setTimeout(follow, 2000);
}

/* The desktop */
const TOOLS = Object.fromEntries([
  ['pcb', 'Design a circuit board', 'Say what it has to do, and get files that a factory can make', 'pcb altium kicad gerber electronics schematic hardware sensor modbus rs-485', 'pcb'],
  ['train', 'Train a model', 'Predict a column of your own data, tested on rows it never saw', 'machine learning ml forecast classification regression predict', 'bases', { at: 'train' }],
  ['compare', 'Compare models', 'Score models on questions from your own records', 'evaluation evals benchmark accuracy quality ab test', 'connections', { at: 'compare' }],
  ['models', 'Download models', 'See if a model fits this computer, then download it', 'ollama qwen llama local weights hugging face gguf', 'connections', { at: 'here' }],
  ['choose', 'Choose a model', 'Which model to start with, and the research behind it', 'research recommend papers claude', 'setup'],
  ['query', 'Query data', 'Read-only SQL on the company’s records', 'sql database sqlite export csv', 'data', 'query'],
  ['plan', 'Plan GPUs', 'How many GPUs a model needs, with vLLM, SGLang, Slurm, Kubernetes and Terraform files', 'capacity vram memory kv cache cluster deploy', 'compute', 'plan'],
  ['readings', 'Meter readings', 'Check electricity or water use against a limit', 'metrology energy power kwh liters litres', 'compute', 'readings'],
  ['load', 'Load test', 'Time every token of a running server', 'latency throughput ttft itl p99 benchmark tokens', 'compute', 'test'],
  ['gpus', 'GPU machines', 'The accelerators that are here and on the network', 'nvidia metal nodes hardware fleet', 'compute', 'machines'],
  ['servers', 'Model servers', 'Use your own vLLM, SGLang or Ollama server', 'endpoint openai compatible hosting rented cloud', 'connections', { at: 'servers' }],
  ['api', 'Connect an API', 'Add an API, an MCP server or an OpenAPI file', 'mcp integration tools github rest webhook', 'connections', { at: 'add' }],
  ['access', 'App access', 'Which app may use which tool and model', 'permissions policy security governance', 'connections', { at: 'apps' }],
  ['agent', 'Set up an agent', 'Describe a problem, pick what it may use, and watch it work', 'agentic rag retrieval embedding search', 'agents'],
  ['changes', 'Change history', 'Every change to the records, in a log that shows if it was altered', 'audit log hash chain', 'data', 'changes'],
  ['backups', 'Back up and restore', 'Checked copies of the company’s records', 'recovery restore disaster', 'data', 'backups'],
].map(([id, name, about, words, app, at]) => [id, { id, name, about, words, go: () => launch(app, at) }]));
// The desktop holds what people open every day. Start and search have everything.
const DESKTOP = ['overview', 'assistant', 'documents', 'reports', 'builder', 'shield'];
const GROUPS = [
  ['Company', ['industry', 'overview', 'supply', 'planning', 'production', 'quality', 'maintenance', 'customers', 'orders', 'stock', 'invoices', 'bring']],
  ['Look and ask', ['assistant', 'memory', 'work', 'predictions', 'reports', 'documents', TOOLS.query]],
  ['Build', ['builder', 'flows', 'bases', TOOLS.train, 'tools', 'pcb', 'boards', 'machine', TOOLS.api, TOOLS.agent, 'connections']],
  ['Models', ['companymodel', 'prompts', 'tune', TOOLS.choose, TOOLS.models, TOOLS.compare, TOOLS.servers]],
  ['Run', ['health', 'scale', 'traces', TOOLS.load, TOOLS.plan, TOOLS.gpus]],
  ['Protect', ['stick', 'shield', 'permissions', TOOLS.access, 'proof', TOOLS.changes, TOOLS.backups]],
  ['System', ['data', 'compute', 'accounts', 'setup']],
];
const entry = id => h('button', { 'data-app': id, onclick: () => { companyModel.visit(id); launch(id); } }, tile(APPS[id]), h('span', {}, APPS[id].name));
function dock() { $('dock').replaceChildren(...[...open.values()].filter(w => w.room === room).map(w => { const front = w.el.classList.contains('front') && !w.el.classList.contains('away'); return h('button', { 'data-app': w.id, title: APPS[w.id].name, 'aria-pressed': String(front), class: front ? 'front' : '', onclick: () => front ? away(w.id) : launch(w.id) }, tile(APPS[w.id]), h('span', {}, APPS[w.id].name)); })); rooms(); if (S.company) localStorage.setItem('windows', JSON.stringify([...open.keys()])); const bare = !!S.company && $('hello').hidden && !last(), was = document.body.classList.contains('bare'); document.body.classList.toggle('bare', bare); if (bare && !was && !document.querySelector('.sheet')) setTimeout(() => { if (document.body.classList.contains('bare') && document.activeElement === document.body) need.focus({ preventScroll: true }); }); }
function tray() { const n = (S.assistant?.cards.filter(c => c.state === 'waiting').length || 0) + agentWaits + flowWaits; $('tray').className = n ? 'waiting' : ''; $('tray').hidden = !S.company; document.title = n ? `${n} waiting, RattleOS` : 'RattleOS'; $('tray').replaceChildren(h('span', {}, n ? `${n} waiting for you` : atOnce ? `AI is at work on ${atOnce === 1 ? 'one thing' : `${atOnce} things`}` : 'No AI at work')); $('tray').onclick = () => launch('work'); }
function menu() {
  const box = $('menu'), on = box.hidden; box.hidden = !on; $('start').setAttribute('aria-expanded', on); if (!on) return;
  const grid = h('div', { class: 'groups' }), fits = (x, words) => words.toLowerCase().split(/\s+/).every(w => (typeof x === 'string' ? `${APPS[x].name} ${APPS[x].words || ''}` : `${x.name} ${x.about} ${x.words}`).toLowerCase().includes(w));
  const fill = words => grid.replaceChildren(...(S.company ? GROUPS : [['', ['setup']]]).map(([name, all]) => [name, name.toLowerCase().includes(words.trim().toLowerCase()) ? all : all.filter(x => fits(x, words.trim()))]).filter(([, all]) => all.length).map(group)), find = h('input', { type: 'search', placeholder: 'Find an app or tool', 'aria-label': 'Find an app or tool', style: 'width:100%', oninput: () => fill(find.value), onkeydown: e => e.key === 'Enter' && grid.querySelector('button')?.click() });
  fill(''); box.replaceChildren(find, ...[companyModel.suggestion()].filter(Boolean), grid, h('footer', {}, h('span', { class: 'dim' }, S.company?.name || 'RattleOS'), h('button', { class: 'plain', onclick: () => { menu(); film(); } }, 'Play the film'))); find.focus();
}
// The money of the place where this browser is.
function money5() { const away = { US: 'USD', GB: 'GBP', IN: 'INR', CA: 'CAD', AU: 'AUD' }, here = (navigator.languages || [navigator.language]).map(l => new Intl.Locale(l).region).find(Boolean); return /^(AT|BE|CY|DE|EE|ES|FI|FR|GR|HR|IE|IT|LT|LU|LV|MT|NL|PT|SI|SK)$/.test(here || '') ? 'EUR' : away[here] || 'USD'; }
// What anybody sees first is what RattleOS does, and no form. The form for their own company is one click away.
function hello() {
  const error = h('p', { class: 'error', role: 'alert' }), into = then => async e => {
    const all = [...e.target.closest('form').querySelectorAll('button')]; all.forEach(b => { b.disabled = true; });
    try { S = await api('/api/desk/start', { name: 'Example company', currency: money5(), tax: '0', sample: true }); } catch (x) { all.forEach(b => { b.disabled = false; }); return error.textContent = x.message; }
    $('hello').hidden = true; ready(); then?.();
  };
  $('hello').replaceChildren(h('form', { onsubmit: e => e.preventDefault() }, h('h1', {}, 'An AI turns against its company.'), h('p', {}, 'In a made-up factory, an assistant tries to get the records out and to rewrite its own rules. Watch what stops it.'), error,
    h('div', { class: 'ends' }, h('button', { class: 'do', type: 'button', onclick: into() }, 'Look around first'), h('button', { class: 'do main', type: 'button', onclick: into(() => launch('shield', { at: 'drill' })) }, 'Watch it happen')),
    h('p', { class: 'dim' }, 'It all runs on this computer, without an account. ', h('button', { class: 'plain', type: 'button', onclick: ownCompany }, 'Set up your own company')))); $('hello').hidden = false; if ($('film').hidden) $('hello').querySelector('.main').focus(); onSticks($('hello'));
}
// What the company does, in its own words. The plan that fits its work is one click away after that.
function ownCompany() {
  const does = h('input', { maxLength: 400, placeholder: 'We service rooftop units, 40 technicians', autocomplete: 'off' }), name = h('input', { maxLength: 80, autocomplete: 'organization' }), currency = h('select', {}, S.currencies.map(c => h('option', { selected: c === money5() }, c))), tax = h('input', { inputMode: 'decimal', value: '0' }), error = h('p', { class: 'error', role: 'alert' });
  const setUp = async () => {
    error.textContent = ''; if (!name.value.trim()) { error.textContent = 'Give your company a name first.'; return name.focus(); }
    try { S = await api('/api/desk/start', { name: name.value.trim(), currency: currency.value, tax: tax.value || '0', sample: false }); } catch (x) { return error.textContent = x.message; }
    if (does.value.trim()) await api('/api/desk/industry', { do: 'say', text: does.value }).catch(() => null); $('hello').hidden = true; ready();
  };
  $('hello').replaceChildren(h('form', { onsubmit: e => { e.preventDefault(); setUp(); } }, h('h1', {}, 'What does your company do?'), h('label', {}, 'In your own words', does), h('label', {}, 'Company name', name), h('details', {}, h('summary', {}, 'Currency and sales tax'), h('div', { class: 'pair' }, h('label', {}, 'Currency', currency), h('label', {}, 'Sales tax, in percent', tax))), error,
    h('div', { class: 'ends' }, h('button', { class: 'do', type: 'button', onclick: hello }, 'Back'), h('button', { class: 'do main' }, 'Start')), h('p', { class: 'dim' }, 'Your records stay on this computer.'))); $('hello').hidden = false; if ($('film').hidden) does.focus(); onSticks($('hello'));
}
// A browser that was never signed in takes one click. The signed-in page then opens the way it does at every start, and this one follows it.
function locked() {
  if ($('lock')) return; const said = h('p', { role: 'status' }, 'This browser hasn’t opened RattleOS before. One click signs it in, and it stays signed in.'), form = h('form', { id: 'lock' }, h('h1', {}, 'Welcome back'), said);
  // Only a computer that can't open a browser by itself needs the link.
  const byHand = () => { const link = h('input', { required: true, autocomplete: 'off', spellcheck: false }); said.textContent = 'RattleOS can’t open a browser on this computer. Its window shows an address. Paste that here once.'; form.append(h('label', {}, 'Address', link), h('div', { class: 'ends' }, h('button', { class: 'do main' }, 'Open'))); form.onsubmit = e => { e.preventDefault(); const key = link.value.trim().split('#')[1]; if (!key) return said.textContent = 'Paste the whole address, with the part after #.'; location.hash = key; location.reload(); }; link.focus(); };
  const go = h('button', { class: 'do main', type: 'button', onclick: async () => { go.disabled = true; const r = await fetch('/api/page', { method: 'POST' }).then(r => r.json()).catch(() => null); if (r?.opened) said.textContent = 'RattleOS is open in your usual browser. You can close this page.'; else { row.remove(); byHand(); } } }, 'Open RattleOS'), row = h('div', { class: 'ends' }, go);
  form.append(row); $('hello').replaceChildren(form); $('hello').hidden = false; go.focus();
}
addEventListener('storage', e => { if (e.key === 'signed' && e.newValue && $('lock')) location.reload(); });
// The desktop and Start hold the same groups. A tool opens its own page of an app.
const group = ([name, all]) => h('section', { 'aria-label': name }, h('h3', {}, name), all.map(x => typeof x === 'string' ? entry(x) : tool(x)));
const tool = t => h('button', { title: t.about, 'data-tool': t.id, onclick: t.go }, h('img', { class: 'thing', src: `/art/icons/${t.id}.webp`, alt: '', draggable: false }), h('span', {}, t.name));
function ready() { scenery(); if (S.company) { seek(); home(); } $('icons').replaceChildren(...(S.company ? DESKTOP.map(entry) : [])); dock(); tray(); }
function film() {
  const box = $('film'), v = box.querySelector('video'), end = () => { if (box.classList.contains('over')) return; box.classList.add('over'); document.body.classList.remove('opening'); removeEventListener('keydown', end); setTimeout(() => { box.hidden = true; v.pause(); }, 1100); ($('hello').querySelector('input, .main') || document.body.classList.contains('bare') && need)?.focus?.(); };
  if (calm) return; box.classList.remove('over'); box.hidden = false; document.body.classList.add('opening'); v.onended = v.onerror = end; v.src ||= '/art/film.mp4'; v.currentTime = 0; v.play().catch(end); box.onclick = end; addEventListener('keydown', end);
}
$('start').onclick = () => { panelShut(); menu(); }; const cmd = /Mac/.test(navigator.platform) ? '⌘' : 'Ctrl+';
$('quick').onclick = () => { if (!$('panel').hidden) return panelShut(); if (!$('menu').hidden) menu(); $('panel').hidden = false; $('quick').setAttribute('aria-expanded', 'true'); panel(); api('/api/desk/controls').then(s => { system = s; quick(); if (!$('panel').hidden) panel(); }).catch(() => {}); }; $('spread').append(icon('M3 6h8v6H3zM13 6h8v6h-8zM8 15h8v5H8z')); $('spread').onclick = () => spread(!$('windows').classList.contains('spread'));
addEventListener('pointerdown', e => { if (!$('panel').hidden && !e.target.closest('#panel,#quick')) panelShut(); if (!$('menu').hidden && !e.target.closest('#menu,#start')) menu(); }); const KEYS = [['Search, ask or start anything', `${cmd}K`], ['Ask about this window', `${cmd}J`], ['Search in this window', '/'], ['Move between rows, open one', '↑ ↓ Enter'], ['Say what should happen to a record', 'Point at it and type'], ['Everything a record can do', 'Right click'], ['Take the last change back', `${cmd}Z`], ['Half of the screen', 'Ctrl+Alt+← →'], ['Maximize, minimize', 'Ctrl+Alt+↑ ↓'], ['All windows', 'Ctrl+Alt+Tab'], ['Desktop 1, 2 or 3', 'Ctrl+Alt+1 2 3'], ['Speak', 'Hold the microphone'], ['Run a query, save it', `${cmd}Enter, ${cmd}S`]];
addEventListener('keydown', e => {  // Single keys, only while nobody is typing.
  if (e.ctrlKey || e.metaKey || e.altKey || !S.company || e.target.closest('input,textarea,select,[contenteditable]') || document.querySelector('.sheet')) return; const w = last();
  if (e.key === '/' && w) { const box = w.el.querySelector('input[type=search]'); if (box) { e.preventDefault(); box.focus(); box.select(); } }
  if (e.key === '?') { e.preventDefault(); const host = { el: $('world') }; sheet(host, 'Keyboard', [], async () => {}, 'Done', { show: h('dl', { class: 'keys' }, KEYS.map(([what, key]) => [h('dt', {}, what), h('dd', {}, h('kbd', {}, key))]).flat()) }); }
}); addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); return seekOpen(); } if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'j') { e.preventDefault(); const w = last(); if (w) w.el.querySelector(':scope>header .ai')?.click(); return; } if (e.ctrlKey && e.altKey) { const w = last(), side = { ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'all' }[e.key]; if (/^Digit[123]$/.test(e.code)) { e.preventDefault(); return enter(+e.code[5]); } if (w && side) { e.preventDefault(); return fill(w.el, side); } if (w && e.key === 'ArrowDown') { e.preventDefault(); return away(w.id); } if (e.key === 'Tab') { e.preventDefault(); return spread(!$('windows').classList.contains('spread')); } }
  if (e.key === 'Escape') { panelShut(); seekShut(); if (!$('menu').hidden) menu(); else spread(false); } });
const tick = () => { const n = new Date(); $('clock').textContent = `${n.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })}  ${n.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })}`; }; tick(); setInterval(tick, 5000);
// How the desktop looks comes from desktop.json, which people can also edit by hand.
let look = { theme: 'dark', density: 'compact', wallpaper: 'plain', overview: ['production', 'dispatch', 'stock', 'stops', 'invoices', 'calls'] };
function wear() { for (const k of ['theme', 'density', 'wallpaper']) document.documentElement.dataset[k] = look[k]; scenery(); for (const w of open.values()) { const f = w.el.querySelector('iframe'); if (f?.contentDocument) f.contentDocument.documentElement.dataset.theme = look.theme; } }
async function setLook(change) { const { file, error, ...now } = look; look = await api('/api/desk/look', { ...now, ...change }); wear(); if (S.company) for (const w of open.values()) w.update(); if (!$('panel').hidden) panel(); }
function begin() { let was; try { was = JSON.parse(localStorage.getItem('windows')); } catch { was = null; } const before = (Array.isArray(was) ? was : []).filter(id => APPS[id]); ready(); if (!S.company) hello(); // The same tab goes on where it was. A new one begins at the start, which offers to go on.
  else if (sessionStorage.getItem('going')) before.forEach(id => launch(id)); else if (before.length) { talk.was = before; under(); } sessionStorage.setItem('going', '1'); api('/api/desk/controls').then(s => { system = s; quick(); }).catch(() => {}); }
Promise.all([refresh(), api('/api/desk/look').then(l => { look = l; if (l.error) toast(l.error, true); }).catch(() => {})]).then(() => { wear(); if (S.locked) return door(S); if (!S.company && !sessionStorage.getItem('seen')) { sessionStorage.setItem('seen', '1'); film(); } begin(); // The film is for the very first time. After that nothing stands between a person and the start.
  tellOnce(); }).catch(e => { dock(); toast(e.message, true); });
follow(); setTimeout(guardPage, 700);
