'use strict';
/* Workflows: steps joined by lines. Everything is checked while it is drawn, a person starts each run, and changes wait for a yes. */
const askFlows = (what, body = {}) => api('/api/desk/flows', { do: what, ...body });
const STEP = {
  ask: ['Ask the AI', 'Read, write, sort or pull facts out of text', 'assistant'], tool: ['Company or connection', 'Look something up, or change it after a yes', 'connections'], search: ['Search documents', 'Find the passages that answer something', 'documents'],
  check: ['Yes or no', 'Go one way or the other', 'proof'], sum: ['Work something out', 'Exact sums, dates and text, without AI', 'compute'], person: ['Ask a person', 'Wait for a decision', 'permissions'],
  rows: ['Find rows', 'Read a table of your databases', 'bases'], add: ['Add a row', 'Waits for a yes', 'bases'], change: ['Change a row', 'Waits for a yes', 'bases'], page: ['Read a web page', 'Only from sites that you name', 'servers'],
};
const PICTURE = [[/invoice|paid/, 'invoices'], [/stop|machine|work_order|output/, 'production'], [/customer/, 'customers'], [/product|stock|reorder/, 'stock'], [/order/, 'orders'], [/summary/, 'overview']];
const KIND = { text: 'Text', number: 'Number', yes_no: 'Yes or no', date: 'Date', choice: 'One of', list: 'List' };
const NODE = [260, 64], STRIDE = [292, 116];
let flowNow = null, flowGiven = {};

