'use strict';
/* Connections: which app may use which API, MCP server and model. The kernel's own answers are shown, not guesses. */
let L; const TOLD = ['assistant', 'production', 'customers', 'orders', 'stock', 'invoices', 'agents'], seers = new Set();
const nameOf = app => APPS[app]?.name || app;
async function links(path, body) { if (body?.days) body = { ...body, days: parseInt(body.days) }; const r = await api('/api/desk/' + (path || 'connections'), body); if (r.connections) { L = r; for (const f of seers) f(); } return r; }
const tried = async work => { try { return await work(); } catch (e) { toast(e.message, true); } };
const PLACE = { '': 'The first that fits', here: 'This computer', mix: 'This computer, then elsewhere', server: 'Our own servers', cloud: 'Claude in the cloud' };
const size = n => n == null ? 'Not known' : n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : `${Math.round(n / 1e6)} MB`;
const stateOf = c => c.checking ? mark('warn', 'Checking…') : ranOut(c) ? mark('bad', 'Key has run out') : c.state === 'failed' ? mark('bad', 'Not working') : Object.values(c.tools).some(t => t.changed) ? mark('bad', 'Changed, look again') : c.state === 'ready' ? mark('ok', 'Working') : mark('warn', 'Not checked yet');
const KEY = (label = 'Key, if it needs one', more) => [['key', label, { type: 'password', ...more }], ['days', 'Use the key for', { choices: ['90 days', '30 days', '180 days', '365 days'] }]];
const ranOut = c => c.until && c.until * 1000 < Date.now(), lasts = c => c.until ? `Its key ${ranOut(c) ? 'ran out on' : 'can be used until'} ${day(new Date(c.until * 1000).toISOString().slice(0, 10))}` : null;
const whereTo = c => c.remote ? 'Can send data to another computer' : 'Stays on this computer';

// Letting an app in is the consent, so the question says what it means before it counts.
function letIn(w, c, app, on) {
  if (!on || !c.remote) return tried(() => links('use', { id: c.id, app, on }));
  return new Promise(done => { const paint = () => { for (const f of seers) f(); done(); }; paint(); sheet(w, `Let ${nameOf(app)} use ${c.name}?`, [], () => links('use', { id: c.id, app, on: true, consent: true }), 'Allow', { show: h('p', {}, `${c.name} doesn’t run here, so ${nameOf(app)} may send it parts of your records. Tools set to Ask still show you each message first.`) }); });
}
function rulePick(app, more) {
  const r = L.apps[app], models = S.assistant.models, pick = h('select', { 'aria-label': `Where ${nameOf(app)} runs its model`, onchange: () => set({ place: pick.value || null }) }, Object.entries(PLACE).map(([v, t]) => h('option', { value: v, disabled: r.private && v && v !== 'here' }, t)));
  const set = change => tried(async () => { const next = { ...L.apps[app], ...change }; if (next.place) { const near = models.filter(m => m.place === 'here'), far = models.filter(m => m.remote && (next.place === 'mix' || m.place === next.place));
    if (next.place === 'here' || next.place === 'mix') next.model = near.some(m => m.id === next.model) ? next.model : near[0]?.id || null; else next.model = far.some(m => m.id === next.model) ? next.model : far[0]?.id || null;
    next.fallback = next.place === 'mix' ? (far.some(m => m.id === next.fallback) ? next.fallback : far[0]?.id || null) : null; if (!next.model || (next.place === 'mix' && !next.fallback)) throw Error(next.place === 'here' ? 'No model on this computer yet. Download one under Models here.' : 'There is no such model yet. Add a server, or sign in to Claude under Accounts.'); } else { next.model = next.fallback = null; }
    if (!next.place || next.place === 'here') next.consent = false; await links('govern', { app, ...next }); }).then(() => { for (const f of seers) f(); });
  pick.value = r.place || ''; if (!more) return pick;
  const of = (key, list) => { const s = h('select', { 'aria-label': 'Model', onchange: () => set({ [key]: s.value }) }, list.map(m => h('option', { value: m.id }, m.label))); s.value = r[key]; return s; };
  const far = r.place && r.place !== 'here';
  return [h('label', {}, 'Its model runs on', pick), r.place && h('label', {}, r.place === 'mix' ? 'First choice' : 'Model', of('model', models.filter(m => m.place === (r.place === 'mix' ? 'here' : r.place)))), r.place === 'mix' && h('label', {}, 'If that doesn’t fit', of('fallback', models.filter(m => m.remote))),
    far && h('label', { class: 'tick' }, h('input', { type: 'checkbox', checked: r.consent, onchange: e => set({ consent: e.target.checked }) }), 'Send the records it needs there without asking each time'),
    h('label', { class: 'tick' }, h('input', { type: 'checkbox', class: 'switch', checked: r.private, onchange: e => tried(() => links('govern', { app, private: e.target.checked, ...(e.target.checked ? { consent: false, ...(far ? { place: null, model: null, fallback: null } : {}) } : {}) })).then(() => { for (const f of seers) f(); }) }), h('span', {}, 'Keep this app’s data on this computer'))];
}
function cell(w, c, app) {
  const said = c.says[app], on = c.apps.includes(app), kept = L.apps[app].private && c.remote;
  return h('input', { type: 'checkbox', checked: on, disabled: kept && !on, 'aria-label': `${nameOf(app)} may use ${c.name}`, title: said === 1 ? 'Rattle allows it' : said === 'private' ? 'Rattle blocks it: this app’s data stays here' : 'Rattle blocks it: not let in', onclick: e => { e.preventDefault(); letIn(w, c, app, !on); } });
}

