// Which apps there are, the desktop, the Start menu and the keyboard. Every app is a file in page/.
'use strict';
/* The apps */
const APPS = {
  overview: { name: 'Overview', size: [1100, 700], full: true, icon: 'M4 19V11M10 19V5M16 19v-6M21 19H3', make: overview },
  solve: { name: 'Solve', size: [960, 720], icon: 'M9 18h6M10 21h4M12 3a6 6 0 0 0-3.600 10.800c.7.5 1.100 1.300 1.100 2.200h5c0-.9.4-1.700 1.100-2.200A6 6 0 0 0 12 3z', make: solver },
  production: { name: 'Production', size: [1180, 760], full: true, icon: 'M3 20V10l5 3.500V10l5 3.500V10l5 3.500V20zM18 13V4h3v16M7 17h2M12 17h2', make: production },
  reports: { name: 'Reports', size: [1180, 800], icon: 'M5 20V9M12 20V4M19 20v-7', make: w => reports(w) },
  customers: { name: 'Customers', size: [900, 600], icon: 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20c.3-4 3-6 6.500-6s6.200 2 6.500 6M16 4.500a3.500 3.500 0 0 1 0 6.500M18 14.500c2 .8 3.300 2.600 3.500 5.500', make: w => list(w, () => S.customers, c => `${c.name} ${c.contact} ${c.email}`, [
    ['Customer', c => [c.name, h('small', {}, c.contact)], 'main'], ['Email', c => c.email, 'hide'], ['Phone', c => c.phone, 'hide'], ['Orders', c => c.orders ? see('orders', c.orders, c.name) : 0, 'num hide'], ['Owes', c => c.owes ? see('invoices', money(c.owes), c.name) : '–', 'num'], ['', c => button('New order', () => orderForm(w, c.name)), 'acts']], 'No customers yet. Add one, or import a CSV file.',
    [load('customers', 'name, contact, email, phone'), button('Add customer', () => sheet(w, 'Add a customer', [['name', 'Company name', { required: true }], ['contact', 'Person'], ['email', 'Email', { type: 'email' }], ['phone', 'Phone']], v => call('add_customer', v), 'Add'), 'main')]) },
  orders: { name: 'Orders', size: [920, 600], icon: 'M3 7.500l9-4.500 9 4.500v9L12 21l-9-4.500zM3 7.500l9 4.500 9-4.500M12 12v9', make: w => list(w, () => S.orders, o => `${o.id} ${o.customer} ${o.lines.map(l => l.product).join(' ')}`, [
    ['Order', o => o.id, 'id'], ['Customer', o => [see('customers', o.customer), h('small', {}, o.lines.map(l => `${l.quantity} × ${l.product}`).join(', '))], 'main'], ['Date', o => day(o.day), 'date hide'], ['Status', o => mark(...ORDER[o.status])], ['Total', o => money(o.total), 'num'],
    ['', o => [o.status === 'open' && !o.invoice && button('Cancel', () => act('cancel_order', { order: o.id })), o.status === 'open' && button('Ship', () => act('ship_order', { order: o.id })), o.status !== 'cancelled' && (o.invoice ? see('invoices', `Invoice ${o.invoice}`, `#${o.invoice}`) : button('Invoice', () => act('create_invoice', { order: o.id })))], 'acts']], 'No orders yet.',
    [button('New order', () => orderForm(w), 'main')], { 'All orders': () => true, 'To ship': o => o.status === 'open', Shipped: o => o.status === 'shipped', Cancelled: o => o.status === 'cancelled' }) },
  stock: { name: 'Stock', size: [860, 670], icon: 'M4 10l8-6 8 6v10H4zM8 20v-7h8v7M8 16.500h8', make: w => list(w, () => S.products, p => `${p.name} ${p.sku}`, [
    ['', p => { const src = photo('goods', p.name); return src ? h('img', { class: 'thumb', src, alt: '', loading: 'lazy' }) : ''; }, 'pic'], ['Product', p => [p.name, h('small', {}, p.sku)], 'main'], ['Price', p => money(p.price), 'num'], ['In stock', p => p.low ? mark('bad', `${p.stock}, low`) : p.stock, 'num'], ['Warn at', p => p.reorder, 'num hide'], ['', p => button('Update', () => stockForm(w, p)), 'acts']], 'No products yet. Add one, or import a CSV file.',
    [load('products', 'name, price, sku, stock, reorder'), button('Add product', () => sheet(w, 'Add a product', [['name', 'Name', { required: true }], ['price', 'Price each', { required: true, inputMode: 'decimal' }], ['sku', 'Code'], ['stock', 'How many there are', { type: 'number', min: 0 }], ['reorder_at', 'Warn when it drops to', { type: 'number', min: 0 }]], v => call('add_product', v), 'Add'), 'main')], { 'All products': () => true, 'Running low': p => p.low }) },
  invoices: { name: 'Invoices', size: [920, 600], icon: 'M6 3h9l4 4v14l-3-1.700L13 21l-3-1.700L7 21l-1-.6zM9 9h6M9 13h7M9 16.500h4', make: w => list(w, () => S.invoices, i => `${i.id} ${i.customer}`, [
    ['Invoice', i => i.id, 'id'], ['Customer', i => [see('customers', i.customer), h('small', {}, 'For ', see('orders', `order ${i.order}`, `#${i.order}`))], 'main'], ['Due', i => day(i.due), 'date hide'], ['Status', i => mark(...BILL[i.status])], ['Total', i => money(i.total), 'num'], ['', i => [button('Print', () => invoicePaper(i)), !i.paid && button('Mark paid', () => act('mark_paid', { invoice: i.id }))], 'acts']], 'No invoices yet. Create one from an order.', [],
    { 'All invoices': () => true, Unpaid: i => !i.paid, Overdue: i => i.status === 'overdue', Paid: i => i.paid }) },
  assistant: { name: 'Assistant', size: [660, 680], icon: 'M12 3l1.900 5.600L19.500 10.500l-5.600 1.900L12 18l-1.900-5.600L4.500 10.500l5.600-1.900zM19 16v4M17 18h4', make: assistant },
  permissions: { name: 'Permissions', size: [740, 660], icon: 'M12 3l8 3v5.500c0 4.700-3.300 8-8 9.500-4.700-1.500-8-4.800-8-9.500V6zM8.500 12l2.500 2.500 4.500-5', make: permissions },
  proof: { name: 'Proof', size: [900, 680], icon: 'M12 3l8 3v5.500c0 4.700-3.300 8-8 9.500-4.700-1.500-8-4.800-8-9.500V6zM8.500 12l2.500 2.500 4.500-5', make: proof },
  compute: { name: 'Compute', size: [1160, 740], icon: 'M4 5h16v6H4zM4 13h16v6H4zM8 8h.01M8 16h.01', make: compute },
  data: { name: 'Company data', size: [1000, 660], icon: 'M5 6c0-1.700 3.100-3 7-3s7 1.300 7 3-3.100 3-7 3-7-1.300-7-3zM5 6v12c0 1.700 3.100 3 7 3s7-1.300 7-3V6', make: records },
  bases: { name: 'Databases', size: [1180, 760], icon: 'M5 6c0-1.700 3.100-3 7-3s7 1.300 7 3-3.100 3-7 3-7-1.300-7-3zM5 6v12c0 1.700 3.100 3 7 3s7-1.300 7-3V6', make: w => bases(w) },
  agents: { name: 'Agents', size: [1180, 780], icon: 'M12 3l1.900 5.600L19.500 10.500l-5.600 1.900L12 18l-1.900-5.600L4.500 10.500l5.600-1.900z', make: w => agents(w) },
  tools: { name: 'Tools', size: [1080, 720], icon: 'M4 8h16v11H4zM9 8V5h6v3M4 13h16', make: w => tools(w) },
  health: { name: 'Health', size: [980, 760], icon: 'M3 12h4l3-8 4 16 3-8h4', make: w => health(w) },
  documents: { name: 'Documents', size: [1180, 760], icon: 'M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h7', make: documents },
  traces: { name: 'Answer traces', size: [1120, 700], icon: 'M3 6h8M7 12h9M12 18h9', make: traces },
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
  const row = on('tbody tr'); if (row) { const press = b => [b.getAttribute('aria-label') || b.title && !b.classList.contains('see') && b.title || b.textContent, () => b.click(), b.disabled], text = [...row.cells].filter(c => !c.classList.contains('acts')).map(c => c.innerText.trim().replace(/\s+/g, ' ')).filter(Boolean).join('\t');
    return offer(e, [...[...row.querySelectorAll('button:not(.see)')].map(press), '-', ...[...row.querySelectorAll('button.see')].map(b => [`${b.title}: ${b.textContent}`, () => b.click()]), '-', text && ['Copy this row', () => copy(text)], ['Save this table as CSV', () => { const table = row.closest('table'), cells = r => [...r.cells].filter((c, i) => !table.tBodies[0].rows[0].cells[i].matches('.acts,.pic')).map(c => c.innerText.trim().replace(/\s+/g, ' ')); save('table.csv', comma([...table.rows].map(cells))); }]]); }
  if (on('#wall,#icons,#jobs') || t.id === 'windows' || t.id === 'world') return offer(e, [['Show all windows', () => spread(true), !open.size, 'Ctrl+Alt+Tab'], ['Close all windows', () => [...open.keys()].forEach(shut), !open.size], '-', [look.theme === 'dark' ? 'Light' : 'Dark', () => setLook({ theme: look.theme === 'dark' ? 'light' : 'dark' })], ...[['hall', 'Assembly hall'], ['servers', 'Data hall'], ['plain', 'No picture']].filter(([v]) => v !== look.wallpaper).map(([v, n]) => [`Wallpaper: ${n}`, () => setLook({ wallpaper: v })])]);
});