function flows(w) {
  let data, flow, run, said = { wrong: [] }, at = null, timer, checking, undo = [], redo = [], view = { x: 0, y: 0, k: 1 }, asked, consent = false, model, documents, talked = '', open_ = false, from = [], dropped, wanted;
  const root = h('div', { style: 'display:contents' }), lines = document.createElementNS(SVG, 'svg'), space = h('div', { class: 'space' }), board = h('div', { class: 'board', tabIndex: 0, 'aria-label': 'The steps. Drag the background to move it' }, space), side = h('div', { class: 'flowside' }), bar = h('div', { class: 'flowbar' });
  lines.setAttribute('class', 'wires'); space.append(lines);
  const size = new ResizeObserver(() => flow && fit()); size.observe(board);
  w.closed = () => { size.disconnect(); clearTimeout(timer); clearTimeout(checking); };
  const step = id => flow.steps.find(s => s.id === id), busy = () => run?.busy;
  const keepIt = () => { flowNow = flow; try { localStorage.setItem('flow', JSON.stringify(flow)); } catch { /* A full store only means that a reload starts anew. */ } };

  /* What may be read by a step: what it starts with, and every step on a way that leads to it. */
  function before(id, seen = new Set()) { for (const a of step(id)?.after || []) if (!seen.has(a.step) && step(a.step)) { seen.add(a.step); before(a.step, seen); } return seen; }
  const GIVES = { search: ['text', 'count'], rows: ['rows', 'count', 'first'], check: ['yes'], person: ['yes', 'note'], add: ['text'], change: ['text'], page: ['text'] };
  function gives(s) { if (s.each) return ['items', 'count']; if (['ask', 'sum'].includes(s.kind)) return (s.fields || []).map(f => f.name); if (GIVES[s.kind]) return GIVES[s.kind]; const out = run?.steps[s.id]?.out; return out && typeof out === 'object' ? Object.keys(out) : ['items', 'count']; }
  function values(id, each) {
    const out = (flow.input || []).map(f => [`input.${f.name}`, f.label || f.name]); const near = before(id);
    for (const s of flow.steps) if (near.has(s.id)) for (const g of gives(s)) out.push([`${s.id}.${g}`, `${s.name}: ${g.replace(/_/g, ' ')}`]);
    if (each) { const from = each.split('.'), src = step(from[0]), cols = src?.fields?.find(f => f.name === from[1])?.columns, seen = run?.steps[from[0]]?.out?.[from[1]]?.[0]; const names = cols ? cols.map(c => c.name) : seen && typeof seen === 'object' ? Object.keys(seen) : []; out.unshift(['item', 'The item'], ...names.map(n => [`item.${n}`, `The item: ${n.replace(/_/g, ' ')}`])); }
    return out;
  }

  /* Changing it. Every change can be taken back. */
  function edit(go, again = true) { undo.push(JSON.stringify(flow)); if (undo.length > 100) undo.shift(); redo = []; go(); changed(); if (again) paint(); }
  function changed() { keepIt(); clearTimeout(checking); checking = setTimeout(async () => { try { said = await askFlows('check', { flow }); } catch (e) { said = { wrong: [{ step: '', says: e.message }] }; } if (w.el.isConnected) { bars(); draw(); warn(); } }, 250); }
  function back(from, to) { if (!from.length || busy()) return; to.push(JSON.stringify(flow)); flow = JSON.parse(from.pop()); at = null; if (!step(at)) at = null; changed(); paint(); }
  function fresh(kind, name) { const taken = new Set(flow.steps.map(s => s.id)); let id = (name || STEP[kind][0]).toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^[^a-z]+|_$/g, '').slice(0, 20) || 'step', n = 1; const base = id; while (taken.has(id) || ['item', 'input'].includes(id)) id = `${base}_${++n}`; return id; }
  function add(kind, from, when) {
    edit(() => {
      const s = { id: fresh(kind), name: STEP[kind][0], kind, after: from ? [{ step: from, ...(when && { when }) }] : [], with: {} };
      if (kind === 'ask') s.fields = [{ name: 'text', kind: 'text' }]; if (kind === 'sum') s.fields = [{ name: 'total', kind: 'number', sum: '' }]; if (kind === 'check') s.sum = '';
      if (['rows', 'add', 'change'].includes(kind)) { const b = data.bases.find(b => b.tables.length); s.base = b?.id; s.with.table = b?.tables[0].name; }
      const p = from && step(from); s.x = p ? p.x + (when === 'no' ? STRIDE[0] : 0) : 0; s.y = p ? p.y + STRIDE[1] : 0; while (flow.steps.some(o => Math.abs(o.x - s.x) < NODE[0] && Math.abs(o.y - s.y) < NODE[1])) s.x += STRIDE[0];
      flow.steps.push(s); at = s.id;
    }); show(at);
  }
  const remove = id => edit(() => { const gone = step(id); flow.steps = flow.steps.filter(s => s.id !== id); for (const s of flow.steps) if (s.after.some(a => a.step === id)) s.after = [...s.after.filter(a => a.step !== id), ...gone.after.filter(g => !s.after.some(a => a.step === g.step))]; at = null; });
  const join = (from, to, when) => { if (from === to || step(to).after.some(a => a.step === from && a.when === when)) return; if (before(from).has(to)) return toast('That would go in a circle.', true); edit(() => step(to).after.push({ step: from, ...(when && { when }) })); };
  const branches = s => ['check', 'person'].includes(s.kind);

  /* Places: each step stands under what it waits for. */
  function tidy() {
    const rank = {}, far = (s, deep = 0) => rank[s.id] ??= deep > 60 ? 0 : Math.max(-1, ...s.after.map(a => step(a.step)).filter(Boolean).map(p => far(p, deep + 1))) + 1; flow.steps.forEach(s => far(s));
    const rows = []; for (const s of flow.steps) (rows[rank[s.id]] ||= []).push(s);
    rows.forEach((all, i) => { const mid = s => { const p = s.after.map(a => step(a.step)).filter(p => p && rank[p.id] < i); return p.length ? p.reduce((n, p) => n + p.x, 0) / p.length + (s.after[0].when === 'no' ? 1 : 0) : 0; }; all.sort((a, b) => mid(a) - mid(b)); const c = all.reduce((n, s) => n + mid(s), 0) / all.length; all.forEach((s, j) => { s.y = i * STRIDE[1]; s.x = Math.round(c + (j - (all.length - 1) / 2) * STRIDE[0]); }); });
  }
  function fit() { if (!flow.steps.length || !board.clientWidth) return; const xs = flow.steps.map(s => s.x), ys = flow.steps.map(s => s.y), l = Math.min(...xs), t = Math.min(...ys), ww = Math.max(...xs) - l + NODE[0], hh = Math.max(...ys) - t + NODE[1]; view.k = Math.max(.45, Math.min(1, (board.clientWidth - 56) / ww, (board.clientHeight - 56) / hh)); view.x = Math.max(28, (board.clientWidth - ww * view.k) / 2) - l * view.k; view.y = Math.max(28, Math.min(72, (board.clientHeight - hh * view.k) / 2)) - t * view.k; pan(); }
  function pan() { space.style.transform = `translate(${view.x}px,${view.y}px) scale(${view.k})`; }
  function show(id) { const s = step(id); if (!s) return; const x = s.x * view.k + view.x, y = s.y * view.k + view.y; if (x < 0 || x + NODE[0] * view.k > board.clientWidth) view.x += board.clientWidth / 2 - x - NODE[0] / 2; if (y < 0 || y + NODE[1] * view.k > board.clientHeight) view.y += board.clientHeight / 2 - y; pan(); }
  function zoom(by, x = board.clientWidth / 2, y = board.clientHeight / 2) { const k = Math.max(.3, Math.min(1.6, view.k * by)); view.x = x - (x - view.x) * k / view.k; view.y = y - (y - view.y) * k / view.k; view.k = k; pan(); }
  board.addEventListener('wheel', e => { e.preventDefault(); const b = board.getBoundingClientRect(); if (e.ctrlKey || e.metaKey) zoom(Math.exp(-e.deltaY / 200), e.clientX - b.left, e.clientY - b.top); else { view.x -= e.deltaX; view.y -= e.deltaY; pan(); } }, { passive: false });
  // A press moves with the pointer. A press that doesn't move is a click.
  function follow(e, move, end) { let far = false; const x = e.clientX, y = e.clientY, id = e.pointerId; const go = m => { if (m.pointerId !== id) return; if (!far && Math.hypot(m.clientX - x, m.clientY - y) < 4) return; far = true; move(m.clientX - x, m.clientY - y, m); }, up = m => { if (m.pointerId !== id) return; removeEventListener('pointermove', go); removeEventListener('pointerup', up); removeEventListener('pointercancel', up); end(far, m); }; addEventListener('pointermove', go); addEventListener('pointerup', up); addEventListener('pointercancel', up); }
  board.addEventListener('pointerdown', e => { if (e.button || e.target.closest('.node,button')) return; const { x, y } = view; follow(e, (dx, dy) => { view.x = x + dx; view.y = y + dy; pan(); }, far => { if (!far && at) { at = null; draw(); aside(); } }); });
  board.addEventListener('keydown', e => { if (busy()) return; if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'z') { e.preventDefault(); e.shiftKey ? back(redo, undo) : back(undo, redo); } else if (['Delete', 'Backspace'].includes(e.key) && at) { e.preventDefault(); remove(at); board.focus(); } });

  /* Drawing it */
  const picture = s => `/art/icons/${s.kind === 'tool' ? (s.tool?.startsWith('business__') ? PICTURE.find(([like]) => like.test(s.tool))?.[1] : null) || 'connections' : STEP[s.kind]?.[2] || 'tools'}.webp`;
  const about = s => s.kind === 'tool' ? data.tools.find(t => t.id === s.tool)?.label || 'Pick what it uses' : s.kind === 'check' ? s.sum || 'Say what to check' : s.kind === 'ask' ? `AI gives ${(s.fields || []).map(f => f.name.replace(/_/g, ' ')).join(', ')}` : s.kind === 'sum' ? 'Exact, without AI' : ['rows', 'add', 'change'].includes(s.kind) ? s.with?.table || 'Pick a table' : STEP[s.kind]?.[0];
  const took = s => s.kept ? 'Kept' : s.seconds >= 1 ? `${Math.round(s.seconds)} s` : 'Done';
  function state(s) { const r = run?.steps[s.id]; if (r) return { running: ['warn', r.of ? `${r.item} of ${r.of}` : 'Working'], waiting: ['warn', 'Waits for you'], done: ['ok', took(r)], failed: ['bad', 'Failed'], skipped: ['', 'Not needed'] }[r.state]; return said.wrong.some(x => x.step === s.id) ? ['bad', 'To fix'] : null; }
  function draw() {
    space.querySelectorAll('.node').forEach(n => n.remove()); lines.replaceChildren(); const put = (tag, props) => { const e = document.createElementNS(SVG, tag); for (const k in props) e.setAttribute(k, props[k]); lines.append(e); return e; };
    for (const s of flow.steps) for (const [i, a] of s.after.entries()) {
      const p = step(a.step); if (!p) continue; const x1 = p.x + (a.when === 'no' ? 195 : a.when === 'yes' ? 65 : 130), y1 = p.y + NODE[1], x2 = s.x + 130, y2 = s.y, bend = Math.max(26, Math.abs(y2 - y1) / 2), d = `M${x1} ${y1}C${x1} ${y1 + bend} ${x2} ${y2 - bend} ${x2} ${y2}`;
      const r = run?.steps, went = r?.[s.id] && r[s.id].state !== 'skipped' && r[p.id]?.state === 'done' && (!a.when || r[p.id].out?.yes === (a.when === 'yes')); put('path', { d, class: went ? 'went' : r?.[s.id]?.state === 'skipped' ? 'dull' : '' });
      const hit = put('path', { d, class: 'hit' }); const t = document.createElementNS(SVG, 'title'); t.textContent = 'Click to take this line away'; hit.append(t); hit.addEventListener('click', () => busy() || edit(() => s.after.splice(i, 1)));
      if (a.when) { const l = put('text', { x: x1 + 14, y: y1 + 16 }); l.textContent = a.when === 'yes' ? 'Yes' : 'No'; }
    }
    for (const s of flow.steps) {
      const st = state(s), port = (when, x) => h('button', { class: 'port', style: `left:${x}px`, title: `${when ? (when === 'yes' ? 'After a yes: a' : 'After a no: a') : 'A'}dd a step, or drag to another one`, 'aria-label': `Add a step after ${s.name}${when ? `, when ${when}` : ''}`, onclick: e => { if (e.detail === 0) more(e, s.id, when); }, onpointerdown: e => { e.stopPropagation(); if (busy()) return; const wire = put('path', { class: 'new' }), x1 = s.x + x, y1 = s.y + NODE[1], b = board.getBoundingClientRect();
        follow(e, (dx, dy, m) => { wire.setAttribute('d', `M${x1} ${y1}L${(m.clientX - b.left - view.x) / view.k} ${(m.clientY - b.top - view.y) / view.k}`); }, (far, m) => { wire.remove(); if (!far) return more(e, s.id, when); const to = document.elementFromPoint(m.clientX, m.clientY)?.closest('.node'); if (to && space.contains(to)) join(s.id, to.dataset.step, when); }); } });
      const n = h('div', { class: `node${s.id === at ? ' at' : ''}${{ skipped: ' dull', waiting: ' waits' }[run?.steps[s.id]?.state] || ''}`, 'data-step': s.id, style: `left:${s.x}px;top:${s.y}px`, tabIndex: 0, role: 'button', 'aria-label': `${s.name}. ${about(s)}${st ? `. ${st[1]}` : ''}`, onkeydown: e => { if (e.target === n && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); pick(s.id); } } },
        h('img', { src: picture(s), alt: '', draggable: false }), h('b', {}, s.name), h('small', {}, h('span', {}, about(s), s.each && ', for each one'), st && h('span', { class: `state mark ${st[0]}` }, st[1])), ...(branches(s) ? [port('yes', 65), port('no', 195)] : [port(undefined, 130)]));
      n.addEventListener('pointerdown', e => { if (e.button || e.target.closest('.port')) return; const { x, y } = s; let was; follow(e, (dx, dy) => { if (busy()) return; was ||= JSON.stringify(flow); s.x = Math.round((x + dx / view.k) / 4) * 4; s.y = Math.round((y + dy / view.k) / 4) * 4; n.style.left = `${s.x}px`; n.style.top = `${s.y}px`; }, far => { if (!far) return pick(s.id); if (was) { undo.push(was); redo = []; keepIt(); draw(); } }); });
      space.append(n);
    }
  }
  function pick(id) { at = id; draw(); aside(); }
  const more = (e, from, when) => offer(e, Object.entries(STEP).filter(([k]) => !['rows', 'add', 'change'].includes(k) || data.bases.some(b => b.tables.length)).map(([k, [name]]) => [name, () => add(k, from, when)]));

  /* The bar above */
  function bars() {
    const u = said.uses, n = said.wrong.length, many = (n, one, all) => n && `${n.toLocaleString()} ${n === 1 ? one : all}`;
    const most = u && [many(u.models, 'AI answer', 'AI answers'), many(u.tools, 'look-up', 'look-ups')].filter(Boolean).join(', ');
    const name = h('input', { value: flow.name || '', 'aria-label': 'Name of the workflow', maxLength: 80, onchange: e => edit(() => { flow.name = e.target.value.trim() || 'Workflow'; }, false) });
    bar.replaceChildren(...[h('button', { class: 'plain', onclick: () => { if (busy()) return toast('Stop it first.', true); begin(); } }, 'All workflows'), name, h('span', { class: `dim${n ? ' bad' : ''}`, role: 'status', title: 'It was checked: every value exists, nothing goes in a circle, and it always ends' }, n ? `${n} to fix` : u ? most ? `At most ${most}` : 'Uses no AI and no tools' : ''),
      h('button', { class: 'do', disabled: busy() || !undo.length, title: `Take the last change back (${cmd}Z)`, onclick: () => back(undo, redo) }, 'Undo'), button('Tidy', () => { edit(tidy); fit(); }, ''), button('Save file', () => { const { ...f } = flow; save(`${(f.name || 'workflow').toLowerCase().replace(/[^a-z0-9]+/g, '-')}.flow.json`, JSON.stringify(f, null, 2)); toast('Saved. Check it in a terminal with: rattleos flow FILE'); }, ''), h('button', { class: 'do', disabled: busy(), onclick: e => more(e, null) }, 'Add a step'),
      busy() ? h('button', { class: 'do', onclick: oops(async () => { ({ run } = await askFlows('stop')); watch(); }) }, 'Stop') : h('button', { class: 'do main', disabled: data.stopped || n > 0 || !flow.steps.length, onclick: () => { at = null; draw(); aside(); const empty = side.querySelector('[data-given]:invalid'); empty ? empty.focus() : go(); } }, 'Run')].filter(Boolean));
  }

  /* The side: the run, or the step that is picked */
  const text = (value, set, props = {}) => h('textarea', { rows: 3, value: value ?? '', ...props, onfocus: () => { text.was = JSON.stringify(flow); }, oninput: e => { set(e.target.value); changed(); }, onchange: () => { if (text.was && text.was !== JSON.stringify(flow)) { undo.push(text.was); redo = []; draw(); } } });
  const line = (value, set, props = {}) => { const e = text(value, set, {}), i = h('input', { value: value ?? '', ...props, onfocus: () => { text.was = JSON.stringify(flow); }, oninput: x => { set(x.target.value); changed(); }, onchange: () => { if (text.was && text.was !== JSON.stringify(flow)) { undo.push(text.was); redo = []; draw(); } } }); e.remove(); return i; };
  const choose = (value, list, set, props = {}) => { const s = h('select', { ...props, onchange: () => set(s.value) }, list.map(([v, n]) => h('option', { value: v }, n))); s.value = value ?? ''; return s; };
  // A field with a list of the values that can go in it.
  function filled(name, box, id, each, bare) { const list = values(id, each); return h('label', { class: 'fill' }, h('span', {}, name, list.length > 0 && choose('', [['', 'Insert a value'], ...list], v => { const put = bare ? v : `{{${v}}}`; box.focus(); box.setRangeText(put, box.selectionStart ?? box.value.length, box.selectionEnd ?? box.value.length, 'end'); box.dispatchEvent(new Event('input')); box.dispatchEvent(new Event('change')); aside(); }, { 'aria-label': `Insert a value in ${name}` })), box); }
  const tidyName = v => v.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^[^a-z]+|_$/g, '').slice(0, 40);
  function fields(s, list, columns) {
    const row = (f, i) => h('div', { class: 'field' }, line(f.name, v => { f.name = tidyName(v); }, { 'aria-label': 'Name', placeholder: 'name' }),
      s.kind === 'sum' ? null : choose(f.kind, Object.entries(KIND).filter(([k]) => !columns || k !== 'list'), v => edit(() => { f.kind = v; if (v === 'choice') f.choices ||= ['', '']; }), { 'aria-label': `Kind of ${f.name}` }), h('button', { class: 'plain', 'aria-label': `Take ${f.name} away`, onclick: () => edit(() => list.splice(i, 1)) }, 'Remove'),
      s.kind === 'sum' && filled('Is', line(f.sum, v => { f.sum = v; }, { class: 'mono', placeholder: 'sum(orders.items.total)', spellcheck: false }), s.id, null, true),
      f.kind === 'choice' && line((f.choices || []).join(', '), v => { f.choices = v.split(',').map(x => x.trim()).filter(Boolean); }, { 'aria-label': 'Choices', placeholder: 'urgent, normal' }),
      s.kind === 'ask' && !columns && ['text', 'number', 'list', 'date'].includes(f.kind) && h('label', { class: 'tick' }, h('input', { type: 'checkbox', checked: !!f.exact, onchange: e => edit(() => { f.exact = e.target.checked || undefined; }) }), 'Has to stand in the text, word for word'),
      s.kind === 'ask' && f.kind === 'list' && !columns && h('div', { class: 'columns' }, h('small', { class: 'dim' }, 'Each line has'), fields(s, f.columns ||= [], true)));
    return h('div', { class: 'fields' }, list.map(row), button(columns ? 'Add a part' : 'Add a value', () => edit(() => list.push({ name: `value_${list.length + 1}`, kind: 'text', ...(s.kind === 'sum' && { sum: '' }) }))));
  }
  // Its cases are what the step gets from the steps before it.
  const testable = (given, name, gives) => h('p', { class: 'acts' }, h('button', { class: 'plain', type: 'button', onclick: () => {
    const now = given.prompt?.trim(), takes = new Set(now?.match(/{{.+?}}/g)); if (!now) return toast('Write the prompt first.', true); if (takes.size > 1) return toast(`It takes ${takes.size} values. A prompt can be tested here when it takes one.`, true);
    launch('prompts', { text: now.replace(/{{.+?}}/g, '{{input}}') + (gives.length > 1 ? `\n\nReply with JSON only, with the fields ${list3(gives.map(f => f.name))}.` : ''), name }); } }, 'Test this prompt'));
  function settings(s) {
    const given = s.with ||= {}, box = (k, name, props) => filled(name, text(given[k], v => { given[k] = v; }, props), s.id, s.each), one = (k, name, props) => filled(name, line(given[k], v => { given[k] = v; }, props), s.id, s.each);
    const table = () => choose(JSON.stringify([s.base, given.table]), data.bases.flatMap(b => b.tables.map(t => [JSON.stringify([b.id, t.name]), `${t.name}, ${b.name}`])), v => edit(() => { [s.base, given.table] = JSON.parse(v); }), { 'aria-label': 'Table' }), columns = data.bases.find(b => b.id === s.base)?.tables.find(t => t.name === given.table)?.columns || [];
    const cells = () => { given.values ||= {}; return columns.map(c => filled(c.name, line(given.values[c.name], v => { if (v) given.values[c.name] = v; else delete given.values[c.name]; }), s.id, s.each)); };
    return {
      ask: () => [box('prompt', 'What should it do?', { rows: 9, placeholder: 'Which customer writes, and what do they want?' }), testable(given, `${flow.name}: ${s.name}`, s.fields || []), h('section', {}, h('h2', {}, 'It gives'), fields(s, s.fields ||= []))],
      search: () => [box('question', 'What to look for')], page: () => [one('address', 'Address of the page', { placeholder: 'https://example.com/prices' }), h('label', {}, 'Sites that this workflow may read', line((flow.sites || []).join(', '), v => { flow.sites = v.split(/[\s,]+/).filter(Boolean); }, { placeholder: 'example.com' }))],
      person: () => [box('question', 'What do they decide?', { rows: 2 }), box('shown', 'What do they see?')], check: () => [filled('Go on with yes if', line(s.sum, v => { s.sum = v; }, { class: 'mono', placeholder: 'orders.count > 0', spellcheck: false }), s.id, null, true), h('p', { class: 'dim' }, 'Compare with =, !=, <, >. Join with and, or, not. Ask if something is there with has(…).')],
      sum: () => [h('section', {}, h('h2', {}, 'It works out'), fields(s, s.fields ||= [])), h('p', { class: 'dim' }, 'sum, count, average, min, max, round, if, either, has, contains, join, days, today, first, number')],
      rows: () => [h('label', {}, 'Table', table()), one('search', 'Search for')], add: () => [h('label', {}, 'Table', table()), ...cells()], change: () => [h('label', {}, 'Table', table()), one('id', 'Row number'), ...cells()],
      tool: () => {
        const groups = {}; for (const t of data.tools) (groups[t.from] ||= []).push(t); const t = data.tools.find(t => t.id === s.tool);
        const pickIt = h('select', { 'aria-label': 'What it uses', onchange: () => edit(() => { const old = data.tools.find(t => t.id === s.tool), to = data.tools.find(t => t.id === pickIt.value); if (!s.name || s.name === STEP.tool[0] || s.name === old?.label) s.name = to.label; s.tool = to.id; s.with = {}; }) }, h('option', { value: '', disabled: true }, 'Pick one'), Object.entries(groups).map(([from, all]) => { const g = h('optgroup', {}, all.map(t => h('option', { value: t.id }, t.label))); g.label = from; return g; })); pickIt.value = t ? s.tool : '';
        const field = f => f.kind === 'boolean' ? h('label', { class: 'tick' }, h('input', { type: 'checkbox', checked: given[f.name] === true, onchange: e => edit(() => { if (e.target.checked) given[f.name] = true; else delete given[f.name]; }) }), f.about) : f.choices ? h('label', {}, f.name.replace(/_/g, ' '), choose(given[f.name], [['', 'All'], ...f.choices.map(c => [c, c])], v => edit(() => { if (v) given[f.name] = v; else delete given[f.name]; }))) : one(f.name, f.name.replace(/_/g, ' ').replace(/^./, c => c.toUpperCase()) + (f.needed ? '' : ', if any'), { placeholder: f.about });
        const loose = () => h('section', {}, h('h2', {}, 'It is given'), Object.keys(given).map(k => h('div', { class: 'field' }, one(k, k), h('button', { class: 'plain', onclick: () => edit(() => { delete given[k]; }) }, 'Remove'))), (n => h('form', { class: 'field', onsubmit: e => { e.preventDefault(); if (n.value.trim()) edit(() => { given[n.value.trim()] = ''; }); } }, n, h('button', { class: 'do small' }, 'Add')))(h('input', { placeholder: 'Name of a value', 'aria-label': 'Name of a value' })));
        return [h('label', {}, 'What it uses', pickIt), t && h('p', { class: 'dim' }, t.about, t.changes ? ' You see the exact change and say yes or no.' : t.asks ? ' It asks you each time.' : ''), ...(t?.fields ? t.fields.map(field) : t ? [loose()] : [])];
      },
    }[s.kind]?.() || [];
  }
  const shown = v => v && typeof v === 'object' && !Array.isArray(v) && Object.keys(v).join() === 'text' ? shown(v.text) : v == null || v === '' ? h('p', { class: 'dim' }, 'Nothing') : Array.isArray(v) && v.length && v.every(x => x && typeof x === 'object' && !Array.isArray(x)) ? (keys => h('div', { class: 'wide' }, h('table', {}, h('thead', {}, h('tr', {}, keys.map(k => h('th', {}, k.replace(/_/g, ' '))))), h('tbody', {}, v.slice(0, 100).map(r => h('tr', {}, keys.map(k => h('td', {}, plainly(r[k])))))))))([...new Set(v.slice(0, 20).flatMap(Object.keys))].filter(k => !v.every(r => r[k] == null))) : Array.isArray(v) ? h('p', {}, v.map(plainly).join(', ') || 'Nothing') : typeof v === 'object' ? h('dl', { class: 'out' }, sideways(v).flatMap(([k, x]) => [h('dt', {}, k.replace(/_/g, ' ')), h('dd', {}, typeof x === 'number' && !/(^|_)(id|order|invoice|year|row)$/.test(k) ? h('p', { class: 'said' }, x.toLocaleString(undefined, { maximumFractionDigits: 12 })) : shown(x))])) : h('p', { class: 'said' }, plainly(v));
  // Lists of the same length belong together, so they stand as the columns of one table.
  const sideways = v => { const all = Object.entries(v), lists = all.filter(([, x]) => Array.isArray(x) && x.length && x.every(y => typeof y !== 'object')), n = lists[0]?.[1].length; if (lists.length < 2 || lists.some(([, x]) => x.length !== n)) return all; return [['', lists[0][1].map((_, i) => Object.fromEntries(lists.map(([k, x]) => [k, x[i]])))], ...all.filter(e => !lists.includes(e))]; };
  const plainly = v => v == null ? '' : typeof v === 'boolean' ? (v ? 'Yes' : 'No') : Array.isArray(v) ? v.map(plainly).join(', ') : typeof v === 'object' ? Object.values(v).map(plainly).join(' ') : String(v);
  // Where a value came from, in words. The engine works it out from the plan, so no text that is read can change it.
  const source = l => { const [k, ...x] = l.split(':'), n = x.join(':'); return { input: `“${flow.input.find(f => f.name === n)?.label || n.replace(/_/g, ' ')}”`, table: n ? `the table ${n}` : 'a table', documents: 'your documents', web: 'a web page', tool: `“${data.tools.find(t => t.id === n)?.label || n}”`, person: 'your own answer' }[k] || l; };
  const madeFrom = o => { const ai = o.data.includes('ai'), of = o.data.filter(x => x !== 'ai'), also = o.choice.filter(x => x !== 'ai' && !o.data.includes(x)); return `${of.length ? `From ${of.map(source).join(', ')}${ai ? ', read by AI' : ''}` : ai ? 'Written by AI' : 'Fixed in the workflow'}${also.length ? `. It also depends on ${also.map(source).join(', ')}` : ''}`; };
  // Shown even when every value is fixed: someone else's text may be the reason that this is asked at all.
  const whyNow = why => { const of = why.filter(x => x !== 'ai'); return why.length > 0 && h('p', { class: 'dim' }, `It got this far because of ${of.length ? of.map(source).join(', ') : 'what AI answered'}${of.length && why.includes('ai') ? '. AI read or wrote part of that' : ''}.`); };
  const eachFrom = from => Object.entries(Object.groupBy(Object.entries(from), ([, o]) => madeFrom(o))).map(([says, all]) => h('p', { class: 'dim' }, h('span', { style: 'color:var(--text)' }, all.map(([k]) => k.replace(/_/g, ' ')).join(', ').replace(/^./, c => c.toUpperCase())), ` ${says.replace(/^./, c => c.toLowerCase())}.`));
  function warn() { const box = side.querySelector('.wrongs'); box?.replaceChildren(...said.wrong.filter(x => x.step === (at || '')).map(x => h('div', { class: 'note bad' }, x.says))); }
  function aside() {
    const y = side.scrollTop, s = at && step(at), r = s && run?.steps[s.id], wrongs = h('div', { class: 'wrongs' });
    if (s) {
      const near = flow.steps.filter(o => o.id !== s.id && !before(o.id).has(s.id)), lists = values(s.id).filter(([v]) => !/\.(text|count|yes|note)$/.test(v));
      side.replaceChildren(...[
        h('button', { class: 'plain', onclick: () => pick(null) }, 'Back to the run'), h('label', {}, 'Name of the step', line(s.name, v => { s.name = v; }, { maxLength: 60 })), h('small', { class: 'dim' }, STEP[s.kind]?.[0], ', known to others as ', h('code', {}, s.id)), wrongs, said.from?.[s.id] && h('p', { class: 'dim' }, `${madeFrom(said.from[s.id])}.`),
        r?.out !== undefined && h('details', { class: 'gave', open: true }, h('summary', {}, 'What it gave', r.tokens > 0 && `, ${r.tokens.toLocaleString()} tokens`, r.seconds >= 1 && `, ${Math.round(r.seconds)} s`), shown(r.out)), r?.said && h('div', { class: 'note bad' }, r.said),
        ...settings(s),
        !['check', 'person'].includes(s.kind) && (lists.length > 0 || s.each) && h('label', {}, 'Repeat it', choose(s.each, [['', 'No, once'], ...lists.map(([v, n]) => [v, `For each of ${n}`]), ...(s.each && !lists.some(([v]) => v === s.each) ? [[s.each, `For each of ${s.each}`]] : [])], v => edit(() => { if (v) { s.each = v; s.most ||= 50; } else { delete s.each; delete s.most; } }))),
        s.each && h('label', {}, 'At most this many', h('input', { type: 'number', min: 1, max: 200, value: s.most || 50, onchange: e => edit(() => { s.most = Math.max(1, Math.min(200, +e.target.value || 50)); }) })),
        h('section', {}, h('h2', {}, 'Comes after'), s.after.map((a, i) => h('div', { class: 'field' }, h('span', {}, step(a.step)?.name || 'A step that is gone'), step(a.step) && branches(step(a.step)) && choose(a.when, [['', 'Always'], ['yes', 'If yes'], ['no', 'If no']], v => edit(() => { if (v) a.when = v; else delete a.when; }), { 'aria-label': 'When' }), h('button', { class: 'plain', onclick: () => edit(() => s.after.splice(i, 1)) }, 'Remove'))),
          near.some(o => !s.after.some(a => a.step === o.id)) && choose('', [['', s.after.length ? 'Also after…' : 'It comes first'], ...near.filter(o => !s.after.some(a => a.step === o.id)).map(o => [o.id, o.name])], v => v && join(v, s.id), { 'aria-label': 'Comes after' })),
        h('div', { class: 'ends', style: 'justify-content:start' }, run && !busy() && r && button('Run from here', () => go({ on: true, from: s.id }), ''), button('Delete this step', () => remove(s.id), '')),
      ].filter(Boolean));
    } else side.replaceChildren(...[wrongs, ...starting(), ...running(), about_()].filter(Boolean));
    warn(); side.scrollTop = y;
  }
  function starting() {
    const ai = flow.steps.some(s => s.kind === 'ask'), docs = flow.steps.some(s => s.kind === 'search'), m = data.models.find(m => m.id === model);
    const box = f => h('label', {}, f.label || f.name.replace(/_/g, ' '), h(f.kind === 'long' ? 'textarea' : 'input', { 'data-given': f.name, rows: 7, required: !f.optional, value: flowGiven[f.name] || '', type: f.kind === 'number' ? 'number' : f.kind === 'date' ? 'date' : undefined, oninput: e => { flowGiven[f.name] = e.target.value; } }));
    return [...(flow.input || []).map(box),
      ai && (data.models.length ? h('label', {}, 'Model', choose(model, data.models.map(m => [m.id, m.place === 'here' ? `${m.label}, on this computer` : m.label]), v => { model = v; aside(); })) : h('p', {}, 'The AI steps need a model. ', h('button', { class: 'plain', onclick: () => launch('connections', { at: 'here' }) }, 'Download one'))), ai && m?.remote && h('label', { class: 'tick' }, h('input', { type: 'checkbox', checked: consent, onchange: e => { consent = e.target.checked; } }), `Send what the AI steps read to ${m.label}`),
      docs && h('details', { open: !documents.length }, h('summary', {}, `Searches ${documents.length} document${documents.length === 1 ? '' : 's'}`), data.documents.some(d => d.may) ? h('div', { class: 'may' }, data.documents.filter(d => d.may).map(d => h('label', { class: 'tick' }, h('input', { type: 'checkbox', checked: documents.includes(d.id), onchange: e => { documents = e.target.checked ? [...documents, d.id] : documents.filter(x => x !== d.id); aside(); } }), d.name))) : h('p', { class: 'dim' }, 'Agents may not read any document yet. ', h('button', { class: 'plain', onclick: () => launch('documents') }, 'Open Documents')))];
  }
  function running() {
    if (!run) return [h('p', { class: 'dim' }, 'Nothing has run yet. Each step shows here what it gave.')]; const q = run.waiting, note = h('input', { 'aria-label': 'A note, if you like', placeholder: 'A note, if you like' });
    const decide = yes => oops(async () => { ({ run } = await askFlows('decide', { run: run.id, id: q.id, approve: yes, note: note.value })); await watch(); })();
    const tokens = (run.read || 0) + (run.wrote || 0);
    return [
      flow.sites?.length && flow.steps.some(s => s.kind === 'page') && h('p', { class: 'dim' }, `It may read ${flow.sites.join(', ')}. Each page waits for your yes.`),
      q && h('div', { class: 'asks' }, h('b', {}, q.label), h('dl', {}, q.details.flatMap(([k, v]) => k ? [h('dt', {}, k), h('dd', {}, v, q.from?.lines[k] && h('small', { class: 'madefrom' }, madeFrom(q.from.lines[k])))] : [h('dd', { style: 'grid-column:1/-1;white-space:pre-wrap' }, v)])), q.touched?.length > 0 && effect(q.touched), q.final && h('p', { class: 'dim' }, q.final), q.from && [eachFrom(q.from.rest), whyNow(q.from.why)], q.kind === 'person' && note, h('div', { class: 'ends', style: 'justify-content:start' }, button({ change: 'Make this change', person: 'Yes' }[q.kind] || 'Allow this once', () => decide(true), 'main'), button(q.kind === 'person' ? 'No' : 'Decline', () => decide(false), ''))),
      busy() && !q && h('p', { class: 'dim', role: 'status' }, run.note || 'Working…'),
      run.end && h('section', { 'aria-live': 'polite' }, h('h2', {}, { done: 'Result', failed: 'It stopped' }[run.end] || 'So far'), run.end === 'done' ? run.result && typeof run.result === 'object' && Object.keys(run.result).join() !== 'text' ? shown(run.result) : h('div', { class: 'verdict' }, run.result?.text ?? run.said) : h('p', {}, run.said), run.end === 'done' && h('p', { class: 'dim', style: 'margin-top:8px' }, `${Math.round(run.took || 0) > 1 ? `${Math.round(run.took)} seconds` : 'About a second'}${tokens ? `, ${tokens.toLocaleString()} tokens` : ', no AI used'}`),
        h('div', { class: 'ends', style: 'justify-content:start;margin-top:8px' }, run.end === 'done' && run.said && button('Copy', () => copy(run.said), ''), run.end === 'failed' && Object.values(run.steps).some(s => s.state === 'done') && button('Go on from where it stopped', () => go({ on: true }), 'main'))),
      run.sources?.length > 0 && h('details', {}, h('summary', {}, `${run.sources.length} passages were read`), h('div', { class: 'may' }, run.sources.map(s => h('details', {}, h('summary', {}, `[${s.number}] ${s.name}, ${whereIn(s).toLowerCase()}`), h('p', { class: 'dim', style: 'white-space:pre-wrap' }, s.text))))),
    ].filter(Boolean);
  }
  function about_() {
    const list = flow.input ||= [];
    return h('details', { open: open_, ontoggle: e => { open_ = e.target.open; } }, h('summary', {}, 'What it starts with and shows at the end'), h('div', { class: 'fields', style: 'margin-top:10px' }, list.map((f, i) => h('div', { class: 'field' }, line(f.name, v => { f.name = tidyName(v); }, { 'aria-label': 'Short name' }), choose(f.kind || 'text', [['text', 'One line'], ['long', 'Long text'], ['number', 'Number'], ['date', 'Date']], v => edit(() => { f.kind = v; }), { 'aria-label': 'Kind' }), h('button', { class: 'plain', onclick: () => edit(() => list.splice(i, 1)) }, 'Remove'), line(f.label, v => { f.label = v; }, { placeholder: 'What a person sees', 'aria-label': 'What a person sees' }))), button('Add something to start with', () => edit(() => { open_ = true; list.push({ name: `value_${list.length + 1}`, kind: 'text' }); }))),
      h('label', { class: 'fill', style: 'margin-top:14px' }, h('span', {}, 'What to show at the end', choose('', [['', 'Insert a value'], ...flow.steps.flatMap(s => gives(s).map(g => [`${s.id}.${g}`, `${s.name}: ${g.replace(/_/g, ' ')}`]))], v => edit(() => { flow.result = `${flow.result || ''}{{${v}}}`; }))), text(flow.result, v => { flow.result = v || undefined; }, { placeholder: 'Empty shows what the last step gave' })));
  }

  /* Running it */
  const go = oops(async (more = {}) => { ({ run } = await askFlows('start', { flow, given: flowGiven, model, consent, documents, from, ...more })); at = null; asked = null; await watch(); });
  async function watch() {
    clearTimeout(timer); if (!w.el.isConnected) return; const was = JSON.stringify(run); try { ({ run } = await askFlows('run')); } catch (e) { toast(e.message, true); }
    flowWaits = run?.waiting ? 1 : 0; tray(); if (JSON.stringify(run) !== was || !talked) { talked = 'yes'; bars(); draw(); if (!at || run?.waiting?.id !== asked || !busy()) { if (run?.waiting && run.waiting.id !== asked) { at = null; show(run.waiting.step); } asked = run?.waiting?.id; if (!side.contains(document.activeElement) || !busy() || run?.waiting) aside(); } } if (busy()) timer = setTimeout(watch, 350);
  }
  function paint() { bars(); draw(); aside(); }
  function use(f, keepRun) {
    flow = JSON.parse(JSON.stringify(f)); flow.input ||= []; for (const s of flow.steps) s.after ||= []; if (flow.steps.some(s => typeof s.x !== 'number' || typeof s.y !== 'number')) tidy(); at = null; undo = []; redo = []; said = { wrong: [] }; if (!keepRun) { run = null; flowGiven = {}; from = []; }
    model ||= data.best || data.models[0]?.id; documents = data.documents.filter(d => d.may).map(d => d.id); root.replaceChildren(h('div', { class: 'flow' }, bar, board, side)); changed(); paint(); requestAnimationFrame(fit);
  }

  /* Rows that were dropped here are something that the workflow starts with */
  function take(d) {
    if (busy()) return toast('Stop it first.', true); const label = `${d.name.replace(/^./, c => c.toUpperCase())}, from ${APPS[d.from].name}`;
    if (!flow || !root.contains(board)) use({ name: `Work with ${APPS[d.from].name.toLowerCase()}`, input: [{ name: 'data', kind: 'long', label }], steps: [{ id: 'read', name: 'Read the data', kind: 'ask', after: [], with: { prompt: 'What stands out here? Say it in three sentences.\n\n{{input.data}}' }, fields: [{ name: 'text', kind: 'text' }] }] });
    else edit(() => { let n = 1; while (flow.input.some(f => f.name === (n > 1 ? `data_${n}` : 'data'))) n++; flow.input.push({ name: n > 1 ? `data_${n}` : 'data', kind: 'long', label }); at = null; });
    flowGiven[flow.input[flow.input.length - 1].name] = tabbed(d); from = [...new Set([...from, d.source])]; aside();
  }

  /* First screen: say it, or start from one */
  function begin() {
    const note = h('p', { class: 'dim', role: 'status' });
    const write = oops(async words => { const from = Date.now(), tick = setInterval(() => { note.textContent = `A model on this computer is laying out the steps. ${Math.round((Date.now() - from) / 1000)} seconds`; }, 500); try { const made = await askFlows('draft', { words }); use(made.flow); toast('A first version. Look at each step before you run it.'); } finally { clearInterval(tick); note.textContent = ''; } });
    const file = h('input', { type: 'file', accept: '.json,application/json', hidden: true, onchange: oops(async () => { const f = file.files[0]; if (!f) return; if (f.size > 400000) throw Error('This isn’t a workflow file.'); let got; try { got = JSON.parse(await f.text()); } catch { throw Error('This isn’t a workflow file.'); } if (!Array.isArray(got?.steps)) throw Error('This isn’t a workflow file.'); use(got); }) });
    const ask = question({ src: '/art/objects/connector.webp', head: 'What should happen, step by step?', hint: 'Read a complaint, find the customer’s orders…', max: 2000, note, go: write, does: h('button', { class: 'do main', disabled: !data.models.some(m => m.place === 'here') }, 'Lay it out'), more: [button('Start empty', () => use({ name: 'New workflow', input: [], steps: [] }), ''), button('Open a file', () => file.click(), ''), flowNow?.steps.length > 0 && button(`Back to ${flowNow.name}`, () => use(flowNow, true), ''), file], picks: data.starts.map(f => [f.name, f.about, () => use(f), f.steps.slice(0, 5).map(picture)]) });
    root.replaceChildren(ask.root);
  }
  oops(async () => { data = await api('/api/desk/flows'); run = data.run; if (!flowNow) try { flowNow = JSON.parse(localStorage.getItem('flow')); } catch { flowNow = null; } if (run?.busy && flowNow) { use(flowNow, true); watch(); } else if (wanted) use(flowNow); else { begin(); if (dropped) take(dropped); } dropped = null; })();
  return { show: [root], update: () => {}, go: g => { if (g.flow) { if (busy()) return toast('Stop it first.', true); flowNow = g.flow; if (data) use(g.flow); else wanted = true; return; } if (g.take) { if (data) take(g.take); else dropped = g.take; return; } const to = typeof g === 'string' ? g : g.at; if (data && to === 'new' && !busy()) begin(); } };
}