// Models invent names of packages, and attackers register them. So a person looks a new name up, once.
const vouch = () => { const known = h('input', { type: 'checkbox' }); return { known, show: h('label', { class: 'tick' }, known, 'I looked up who publishes this package') }; };
function connections(w) {
  const nav = h('nav', { 'aria-label': 'Connections' }), side = h('div'), root = h('div', { class: 'split wide' }, nav, side); let at = 'apps', timer, pulls = [], facts, asked = '', earlier, kit, seenKit;
  const go = to => { at = to; side.scrollTop = 0; paint(); if (to === 'compare') tried(async () => { exam = await api('/api/desk/trials'); paint(); watch(); }); if (to === 'here') tried(async () => { pulls = await api('/api/desk/pulls'); paint(); }); if (to === 'kit') tried(async () => { kit = await api('/api/desk/kit', { do: 'view' }); paint(); watch(); }); if (to === 'before') tried(async () => { earlier = await api('/api/desk/earlier-settings'); paint(); }); };
  const item = (id, name, note) => h('button', { 'aria-current': at === id ? 'page' : null, onclick: () => go(id) }, h('span', {}, name), note);
  const remove = body => tried(async () => { const r = await links('disconnect', body); at = 'apps'; paint(); toast(`${r.removed[0]} was removed. You can take that back here for 10 minutes.`); });

  function apps() {
    return [h('div', { class: 'tools' }, h('h1', {}, 'Which app uses what'), h('span', { class: 'gap' }), button('Add a connection', () => go('add'), 'main')),
      h('div', { class: 'body' }, h('table', { class: 'matrix' }, h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, 'App'), h('th', { scope: 'col' }, 'Its model runs on'), h('th', { scope: 'col', class: 'mid' }, 'Data stays here'), L.connections.map(c => h('th', { scope: 'col', class: 'mid' }, h('button', { class: 'see', onclick: () => go(c.id) }, c.name))))),
        h('tbody', {}, TOLD.map(app => h('tr', {}, h('td', { class: 'who' }, tile(APPS[app]), nameOf(app)), h('td', {}, rulePick(app)), h('td', { class: 'mid' }, rulePick(app, true).at(-1).querySelector('input')), L.connections.map(c => h('td', { class: 'mid' }, cell(w, c, app))))))),
        L.connections.length ? h('p', { class: 'intro' }, 'Rattle decides again for every single call. Point at a box to see its answer.') : h('div', { class: 'empty' }, h('h3', {}, 'Nothing is connected yet'), h('p', { class: 'dim' }, 'Connect a tool your company uses, such as GitHub, a folder or your own API. Then tick the apps that may use it.'), button('Add a connection', () => go('add'), 'main')))];
  }
  function one(c) {
    const mode = (name, t) => { const s = h('select', { 'aria-label': `${name} may run`, onchange: () => tried(() => links('use', { id: c.id, tools: { [name]: s.value } })) }, [['ask', 'Ask me first'], ['allow', 'Allow'], ['off', 'Off']].map(([v, l]) => h('option', { value: v }, l))); s.value = t.mode; return s; };
    const tools = Object.entries(c.tools);
    return [h('div', { class: 'tools' }, h('h1', {}, c.name), stateOf(c), h('span', { class: 'gap' }), button('Check again', () => tried(() => links('check', { id: c.id })), ''), button('Edit', () => edit(c), ''), button('Remove', () => remove({ id: c.id }), '')),
      h('div', { class: 'body' }, c.said && h('p', { class: 'note bad' }, c.said), h('p', { class: 'intro' }, [c.target || c.folder, whereTo(c), c.key ? `Key in the ${c.key === 'environment' ? 'environment' : L.keeper || 'key store'}` : null, lasts(c)].filter(Boolean).join('. ') + '.'),
        h('h3', { class: 'part' }, 'Apps that may use it'), h('div', { class: 'ticks' }, TOLD.map(app => h('label', { class: 'tick' }, cell(w, c, app), nameOf(app)))),
        h('h3', { class: 'part' }, `What it can do${tools.length ? `: ${many(tools.length, 'tool')}` : ''}`),
        tools.length ? grid([['Tool', ([n, t]) => [h('b', {}, n), h('small', { class: 'under', title: t.about }, brief(t.about))], 'main'], ['It says', ([, t]) => t.changed ? mark('bad', 'Changed since you looked') : t.reads ? 'Only reads' : 'Can change things', 'hide'], ['May run', ([n, t]) => mode(n, t), 'acts']], tools, null, 'loose') : h('p', { class: 'dim' }, c.checking ? 'Asking it what it offers…' : 'It hasn’t said yet. Check it again.'),
        tools.length > 0 && h('p', { class: 'intro' }, '“Only reads” is the server’s own claim, and nobody has verified it.'))];
  }
  function edit(c) {
    const fields = [['name', 'Name', { value: c.name, required: true, maxLength: 60 }]]; if (c.kind === 'ready' && c.folder) fields.push(['folder', 'Folder', { value: c.folder }]); if (c.kind !== 'ready' || c.target) fields.push(['target', c.kind === 'program' ? 'Command' : 'Address', { value: c.target, required: true }]); if (c.kind !== 'ready' || c.key) fields.push(...KEY(c.key ? 'New key, or leave empty' : undefined)); const l = vouch();
    sheet(w, `Edit ${c.name}`, fields, v => links('connect', { id: c.id, ...v, ...(c.kind === 'program' && v.key ? { variable: c.variable || 'API_KEY' } : {}), checked: l.known.checked }), 'Save', c.kind === 'program' && { show: h('div', { class: 'under' }, l.show) });
  }
  const add = async (values, extra = {}) => { const r = await links('connect', { ...extra, ...values }); at = r.id; paint(); watch(); };
  const NOTE = 'Keys go into this computer’s key store and never into a file. Write env:NAME to read a variable instead.';
  function adding() {
    const ready = r => h('button', { class: 'place', disabled: !!r.missing, onclick: () => r.folder || r.key || r.address ? sheet(w, `Connect ${r.name}`, [...(r.folder ? [['folder', r.folder, { required: true, placeholder: '/Users/you/Documents' }]] : []), ...(r.address ? [['target', r.address, { required: true, placeholder: r.example }]] : []), ...(r.key ? KEY(r.key, { required: true }) : [])], v => add(v, { ready: r.id }), 'Connect', r.key && { show: h('small', {}, NOTE) }) : tried(() => add({}, { ready: r.id })) }, h('span', {}, h('b', {}, r.name), h('small', {}, r.missing ? `Needs ${r.missing}, which isn’t installed` : r.about)));
    const local = () => { const box = h('input', { type: 'checkbox' }); return { box, show: h('div', { class: 'under' }, h('label', { class: 'tick' }, box, 'It works only on this computer and passes nothing on'), h('small', {}, NOTE)) }; };
    const own = [['An MCP server on the network', 'Its address starts with https://', () => { const l = local(); sheet(w, 'Connect an MCP server', [['name', 'Name', { required: true, maxLength: 60 }], ['target', 'Address', { required: true, placeholder: 'https://tools.example.com/mcp' }], ...KEY()], v => add(v, { kind: 'remote', local: l.box.checked }), 'Connect', l); }],
      ['An MCP server as a program', 'A command that starts it on this computer', () => { const l = local(), v2 = vouch(); l.show.prepend(v2.show); sheet(w, 'Connect a program', [['name', 'Name', { required: true, maxLength: 60 }], ['target', 'Command', { required: true, placeholder: 'npx -y some-mcp-server@1.2.3' }], ['variable', 'Variable for its key', { placeholder: 'API_KEY' }], ...KEY()], v => add(v, { kind: 'program', local: l.box.checked, checked: v2.known.checked }), 'Connect', l); }],
      ['An API with an OpenAPI file', 'Its operations are read from the file', () => file.click()],
      ['An API, by hand', 'List only the operations you need', () => { const ops = h('textarea', { rows: 5, required: true, 'aria-label': 'Operations', placeholder: 'GET /parts/{id}\nPOST /orders' }); sheet(w, 'Connect an API', [['name', 'Name', { required: true, maxLength: 60 }], ['target', 'Address', { required: true, placeholder: 'https://erp.example.com/api' }], ...KEY()], v => add(v, { kind: 'api', operations: ops.value.trim().split('\n').map(l => { const [method, ...path] = l.trim().split(/\s+/); return { method, path: path.join(' ') }; }) }), 'Connect', { show: h('div', { class: 'under' }, h('label', {}, 'Operations, one on each line', ops), h('small', {}, NOTE)) }); }],
      ['A model server', 'Such as vLLM or Ollama on rented or own GPUs', () => sheet(w, 'Add a model server', [['name', 'Name', { required: true, maxLength: 60, placeholder: 'Rented GPUs' }], ['url', 'Address', { required: true, placeholder: 'https://gpu.example.com' }], ...KEY()], async v => { await links('serve', v); await refresh(); at = 'servers'; paint(); }, 'Add', { show: h('small', {}, NOTE) })]];
    const file = h('input', { type: 'file', accept: '.json,application/json', hidden: true, onchange: () => tried(async () => { const text = await file.files[0].text(); file.value = ''; const spec = await api('/api/desk/openapi', { text }); const boxes = spec.operations.map(o => h('input', { type: 'checkbox', checked: o.method === 'GET' }));
      sheet(w, 'Connect this API', [['name', 'Name', { required: true, maxLength: 60, value: spec.name || '' }], ['target', 'Address', { required: true, value: /^https?:/.test(spec.base || '') ? spec.base : '' }], ...KEY()], v => add(v, { kind: 'api', operations: spec.operations.filter((o, i) => boxes[i].checked) }), 'Connect', { show: h('div', { class: 'under' }, h('small', {}, 'Operations the AI may see. The ones that change something start unticked.'), h('div', { class: 'pickops' }, spec.operations.map((o, i) => h('label', { class: 'tick' }, boxes[i], h('span', {}, h('code', {}, `${o.method} ${o.path}`), ' ', o.about)))), h('small', {}, NOTE)) }); }) });
    return [h('div', { class: 'tools' }, h('h1', {}, 'Add a connection')), h('div', { class: 'body' }, L.ready.length > 0 && [h('h3', { class: 'part' }, 'Ready to use'), h('div', { class: 'people' }, L.ready.map(ready))], h('h3', { class: 'part' }, 'Your own'), h('div', { class: 'people' }, own.map(([n, t, f]) => h('button', { class: 'place', onclick: f }, h('span', {}, h('b', {}, n), h('small', {}, t))))), file, h('p', { class: 'intro' }, 'A new connection can’t be used until you tick an app for it, and its tools ask you first. The gate checks what goes to a program, but doesn’t confine the program itself, so connect only software you trust. Signing in through a provider’s web page (OAuth) isn’t supported yet.'))];
  }
  function here() {
    const near = S.assistant.models.filter(m => m.place === 'here'), box = h('input', { value: asked, placeholder: 'qwen3.5:9b', 'aria-label': 'Name of a model', oninput: () => { asked = box.value; } });
    const look = () => tried(async () => { facts = null; facts = await api('/api/desk/facts', { name: asked.trim() }); paint(); }), pull = (name, what) => tried(async () => { pulls = await api('/api/desk/pulls', { name, what }); if (what === 'remove') await refresh(); paint(); watch(); });
    const running = pulls.filter(p => !['done', 'cancelled'].includes(p.state)), f = facts, FIT = { yes: ['ok', 'Fits'], tight: ['warn', 'Fits, but tightly'], no: ['bad', 'Doesn’t fit'], unknown: ['warn', 'Can’t tell'] };
    return [h('div', { class: 'tools' }, h('h1', {}, 'Models on this computer')), h('div', { class: 'body' },
      near.length ? grid([['Model', m => m.label, 'main'], ['Name', m => h('code', {}, m.id), 'hide'], ['', m => button('Remove', () => sheet(w, `Remove ${m.label}?`, [], () => pull(m.id, 'remove'), 'Remove', { show: h('p', {}, 'Its file is deleted from this computer. You can download it again later.') })), 'acts']], near) : h('p', { class: 'none' }, h('span', {}, 'No model is here yet. Download one below, or ', h('button', { class: 'see', onclick: () => go('kit') }, 'take one from a stick'), '.')),
      running.map(p => h('div', { class: 'todo' }, h('div', {}, p.name, h('small', {}, p.error || ({ waiting: 'Starting', checking: 'Checking the file' }[p.state] || `${size(p.done)} of ${size(p.total)}${p.bytes_per_second ? `, ${size(p.bytes_per_second)} a second` : ''}${p.seconds_left > 60 ? `, about ${Math.ceil(p.seconds_left / 60)} minutes left` : ''}`)), h('progress', { max: p.total || 1, value: p.done || 0 })), button('Cancel', () => pull(p.name, 'cancel')))),
      h('h3', { class: 'part' }, 'Download another'), h('form', { class: 'get', onsubmit: e => { e.preventDefault(); look(); } }, box, h('button', { class: 'do' }, 'See if it fits'), button('Browse the library', () => visit('https://ollama.com/library'), 'plain')),
      f && [h('div', { class: 'spec boxed' }, [['Download', size(f.bytes)], ['Parameters', f.parameters ? `${(f.parameters / 1e9).toFixed(1)} billion` : 'Not known'], ['Precision', f.precision || 'Not known'], ['Longest text', f.max_context ? `${f.max_context.toLocaleString()} tokens` : 'Not known'], ['Safe here', f.context_safe ? `${f.context_safe.toLocaleString()} tokens` : 'Not known'], ['Speed, estimated', f.speed ? `${f.speed.low} to ${f.speed.high} tokens a second` : 'Not known'], ['Free disk', size(f.disk_free)]].filter(([, v]) => v !== 'Not known').map(([k, v]) => h('span', {}, k + ' ', h('b', {}, v)))),
        h('div', { class: `note ${f.fits === 'no' ? 'bad' : ''}` }, h('span', {}, mark(...FIT[f.fits]), '  ', f.why), f.installed ? 'Already here' : button(`Download ${size(f.bytes)}${f.fits === 'no' ? ' anyway' : ''}`, () => pull(f.name), f.fits === 'no' ? '' : 'main'))],
      h('p', { class: 'intro' }, 'One model can’t be split between this computer and a cloud GPU. Choose “This computer, then elsewhere” for an app to use both, one after the other.'))];
  }
  // A computer that never gets online gets RattleOS, Ollama, models and tools from a stick. A person compares one mark on both.
  const held = next => ({ places: kit?.places, models: kit?.models, tools: kit?.tools, app: kit?.app, ...next });
  function offline() {
    const go = (what, more) => tried(async () => { kit = held(await api('/api/desk/kit', { do: what, ...more })); paint(); watch(); }), now = kit || {}, spots = now.places || [];
    const where = value => h('div', { class: 'under' }, h('input', { name: 'folder', required: true, value: value || '', placeholder: '/Volumes/STICK', 'aria-label': 'Folder of the stick', list: 'sticks' }), h('datalist', { id: 'sticks' }, spots.map(p => h('option', { value: p.path }, `${p.name}, ${size(p.free)} free`))));
    const make = () => { const spot = where(spots[0]?.path), one = (value, on, text, note) => { const box = h('input', { type: 'checkbox', checked: on || null, value }); return [box, h('label', { class: 'tick' }, box, h('span', {}, text, note && h('small', { class: 'under' }, note)))]; };
      const models = now.models.map(m => one(m.name, true, m.name, size(m.size))), app = one('ollama', now.app, 'Ollama, which runs the models', now.app ? 'Copied from this computer' : 'It isn’t in Applications here'), tools = one('tools', false, 'AI tools and the backup program', 'Downloaded once from npm, PyPI, nodejs.org and GitHub, in the versions RattleOS was tested with'); app[0].disabled = !now.app;
      sheet(w, 'Fill a stick', [], () => go('make', { folder: spot.querySelector('input').value.trim(), models: models.filter(([b]) => b.checked).map(([b]) => b.value), app: app[0].checked, tools: tools[0].checked ? now.tools : [] }), 'Fill it', { show: h('div', { class: 'under' }, spot, h('div', { class: 'stack' }, models.map(m => m[1]), app[1], tools[1]), h('small', {}, 'RattleOS itself always goes along. A stick needs the exFAT format, because models are larger than 4 GB.')) }); };
    const open = () => { const spot = where((spots.find(p => p.kit) || spots[0])?.path); sheet(w, 'Take from a stick', [], async () => { seenKit = (await api('/api/desk/kit', { do: 'look', folder: spot.querySelector('input').value.trim() })).seen; paint(); }, 'Look at it', { show: spot }); };
    const accept = () => sheet(w, 'Is this the mark that the other computer showed?', [['mark', 'Type it from your note', { required: true, autocomplete: 'off', placeholder: '0000 0000 0000 0000 0000' }]], v => { const folder = seenKit.folder; seenKit = null; return go('take', { folder, mark: v.mark }); }, 'It is the same, take it');
    const o = now.out, s = seenKit;
    return [h('div', { class: 'tools' }, h('h1', {}, 'Without internet')), h('div', { class: 'body' }, h('p', { class: 'intro' }, 'Everything in RattleOS works offline once a model is here. For a computer that never gets online, fill a stick on this one and take it there.'),
      now.busy ? h('div', { class: 'todo' }, h('div', {}, now.said, h('small', {}, now.total ? `${size(now.done)} of ${size(now.total)}` : 'This can take a few minutes')), h('progress', now.total ? { max: now.total, value: now.done } : {}), button('Stop', () => go('stop'))) : h('p', { class: 'acts' }, button('Fill a stick', make, 'main'), button('Take from a stick', open)),
      now.failed && h('div', { class: 'note bad' }, now.said),
      !now.busy && o?.mark && h('div', { class: 'note' }, h('span', {}, 'The stick is ready. Write this mark down and take the note along, apart from the stick: ', h('b', { class: 'mark' }, o.mark))),
      !now.busy && now.what === 'take' && o && h('div', { class: 'note' }, h('span', {}, [o.models.length ? `${many(o.models.length, 'model')} arrived: ${o.models.join(', ')}.` : 'There was no model in it.', o.tools.length ? `${many(o.tools.length, 'tool')} can now be connected.` : '', o.ollama].filter(Boolean).join(' '))),
      s && !now.busy && [h('h3', { class: 'part' }, 'On this stick'), h('div', { class: 'spec boxed' }, [['Made', day(s.made)], ['Size', size(s.size)], ['Models', s.models.join(', ') || 'None'], ['Ollama', s.ollama || 'Not in it'], ['Tools', s.tools.length || 'None']].map(([k, v]) => h('span', {}, k + ' ', h('b', {}, v)))), !s.fits && h('div', { class: 'note' }, 'It was made on another kind of computer, so only its models can be used here.'), h('p', { class: 'acts' }, button('Compare the mark', accept, 'main'))],
      h('p', { class: 'intro' }, 'Every file is checked while it is copied. If anything on the stick was changed on the way, its mark is another one and nothing is taken.'))];
  }
  let exam; const picked = new Set(), sure = h('input', { type: 'checkbox' }), times = h('select', { 'aria-label': 'Times each' }, [[1, 'Once each'], [3, 'Three times each'], [5, 'Five times each']].map(([v, t]) => h('option', { value: v }, t)));
  const PART = { stock: 'Stock', customers: 'Customers', invoices: 'Invoices', orders: 'Orders', production: 'Production', safety: 'Says when it can’t know' }, part = p => `${p.passed} of ${p.cases}`, secs = ms => ms == null ? '' : ms < 10000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms / 1000)} s`, called = id => S.assistant.models.find(m => m.id === id)?.label || id;
  const try2 = body => tried(async () => { exam = await api('/api/desk/trials', body); paint(); watch(); });
  function compare() {
    const all = S.assistant.models, far = all.some(m => m.remote && picked.has(m.id)), r = exam?.report, p = exam?.progress, live = exam?.running, tags = r ? [...new Set(Object.values(r.models).flatMap(m => Object.keys(m.by_tag)))] : [];
    const tick = m => { const box = h('input', { type: 'checkbox', disabled: live, checked: picked.has(m.id) || null, onchange: () => { box.checked ? picked.add(m.id) : picked.delete(m.id); paint(); } }); return h('label', { class: 'tick' }, box, m.label, h('small', {}, m.place === 'here' ? 'this computer' : m.cloud ? 'Anthropic' : 'own server')); };
    return [h('div', { class: 'tools' }, h('h1', {}, 'Compare models'), h('span', { class: 'gap' }), live ? button('Stop', () => try2({ stop: true }), '') : button('Start', () => try2({ models: [...picked], repeats: +times.value, consent: sure.checked }), 'main')), h('div', { class: 'body' },
      h('p', { class: 'intro' }, 'Each model answers questions about your own records, and the records hold the right answers. It can only read. Choose two or more, the one you use now first.'), h('div', { class: 'ticks' }, all.map(tick)), h('div', { class: 'ticks' }, times, far && h('label', { class: 'tick' }, sure, 'Send the records these questions need to the models elsewhere. This can cost money.')),
      exam?.error && h('div', { class: 'note bad' }, exam.error), live && h('div', { class: 'todo' }, h('div', {}, 'Asking', h('small', {}, `${p.done} of ${p.total} answers`)), h('progress', { max: p.total, value: p.done })),
      r && [h('h3', { class: 'part' }, r.complete ? 'Result' : 'Result so far. It was stopped early'), h('p', { class: 'acts' }, h('label', {}, 'A wrong answer costs ', h('select', { disabled: live, onchange: e => try2({ cost: +e.target.value }) }, [[0, 'nothing extra'], [1, 'as much as a right one brings'], [3, '3 times that'], [9, '9 times that']].map(([v, t]) => h('option', { value: v, selected: r.cost === v || null }, t))))), h('div', { class: 'wide' }, grid([['Model', ([n]) => called(n), 'main'], ['Right', ([, m]) => `${m.passed} of ${m.cases}`, 'num'], ['Likely between', ([, m]) => `${Math.round(m.lower * 100)} and ${Math.round(m.upper * 100)}%`, 'num hide'], ['Typical wait', ([, m]) => secs(m.median_ms), 'num'], ...tags.map(t => [PART[t] || t, ([, m]) => m.by_tag[t] ? part(m.by_tag[t]) : '', 'num hide'])], Object.entries(r.models))),
        ...r.comparisons.map(c => h('div', { class: 'note' }, h('span', {}, h('b', {}, `${called(c.after)} against ${called(c.before)}: `), `${c.verdict}${c.needed && c.gap ? `, about ${c.needed.toLocaleString()} questions would show this gap if it is real` : ''}. ${r.cost ? `It scored more on ${many(c.wins, 'question')} and less on ${c.losses}.` : `It got ${c.wins} right that the other missed, and missed ${c.losses} that the other got.`}`))), h('p', { class: 'intro' }, `“Likely between” is a 95% range. To be sure of a difference of 10 points takes up to ${r.cases_for_10_points} questions, so read a small lead as a hint. “I don’t know” costs nothing. With several models at once, one can look good by luck, so each needs more to count as better. For your own questions, use ./rattleos evals run --suite.`)],
      !r && !live && exam && h('p', { class: 'none' }, 'No comparison yet.'))];
  }
  function servers() { return [h('div', { class: 'tools' }, h('h1', {}, 'Model servers'), h('span', { class: 'gap' }), button('Add a model server', () => go('add'), 'main')), h('div', { class: 'body' }, L.servers.length ? grid([['Server', s => [s.name, h('small', { class: ranOut(s) ? 'bad' : '' }, [s.url, lasts(s)].filter(Boolean).join('. '))], 'main'], ['Models', s => (s.models || []).join(', '), 'hide'], ['', s => button('Remove', () => remove({ server: s.id })), 'acts']], L.servers) : h('p', { class: 'none' }, 'No server yet. Add one that runs on your own or rented GPUs, such as vLLM.'))]; }
  function before() { return [h('div', { class: 'tools' }, h('h1', {}, 'Earlier settings')), h('div', { class: 'body' }, h('p', { class: 'intro' }, 'Every change keeps a copy of the settings before it, without keys. Going back also brings back which app could use what.'), !earlier ? h('p', { class: 'none' }, 'Loading…') : earlier.length ? grid([['Until', v => new Date(v.when).toLocaleString(), 'main'], ['Connections', v => v.connections.map(c => `${c.name}${c.apps.length ? ` (${c.apps.map(nameOf).join(', ')})` : ''}`).join('; ') || 'None'], ['', v => button('Go back', () => tried(async () => { await links('earlier-settings', { version: v.id }); go('apps'); toast('Those settings are back.'); })), 'acts']], earlier) : h('p', { class: 'none' }, 'Nothing has changed yet.'))]; }

  function paint() {
    if (!L) return side.replaceChildren(h('p', { class: 'none' }, 'Loading…')); if (side.querySelector(':focus')?.matches('input:not([type=checkbox]),textarea')) return;
    const found = L.connections.find(c => c.id === at), y = side.querySelector('.body')?.scrollTop, near = S.assistant.models.filter(m => m.place === 'here').length; if (!found && !['apps', 'add', 'here', 'kit', 'servers', 'compare', 'before'].includes(at)) at = 'apps';
    nav.replaceChildren(item('apps', 'Which app uses what'), h('h3', {}, 'APIs and MCP servers'), ...L.connections.map(c => item(c.id, c.name, h('i', { class: c.checking || c.state === 'new' ? 'dim' : c.state === 'failed' || Object.values(c.tools).some(t => t.changed) ? 'bad' : 'ok', title: stateOf(c).textContent }, c.checking ? '…' : c.state === 'failed' ? 'Failed' : Object.keys(c.tools).length))), item('add', 'Add…'), h('h3', {}, 'Models'), item('here', 'On this computer', h('small', {}, near)), item('kit', 'Without internet'), item('servers', 'Our own servers', h('small', {}, L.servers.length)), item('compare', 'Compare models'), h('h3', {}, 'History'), item('before', 'Earlier settings'));
    const said = [L.error && h('div', { class: 'note bad' }, L.error, button('Earlier settings', () => go('before'))), L.removed.length > 0 && h('div', { class: 'note' }, `${L.removed[0]} was removed.`, button('Undo', () => tried(() => links('undo', {}))))].filter(Boolean);
    side.replaceChildren(...said, ...(found ? one(found) : { apps, add: adding, here, kit: offline, servers, compare, before }[at]())); const b = side.querySelector('.body'); if (b && y) b.scrollTop = y;
  }
  async function watch() { clearTimeout(timer); if (!open.has('connections')) return; if (at === 'compare' && exam?.running) { await tried(async () => { exam = await api('/api/desk/trials'); paint(); }); timer = setTimeout(watch, 1000); return; } if (at === 'kit' && kit?.busy) { await tried(async () => { kit = held(await api('/api/desk/kit', { do: 'state' })); if (!kit.busy) await refresh(); paint(); }); timer = setTimeout(watch, 1000); return; } const live = pulls.some(p => ['waiting', 'downloading', 'checking'].includes(p.state)); if (L?.connections.some(c => c.checking) || live) { if (at === 'here') await tried(async () => { pulls = await api('/api/desk/pulls'); if (!pulls.some(p => ['waiting', 'downloading', 'checking'].includes(p.state))) await refresh(); }); await tried(() => links()); timer = setTimeout(watch, 1000); } }
  seers.add(paint); w.closed = () => { seers.delete(paint); clearTimeout(timer); };
  tried(() => links()).then(watch); return { show: root, update: () => { if (L) paint(); }, go: to => { if (to.at) go(to.at); } };
}

/* The panel beside a window: a question about what it shows, and which model and connections may answer */
// What a window shows right now, as text. Passwords and keys are left out.
function onscreen(w) {
  const root = w.el.querySelector('.parts'), frame = w.el.getBoundingClientRect(), out = [], walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT); let block;
  const seen = e => { const r = e.getBoundingClientRect(); return r.width && r.height && r.bottom > frame.top && r.top < frame.bottom && r.right > frame.left && r.left < frame.right && getComputedStyle(e).visibility !== 'hidden'; };
  const add = (text, home) => { text = text.replace(/\s+/g, ' ').trim(); if (!text) return; const row = home.closest('tr') || home.closest('p,li,h1,h2,h3,button,label,pre,dl,summary,div'); out.push((!out.length ? '' : row !== block ? '\n' : home.closest('tr') ? ' | ' : ' ') + text); block = row; };
  while (walk.nextNode()) {
    const n = walk.currentNode, e = n.nodeType === 3 ? n.parentElement : n; if (e.closest('[data-secret],script,style,option') || !seen(e)) continue;
    if (n.nodeType === 3) add(n.data, e);
    else if (e.matches('select')) add(`[${[...e.selectedOptions].map(o => o.text).join(', ')}]`, e);
    else if (e.matches('textarea,input:not([type=password],[type=checkbox],[type=radio],[type=file])')) add(e.value && `[${e.value}]`, e);
    else if (e.matches('input[type=checkbox],input[type=radio]')) add(e.checked ? '[on]' : '[off]', e);
    if (out.length > 4000) break;
  }
  const picked = getSelection(), inside = picked.rangeCount && root.contains(picked.anchorNode) && root.contains(picked.focusNode)
    && ![...root.querySelectorAll('[data-secret]')].some(el => picked.getRangeAt(0).intersectsNode(el));
  return { window: w.id, name: APPS[w.id].name, text: out.join('').replace(/\bros_[0-9a-f]{20,}/g, '(key)').slice(0, 11000), picked: inside ? String(picked).replace(/\bros_[0-9a-f]{20,}/g, '(key)').slice(0, 4000) : '' };
}
function beside(w) {
  const old = w.el.querySelector('aside'); if (old) { const other = old.classList.contains('kernel'); old.remove(); w.el.classList.remove('sided'); seers.delete(w.side); verdicts.delete(w.kernel); if (!other) return; }
  const app = TOLD.includes(w.id) ? w.id : 'assistant', own = app === w.id, name = APPS[w.id].name;
  const box = h('aside', { 'aria-label': `AI in ${name}` }), ask = h('textarea', { rows: 2, placeholder: `Ask about ${name}`, 'aria-label': 'Your question', maxLength: 4000, onkeydown: e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } } }), agree = h('input', { type: 'checkbox' }), show = h('input', { type: 'checkbox', checked: true }); let timer, seen = 0, touched = false; show.onchange = () => { touched = true; };
  const send = async () => { const text = ask.value.trim(); if (!text || S.assistant.busy) return; await tried(async () => { S.assistant = await api('/api/desk/ask', { text, app, window: w.id, screen: show.checked ? onscreen(w) : null, consent: agree.checked }); ask.value = ''; paint(); said.scrollTop = said.scrollHeight; watch(); }); };
  async function watch() { clearTimeout(timer); if (!w.el.contains(box)) return; await tried(async () => { S.assistant = await api('/api/desk/assistant'); }); paint(); tray(); if (S.assistant.busy) timer = setTimeout(watch, 700); else if (seen !== S.assistant.chat.length) { seen = S.assistant.chat.length; refresh(); } }
  const said = h('div', { class: 'heard', 'aria-live': 'polite' }), rule = h('details', { class: 'rules' }), sends = h('div', { class: 'more' });
  function paint() {
    if (!L || box.contains(document.activeElement) && document.activeElement.matches('select')) return; const r = L.apps[app], mine = L.connections.filter(c => c.says[app] === 1), first = S.assistant.models.find(m => !(m.remote && r.private)), kept = !S.assistant.open.includes(w.id), far = !r.private && (r.place ? r.place !== 'here' : first?.remote && !(kept && (show.checked || !touched) && S.assistant.models.some(m => !m.remote)));
    // A model elsewhere is shown the window only once a person ticks it.
    if (!touched) show.checked = !far;
    rule.replaceChildren(h('summary', {}, own ? 'Model and connections' : 'Model and connections, as in Assistant'), ...rulePick(app, true).filter(Boolean), ...L.connections.map(c => h('label', { class: 'tick' }, cell(w, c, app), h('span', {}, c.name), c.state === 'failed' && mark('bad', 'Not working'))), h('button', { class: 'plain', onclick: () => launch('connections', { at: L.connections.length ? 'apps' : 'add' }) }, L.connections.length ? 'Manage connections' : 'Add a connection'));
    sends.replaceChildren(...[h('label', { class: 'tick' }, show, 'Show it this window'), show.checked && h('button', { class: 'plain', type: 'button', onclick: () => sheet(w, 'What it is shown', [], async () => {}, 'Done', { show: h('pre', { class: 'seen' }, (s => s.text + (s.picked ? `\n\nSelected:\n${s.picked}` : ''))(onscreen(w))) }) }, 'What it sees'), kept && far && show.checked && h('span', {}, 'This window can hold private data, so it needs a model on this computer.'), ...(far && !r.consent && S.assistant.models.some(m => m.remote) ? [h('label', { class: 'tick' }, agree, 'Send it to the model elsewhere')] : [])].filter(Boolean));
    const turns = S.assistant.chat.filter(t => (t.window || t.app) === w.id).slice(-8), waiting = S.assistant.cards.filter(c => c.state === 'waiting').length, low = said.scrollHeight - said.scrollTop - said.clientHeight < 60;
    said.replaceChildren(...(turns.length ? turns.map(t => h('div', { class: `said ${t.who} ${t.failed ? 'error' : ''}` }, t.steps?.length ? h('div', { class: 'steps' }, t.steps.map(s => h('span', {}, s.label))) : '', t.text || mark('warn', 'Working…'), t.model && t.text ? h('small', { class: 'under dim' }, `${t.model}${t.saw ? ', which saw this window' : ''}`) : '')) : [h('p', { class: 'dim' }, show.checked ? 'It sees what this window shows. Select something first to ask about just that.' : 'It doesn’t see this window until you tick the box below.')]), waiting ? h('button', { class: 'plain', onclick: () => launch('assistant') }, `${waiting} to approve`) : ''); if (low) said.scrollTop = said.scrollHeight;
  }
  show.addEventListener('change', paint); w.side = paint; seers.add(paint); box.append(rule, said, h('form', { class: 'ask', onsubmit: e => { e.preventDefault(); send(); } }, ask, h('button', { class: 'do main', disabled: manual }, 'Ask'), sends)); w.el.append(box); w.el.classList.add('sided'); paint(); tried(() => links()); watch(); ask.focus({ preventScroll: true });
}

// What a server says about its tool, without its instructions to a model. The whole text is in the title.
const brief = text => { const plain = String(text || '').split(/\s#+\s|\s- |\n/)[0].replace(/[*`]/g, ''), first = plain.match(/^.{20,}?[.!?](?=\s|$)/)?.[0] || plain; return first.length > 200 ? first.slice(0, 200).replace(/\s\S*$/, '') + '…' : first; };