let changes, warned, agentWaits = 0; async function follow() {
  if (!document.hidden && S.company && !document.querySelector('.sheet')) try { const news = await api('/api/desk/changed'), now = JSON.stringify(news); agentWaits = news.agent; if (news.trouble && news.trouble !== warned) toast(news.trouble + ' Open Company data, Backups to try again.', true); warned = news.trouble; if (changes && now !== changes) await refresh(); changes = now; } catch { }
  setTimeout(follow, 2000);
}

/* The desktop */
const TOOLS = Object.fromEntries([
  ['train', 'Train a model', 'Predict a column of your own data, tested on rows it never saw', 'machine learning ml forecast classification regression predict', 'bases', { at: 'train' }],
  ['compare', 'Compare models', 'Score models on questions from your own records', 'evaluation evals benchmark accuracy quality ab test', 'connections', { at: 'compare' }],
  ['models', 'Download models', 'See if a model fits this computer, then download it', 'ollama qwen llama local weights hugging face gguf', 'connections', { at: 'here' }],
  ['choose', 'Choose a model', 'Which model to start with, and the research behind it', 'research recommend papers claude', 'setup'],
  ['query', 'Query data', 'Read-only SQL on the company’s records', 'sql database sqlite export csv', 'data', 'query'],
  ['plan', 'Plan GPUs', 'How many GPUs a model needs, with vLLM, SGLang, Slurm, Kubernetes and Terraform files', 'capacity vram memory kv cache cluster deploy', 'compute', 'plan'],
  ['load', 'Load test', 'Time every token of a running server', 'latency throughput ttft itl p99 benchmark tokens', 'compute', 'test'],
  ['gpus', 'GPU machines', 'The accelerators that are here and on the network', 'nvidia metal nodes hardware fleet', 'compute', 'machines'],
  ['servers', 'Model servers', 'Use your own vLLM, SGLang or Ollama server', 'endpoint openai compatible hosting rented cloud', 'connections', { at: 'servers' }],
  ['api', 'Connect an API', 'Add an API, an MCP server or an OpenAPI file', 'mcp integration tools github rest webhook', 'connections', { at: 'add' }],
  ['access', 'App access', 'Which app may use which tool and model', 'permissions policy security governance', 'connections', { at: 'apps' }],
  ['agent', 'Set up an agent', 'Describe a problem, pick what it may use, and watch it work', 'agentic rag retrieval embedding search automate workflow', 'agents'],
  ['changes', 'Change history', 'Every change to the records, in a log that shows if it was altered', 'audit log hash chain', 'data', 'changes'],
  ['backups', 'Back up and restore', 'Checked copies of the company’s records', 'recovery restore disaster', 'data', 'backups'],
].map(([id, name, about, words, app, at]) => [id, { id, name, about, words, go: () => launch(app, at) }]));
// The desktop holds what people open every day. Start and search have everything.
const DESKTOP = ['overview', 'reports', 'documents', 'assistant', 'health', 'tools', 'connections', 'bases'];
const GROUPS = [
  ['Company', ['overview', 'production', 'customers', 'orders', 'stock', 'invoices']],
  ['Look and ask', ['reports', 'documents', 'assistant', TOOLS.query]],
  ['Build', ['bases', TOOLS.train, 'tools', 'solve', TOOLS.api, TOOLS.agent, 'connections']],
  ['Models', [TOOLS.choose, TOOLS.models, TOOLS.compare, TOOLS.servers]],
  ['Run', ['health', 'traces', TOOLS.load, TOOLS.plan, TOOLS.gpus]],
  ['Protect', ['permissions', TOOLS.access, 'proof', TOOLS.changes, TOOLS.backups]],
  ['System', ['data', 'compute', 'accounts', 'setup']],
];
const entry = id => h('button', { 'data-app': id, onclick: () => launch(id) }, tile(APPS[id]), h('span', {}, APPS[id].name));
function dock() { $('dock').replaceChildren(...[...open.values()].filter(w => w.room === room).map(w => { const front = w.el.classList.contains('front') && !w.el.classList.contains('away'); return h('button', { 'data-app': w.id, title: APPS[w.id].name, 'aria-pressed': String(front), class: front ? 'front' : '', onclick: () => front ? away(w.id) : launch(w.id) }, tile(APPS[w.id]), h('span', {}, APPS[w.id].name)); })); rooms(); if (S.company) localStorage.setItem('windows', JSON.stringify([...open.keys()])); }
function tray() { const mine = S.assistant?.cards.filter(c => c.state === 'waiting').length || 0, n = mine + agentWaits; $('tray').className = n ? 'waiting' : ''; $('tray').hidden = !S.company; $('tray').replaceChildren(h('span', {}, n ? `${n} to approve` : 'No approvals waiting')); $('tray').onclick = () => launch(mine ? 'assistant' : n ? 'agents' : 'permissions'); }
function menu() {
  const box = $('menu'), on = box.hidden; box.hidden = !on; $('start').setAttribute('aria-expanded', on); if (!on) return;
  const grid = h('div', { class: 'groups' }), fits = (x, words) => words.toLowerCase().split(/\s+/).every(w => (typeof x === 'string' ? APPS[x].name : `${x.name} ${x.about} ${x.words}`).toLowerCase().includes(w));
  const fill = words => grid.replaceChildren(...(S.company ? GROUPS : [['', ['setup']]]).map(([name, all]) => [name, name.toLowerCase().includes(words.trim().toLowerCase()) ? all : all.filter(x => fits(x, words.trim()))]).filter(([, all]) => all.length).map(group)), find = h('input', { type: 'search', placeholder: 'Find an app or tool', 'aria-label': 'Find an app or tool', style: 'width:100%', oninput: () => fill(find.value), onkeydown: e => e.key === 'Enter' && grid.querySelector('button')?.click() });
  fill(''); box.replaceChildren(find, grid, h('footer', {}, h('span', { class: 'dim' }, S.company?.name || 'RattleOS'), h('button', { class: 'plain', onclick: () => { menu(); film(); } }, 'Play the film'))); find.focus();
}
function hello() {
  const name = h('input', { required: true, maxLength: 80, autocomplete: 'organization' }), currency = h('select', {}, S.currencies.map(c => h('option', {}, c))), tax = h('input', { inputMode: 'decimal', value: '0' }), role = h('select', {}, Object.entries(ROLES).map(([v, [t]]) => h('option', { value: v }, t))), error = h('p', { class: 'error', role: 'alert' }); let sample = true;
  const go = async e => { e.preventDefault(); const body = { name: name.value, currency: currency.value, tax: tax.value || '0', sample }; try { S = await api('/api/desk/start', body); await setLook({ overview: ROLES[role.value][1] }).catch(() => {}); $('hello').hidden = true; ready(); } catch (x) { error.textContent = x.message; } };
  $('hello').replaceChildren(h('form', { onsubmit: go }, h('h1', {}, 'Welcome. What\'s your company called?'), h('label', {}, 'Company name', name), h('label', {}, 'What will you use it for first?', role), h('div', { class: 'pair' }, h('label', {}, 'Currency', currency), h('label', {}, 'Sales tax, in percent', tax)), error, h('div', { class: 'ends' }, h('button', { class: 'do', type: 'button', onclick: e => { sample = false; e.target.form.requestSubmit(); sample = true; } }, 'Start empty'), h('button', { class: 'do main' }, 'Start with example records')), h('p', { class: 'dim' }, 'Example records are made up, so you can try everything. Your records stay on this computer.'))); $('hello').hidden = false; if ($('film').hidden) name.focus();
}
// Without the key nothing can be shown, so the page says what to do and stays that way.
function locked() {
  if ($('lock')) return; const link = h('input', { required: true, autocomplete: 'off', spellcheck: false, placeholder: 'http://127.0.0.1:…/#…' }), error = h('p', { class: 'error', role: 'alert' });
  const go = e => { e.preventDefault(); const key = link.value.trim().split('#')[1]; if (!key) { error.textContent = 'Paste the whole link, with the part after #.'; return; } localStorage.setItem('token', key); location.reload(); };
  $('hello').replaceChildren(h('form', { id: 'lock', onsubmit: go }, h('h1', {}, 'Open RattleOS with its link'), h('p', {}, 'Each time RattleOS starts, it makes a new private link. Your records are safe. This page is only from an earlier start.'), h('p', {}, 'Open RattleOS.command again, or paste the link from its window here.'), h('label', {}, 'Link', link), error, h('div', { class: 'ends' }, h('button', { class: 'do main' }, 'Open')))); $('hello').hidden = false;
}
// The desktop and Start hold the same groups. A tool opens its own page of an app.
const group = ([name, all]) => h('section', { 'aria-label': name }, h('h3', {}, name), all.map(x => typeof x === 'string' ? entry(x) : tool(x)));
const tool = t => h('button', { title: t.about, 'data-tool': t.id, onclick: t.go }, h('img', { class: 'thing', src: `/art/icons/${t.id}.jpg`, alt: '', draggable: false }), h('span', {}, t.name));
function ready() { if (S.company) { seek(); home(); } $('icons').replaceChildren(...(S.company ? DESKTOP.map(entry) : [])); dock(); tray(); }
function film() {
  const box = $('film'), v = box.querySelector('video'), end = () => { if (box.classList.contains('over')) return; box.classList.add('over'); document.body.classList.remove('opening'); removeEventListener('keydown', end); setTimeout(() => { box.hidden = true; v.pause(); }, 1100); $('hello').querySelector('input')?.focus(); };
  if (calm) return; box.classList.remove('over'); box.hidden = false; document.body.classList.add('opening'); v.onended = v.onerror = end; v.src ||= '/art/film.mp4'; v.currentTime = 0; v.play().catch(end); box.querySelector('button').onclick = end; addEventListener('keydown', end);
}
$('start').onclick = () => { panelShut(); menu(); }; const manual = window.rattleManualOnly === true, cmd = /Mac/.test(navigator.platform) ? '⌘' : 'Ctrl+';
$('quick').onclick = () => { if (!$('panel').hidden) return panelShut(); if (!$('menu').hidden) menu(); $('panel').hidden = false; $('quick').setAttribute('aria-expanded', 'true'); panel(); api('/api/desk/controls').then(s => { system = s; quick(); if (!$('panel').hidden) panel(); }).catch(() => {}); }; $('spread').append(icon('M3 6h8v6H3zM13 6h8v6h-8zM8 15h8v5H8z')); $('spread').onclick = () => spread(!$('windows').classList.contains('spread'));
addEventListener('pointerdown', e => { if (!$('panel').hidden && !e.target.closest('#panel,#quick')) panelShut(); if (!$('menu').hidden && !e.target.closest('#menu,#start')) menu(); }); const KEYS = [['Search, ask or start anything', `${cmd}K`], ['Ask about this window', `${cmd}J`], ['Search in this window', '/'], ['Move between rows, open one', '↑ ↓ Enter'], ['Everything a row can do', 'Right click'], ['Half of the screen', 'Ctrl+Alt+← →'], ['Maximize, minimize', 'Ctrl+Alt+↑ ↓'], ['All windows', 'Ctrl+Alt+Tab'], ['Desktop 1, 2 or 3', 'Ctrl+Alt+1 2 3'], ['Speak', 'Hold the microphone'], ['Run a query, save it', `${cmd}Enter, ${cmd}S`]];
addEventListener('keydown', e => {  // Single keys, only while nobody is typing.
  if (e.ctrlKey || e.metaKey || e.altKey || !S.company || e.target.closest('input,textarea,select,[contenteditable]') || document.querySelector('.sheet')) return; const w = last();
  if (e.key === '/' && w) { const box = w.el.querySelector('input[type=search]'); if (box) { e.preventDefault(); box.focus(); box.select(); } }
  if (e.key === '?') { e.preventDefault(); const host = { el: $('world') }; sheet(host, 'Keyboard', [], async () => {}, 'Done', { show: h('dl', { class: 'keys' }, KEYS.map(([what, key]) => [h('dt', {}, what), h('dd', {}, h('kbd', {}, key))]).flat()) }); }
}); addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); return seekOpen(); } if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'j') { e.preventDefault(); const w = last(); if (w && !manual) w.el.querySelector(':scope>header .ai')?.click(); return; } if (e.ctrlKey && e.altKey) { const w = last(), side = { ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'all' }[e.key]; if (/^Digit[123]$/.test(e.code)) { e.preventDefault(); return enter(+e.code[5]); } if (w && side) { e.preventDefault(); return fill(w.el, side); } if (w && e.key === 'ArrowDown') { e.preventDefault(); return away(w.id); } if (e.key === 'Tab') { e.preventDefault(); return spread(!$('windows').classList.contains('spread')); } }
  if (e.key === 'Escape') { panelShut(); seekShut(); if (!$('menu').hidden) menu(); else spread(false); } });