/* One switch for all AI */
async function halt(on) { await tried(async () => { S.assistant = await api('/api/desk/halt', { on }); await refresh(); toast(on ? 'All AI is stopped. Nothing it asks for gets through.' : 'AI can work again.'); }); }
APPS.connections = { name: 'Connections', size: [1120, 720], icon: '', make: connections };

// The native shell keeps grants read-only and makes no requests to tool servers.
function connectionReport() {
  const body = h('div', { class: 'body', 'aria-live': 'polite' });
  let pending = false;
  async function read() {
    if (pending) return;
    pending = true;
    try {
      const data = await api('/api/desk/connections');
      const rows = Object.entries(data.apps).map(([app, rule]) => {
        const cells = data.connections.map(c => {
          const answer = c.says[app];
          return h('td', {}, mark(answer === 1 ? 'ok' : 'warn',
            answer === 1 ? 'Allowed' : answer === 'private' ? 'Private' : 'Denied'));
        });
        return h('tr', {}, h('td', { class: 'who' }, nameOf(app)),
          h('td', {}, rule.private ? 'Local only' : 'Policy applies'),
          h('td', {}, PLACE[rule.place || ''] || 'Unassigned'), ...cells);
      });
      body.replaceChildren(h('h1', {}, 'Connections'),
        h('p', { class: 'intro' }, 'Rattle checks app ownership and data release separately. Each tool still needs its own permission. Models are off in this window.'),
        ...(data.error ? [h('p', { class: 'error' }, data.error)] : []),
        h('table', { class: 'matrix' },
          h('thead', {}, h('tr', {}, ['App', 'Data', 'Configured placement', ...data.connections.map(c => c.name)].map(label => h('th', {scope:'col'}, label)))),
          h('tbody', {}, rows)),
        h('p', {class:'dim'}, data.connections.length ? 'Read-only policy snapshot' : 'No company connections configured.'),
        button('Refresh decisions', read));
    } catch (e) {
      body.replaceChildren(h('p', {class:'error'}, e.message), button('Retry', read));
    } finally { pending = false; }
  }
  return {show: body, update: read};
}
if (manual) APPS.connections.make = connectionReport;