const tick = () => { const n = new Date(); $('clock').textContent = `${n.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })}  ${n.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })}`; }; tick(); setInterval(tick, 5000);
// How the desktop looks comes from desktop.json, which people can also edit by hand.
let look = { theme: 'dark', density: 'compact', wallpaper: 'hall', overview: ['production', 'dispatch', 'stock', 'stops', 'invoices', 'calls'] };
function wear() { for (const k of ['theme', 'density', 'wallpaper']) document.documentElement.dataset[k] = look[k]; for (const w of open.values()) { const f = w.el.querySelector('iframe'); if (f?.contentDocument) f.contentDocument.documentElement.dataset.theme = look.theme; } }
async function setLook(change) { const { file, error, ...now } = look; look = await api('/api/desk/look', { ...now, ...change }); wear(); if (S.company) for (const w of open.values()) w.update(); if (!$('panel').hidden) panel(); }
if (!sessionStorage.getItem('seen')) { sessionStorage.setItem('seen', '1'); film(); }
Promise.all([refresh(), api('/api/desk/look').then(l => { look = l; if (l.error) toast(l.error, true); }).catch(() => {})]).then(() => { wear(); let was; try { was = JSON.parse(localStorage.getItem('windows')); } catch { was = null; } ready(); if (!S.company) hello(); else for (const id of (Array.isArray(was) ? was : []).filter(id => APPS[id])) launch(id); api('/api/desk/controls').then(s => { system = s; quick(); }).catch(() => {}); }).catch(e => { dock(); toast(e.message, true); });
follow();
