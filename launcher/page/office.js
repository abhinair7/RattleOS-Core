'use strict';
/* The office. Every department is a cabinet. A person walks over to one, pulls a drawer and leafs through it, and the one assistant comes along.
   What lies in which drawer is in office.py, which also holds a model to the records of the department that it is asked in. */
const office = { rooms: [], guests: [], fresh: [], open: false, room: null, drawer: null, file: null, moving: false, key: '', again: null, hr: {} };
const roomOf = id => office.rooms.find(r => r.id === id) || office.guests.find(g => g.id === id), here = () => roomOf(office.room), homeOf = drawer => office.rooms.find(r => r.drawers.some(d => d.id === drawer));
// A first question for each drawer. The records alone answer every one of them.
const ASKS = { order: 'Which orders can ship?', customer: 'Who are our best customers?', invoice: 'Who owes us money?', product: 'What is running low?', material: 'Which materials are running low?', machine: 'Which machine stops most?', job: 'Which work orders are late?', purchase: 'What should we order next?', supplier: 'Which supplier is late?', person: 'How many vacation days are left?', leave: 'Who is off next week?', payroll: 'When is payday?', holiday: 'When is the next holiday?', 'pages:agents': 'Build an agent for a dental office', 'pages:rules': 'What may an AI do here?' };

async function laidOut() {
  if (!S.company) return; let d; try { d = await api('/api/desk/office'); } catch (e) { return toast(e.message, true); }
  office.hr = {}; const key = JSON.stringify(d); Object.assign(office, { one: d.one, rooms: d.rooms, guests: d.guests, fresh: d.new }); if (key === office.key) return office.again?.(); office.key = key; paintOffice();
}
const layOut = oops(async body => { const d = await api('/api/desk/office', body); Object.assign(office, { one: d.one, rooms: d.rooms, guests: d.guests, fresh: d.new, key: JSON.stringify(d) }); paintOffice(); });

// Walk over to a department, to one of its drawers and to one file in it. With no department it is back to the middle of the office.
async function walk(room, drawer, file) {
  trail = []; front(); const r = roomOf(room), same = office.room === (r?.id || null); if (!same) talk.before = null; // What was said in one department isn't carried to the next.
  Object.assign(office, { room: r?.id || null, drawer: r ? (r.drawers.find(d => d.id === drawer) || r.drawers.find(d => same && d.id === office.drawer) || r.drawers[0])?.id : null, file: file ?? null, moving: false });
  if (same || calm || document.hidden || !document.startViewTransition) paintOffice(); else await document.startViewTransition(paintOffice).updateCallbackDone;
}
const toFile = (kind, id) => homeOf(kind) ? walk(homeOf(kind).id, kind, id) : launch(HOME[kind], { find: FACE[kind](recordOf(kind, id))[0] });
// "Go to Finance", or only its name.
const roomNamed = text => { const said = text.toLowerCase().trim().replace(/[.!]$/, '').replace(/^(please )?(go (over )?to|walk (over )?to|take me to|bring me to|open|show( me)?) /, '').replace(/^the /, '').replace(/ department$/, ''); return office.rooms.find(r => r.name.toLowerCase() === said) || (/^(office|front desk|start|beginning)$/.test(said) ? { id: null, name: 'the front desk' } : null); };

// Each colleague has one thing in their room, by which one knows at once where one is.

/* A cabinet, and the front of a drawer */
function drawerFace(r, d) {
  const isOpen = office.room === r.id && office.drawer === d.id, face = h('button', { type: 'button', class: 'face', draggable: office.moving, 'aria-pressed': String(isOpen), 'data-drawer': d.id, onclick: () => office.moving || walk(r.id, d.id), ondragstart: e => e.dataTransfer.setData('text/plain', d.id) },
    d.waits && h('i', { class: 'flag' }, d.waits), h('span', { class: 'holder' }, h('b', {}, d.name), d.count != null && h('small', {}, d.count.toLocaleString())), h('i', { class: 'pull', 'aria-hidden': 'true' }));
  return h('div', { class: isOpen ? 'slide open' : 'slide' }, face, office.moving && h('select', { 'aria-label': `Department for ${d.name}`, onchange: e => layOut({ do: 'move', drawer: d.id, room: e.target.value }) }, office.rooms.map(o => h('option', { value: o.id, selected: o.id === r.id }, o.name))));
}
function cabinet(r) {
  const plate = office.moving ? h('input', { class: 'plate', value: r.name, maxLength: 40, 'aria-label': 'Name of the department', onchange: e => layOut({ do: 'rename', room: r.id, name: e.target.value }) }) : h('button', { type: 'button', class: 'plate', onclick: () => walk(r.id) }, h('span', {}, r.who, r.who !== r.name && h('small', {}, r.name)));
  return h('section', { class: 'cabinet', 'aria-label': r.name, style: `view-transition-name:cabinet-${r.id}`, ondragover: e => { if (office.moving) e.preventDefault(); }, ondrop: e => { const d = e.dataTransfer.getData('text/plain'); e.preventDefault(); if (office.moving && d && homeOf(d)?.id !== r.id) layOut({ do: 'move', drawer: d, room: r.id }); } },
    plate, office.moving && h('input', { class: 'plate', value: r.who, maxLength: 40, 'aria-label': `Who works in ${r.name}`, onchange: e => layOut({ do: 'who', room: r.id, name: e.target.value }) }), h('div', { class: 'steel' }, r.drawers.map(d => drawerFace(r, d)), !r.drawers.length && h('p', { class: 'dim' }, 'No drawers yet')), office.moving && !r.drawers.length && button('Remove', () => layOut({ do: 'remove', room: r.id })));
}

/* What lies in a drawer: files with a tab, one behind the other. One that is pulled out shows what it is connected to and what can be done. */
function pulled(kind, id) {
  const r = recordOf(kind, id), links = h('dl', { class: 'links' });
  api('/api/desk/office', { do: 'around', kind, id }).then(d => links.replaceChildren(...d.links.flatMap(l => [h('dt', {}, l.how), h('dd', {}, l.to.map(t => h('button', { type: 'button', class: 'plain', onclick: () => toFile(t.kind, t.id) }, t.name)))])), e => links.replaceChildren(h('dd', { class: 'bad' }, e.message)));
  return h('div', { class: 'pulled' }, h('div', {}, links, button(`Everything about ${/^(Order|Invoice|Work order|Purchase order) /.test(FACE[kind](r)[0]) ? 'it' : FACE[kind](r)[0]}`, () => launch(HOME[kind], ['order', 'invoice'].includes(kind) ? { find: `#${id}` } : kind === 'material' ? { material: r.name } : { find: kind === 'job' ? r.machine : kind === 'purchase' ? r.supplier : r.name }))), sayer(kind, id).root);
}
const STAFF_WAYS = { approved: 'Approve', declined: 'Decline', asked: 'Open it again', open: 'We work on that day' };
const staffForm = { leave: f => [`Leave for ${f.name}`, [['first', 'First day', { type: 'date', required: true }], ['last', 'Last day', { type: 'date', required: true }], ['kind', 'Kind', { choices: ['vacation', 'sick', 'unpaid'] }]]], hours: f => [`Hours of ${f.name}`, [['day', 'Day', { type: 'date', required: true }], ['hours', 'Hours', { type: 'number', min: 0, max: 24, step: 'any', required: true }]]],
  left: f => [`The last day of ${f.name}`, [['day', 'Last day', { type: 'date', required: true }]]], person: () => ['Add somebody', [['name', 'Name', { required: true, maxLength: 80 }], ['team', 'Team', { required: true, maxLength: 80 }], ['role', 'Role', { maxLength: 80 }], ['started', 'First day', { type: 'date', required: true }], ['paid', 'Paid', { choices: ['hourly', 'yearly'] }], ['pay', 'Pay for an hour or a year', { inputMode: 'decimal', required: true }], ['days', 'Vacation days a year', { type: 'number', min: 0, value: 15, required: true }]]],
  holiday: () => ['Add a holiday', [['day', 'Day', { type: 'date', required: true }], ['name', 'Name', { required: true, maxLength: 80 }]]] };
const STAFF_ADD = { person: 'Add somebody', holiday: 'Add a holiday' }, STAFF_FORM = { leave: 'Write down leave', hours: 'Write down hours', left: 'Last day' };
// Only a person changes these. The kernel gives no AI a way to them.
const staffDo = async (what, more) => { const said = await api('/api/desk/office', { do: 'staff', staff: { what, ...more } }); office.hr = {}; await laidOut(); toast(said.done); };
const staffAsk = (what, f) => { const [title, fields] = staffForm[what](f); sheet({ el: $('world') }, title, fields, v => staffDo(what, { ...v, ...(f ? { id: f.id } : {}) }), 'Write down'); };
const staffFile = f => h('div', { class: 'pulled staff' }, h('dl', { class: 'links' }, f.more.map(([k, v]) => [h('dt', {}, k), h('dd', {}, v)]).flat()), h('div', { class: 'ends' }, f.can.map(c => button(STAFF_FORM[c] || STAFF_WAYS[c], c in STAFF_FORM ? () => staffAsk(c, f) : oops(() => c === 'open' ? staffDo('holiday', { day: f.id, name: f.name, open: true }) : staffDo(c, { id: f.id })), c === 'approved' ? 'main' : ''))));
let papers = null; // The documents by name. They are read once somebody opens that drawer.
function filesIn(d) {
  if (d.staff) { if (!office.hr[d.id]) { office.hr[d.id] = []; api('/api/desk/office', { do: 'files', drawer: d.id }).then(r => { office.hr[d.id] = r.files; office.again?.(); }, e => toast(e.message, true)); } return [...(STAFF_ADD[d.id] ? [{ id: 'add', name: STAFF_ADD[d.id], line: '', go: () => staffAsk(d.id) }] : []), ...office.hr[d.id]]; }
  if (d.pages) return d.pages.map(p => ({ id: p.id, name: APPS[p.id].name, line: p.line, go: () => launch(p.id) }));
  if (LISTED[d.id]) return (S[LISTED[d.id]] || []).map(r => { const [name, line] = FACE[d.id](r); return { id: r.id, kind: d.id, name, line, needs: d.needs?.includes(r.id) }; }).sort((a, b) => !!b.needs - !!a.needs);
  if (d.id === 'documents') { if (!papers) { papers = []; api('/api/desk/documents').then(all => { papers = all.rows; office.again?.(); }, e => toast(e.message, true)); } return [{ id: 'all', name: 'Add or search', line: 'Every file, and what is said in it', go: () => launch('documents') }, ...papers.filter(p => !p.replaced).map(p => ({ id: p.id, name: p.name, line: day(p.made.slice(0, 10)), go: () => launch('documents', { document: p.id }) }))]; }
  return [{ id: d.id, name: d.name, line: `${(d.count || 0).toLocaleString()} rows in your own table`, go: () => launch('bases', { id: d.base, table: d.name }) }];
}
function drawerOpen(d) {
  let most = 60; const files = h('div', { class: 'folders' }), box = h('input', { type: 'search', placeholder: 'Leaf through', 'aria-label': `Leaf through ${d.name}`, maxLength: 200, autocomplete: 'off', spellcheck: false, oninput: () => { most = 60; paint(); }, onkeydown: e => { if (e.key === 'ArrowDown') { e.preventDefault(); files.querySelector('button')?.focus(); } } });
  const pull = id => { office.file = office.file === id ? null : id; paint(); files.querySelector('.out')?.scrollIntoView({ block: 'nearest' }); };
  function paint() {
    const now = roomOf(office.room)?.drawers.find(x => x.id === d.id) || d, words = box.value.toLowerCase().split(/\s+/).filter(Boolean), all = filesIn(now).filter(f => words.every(w => `${f.name} ${f.line}`.toLowerCase().includes(w))), at = all.findIndex(f => f.id === office.file), shown = all.slice(0, Math.max(most, at + 1));
    files.replaceChildren(...shown.map((f, i) => { const out = (f.kind || f.more) && f.id === office.file; return h('section', { class: `folder${out ? ' out' : ''}${f.needs ? ' needs' : ''}`, style: `--n:${i % 3}` }, h('button', { type: 'button', 'aria-expanded': f.go ? null : String(!!out), ...(f.kind ? { 'data-on': `${f.kind} ${f.id}` } : {}), onclick: () => f.go ? f.go() : pull(f.id) }, h('b', {}, f.name), h('span', {}, f.line)), out && (f.more ? staffFile(f) : pulled(f.kind, f.id))); }),
      ...(all.length > shown.length ? [button(`${(all.length - shown.length).toLocaleString()} more`, () => { most += 200; paint(); })] : []), ...(!all.length ? [h('p', { class: 'none' }, words.length ? 'Nothing in this drawer has that.' : 'This drawer is empty. Tell the assistant what belongs in it, or bring in a file.')] : []));
  }
  // While somebody writes in a file that is pulled out, it stays as it is.
  office.again = () => { const e = document.activeElement; if (!(files.contains(e) && e.matches('input') && e.value) && !files.querySelector('.asked,.effect')) paint(); };
  files.addEventListener('keydown', e => { const all = [...files.querySelectorAll('.folder>button')], at = all.indexOf(document.activeElement), to = { ArrowDown: at + 1, ArrowUp: at - 1 }[e.key]; if (at < 0 || to === undefined) return; e.preventDefault(); (to < 0 ? box : all[Math.min(to, all.length - 1)]).focus(); });
  paint(); if (office.file != null) requestAnimationFrame(() => files.querySelector('.out')?.scrollIntoView({ block: 'center' }));
  return h('section', { class: 'inside', 'aria-label': d.name }, files, h('div', { class: 'lip' }, h('span', { class: 'holder' }, h('b', {}, d.name), d.count != null && h('small', {}, d.count.toLocaleString())), h('i', { class: 'pull', 'aria-hidden': 'true' }), box));
}

function paintOffice() {
  const r = here(), d = r?.drawers.find(d => d.id === office.drawer), root = $('office'); office.again = null; root.dataset.at = r ? 'room' : 'floor'; root.dataset.room = r?.id || ''; root.toggleAttribute('data-open', office.open || !!r); $('walk').hidden = !office.open && !r;
  $('walk').replaceChildren(...office.rooms.map(o => h('button', { type: 'button', 'aria-current': o.id === office.room ? 'page' : null, onclick: () => walk(o.id) }, o.name)));
  $('home').textContent = !office.open && !r ? 'Rattle OS' : S.company?.name || 'Mello'; $('home').title = !office.open && !r ? 'For whoever looks after it: the records, who may see what, and Mellobell 1.0' : 'Back to the start';
  if (talk.door) { talk.door.hidden = !r && !office.open; talk.door.textContent = r ? 'Back to the start' : 'Close the office'; }
  if (r) $('cabinets').replaceChildren(cabinet(r), d ? drawerOpen(d) : h('p', { class: 'none' }, 'This department has no drawers yet. Move some here with Rearrange.'));
  else $('cabinets').replaceChildren(h('div', { class: 'row' }, office.rooms.map(cabinet), office.moving && h('form', { class: 'cabinet', onsubmit: e => { e.preventDefault(); layOut({ do: 'add', name: e.target.elements.name.value }); } }, h('input', { class: 'plate', name: 'name', placeholder: 'New department', 'aria-label': 'Name of the new department', maxLength: 40, required: true }), h('button', { class: 'do' }, 'Add'))),
    h('footer', {}, office.fresh.map(n => h('p', {}, `Your table ${n.name} isn’t in a drawer yet. `, h('button', { type: 'button', class: 'plain', onclick: () => layOut({ do: 'move', drawer: n.id, room: n.room }) }, `Put it in ${roomOf(n.room)?.name}`))), h('button', { type: 'button', class: 'plain', onclick: () => { office.moving = !office.moving; paintOffice(); } }, office.moving ? 'Done' : 'Rearrange')));
  if (r) talk.who?.replaceChildren(h('h1', {}, r.who), h('p', { class: 'dim' }, `${r.who === r.name ? '' : `${r.name}. `}${r.good}.`.replace(/\.\.$/, '.')), h('p', { class: 'hello' }, r.hello), r.habit ? h('p', { class: 'habit' }, `“${r.habit}”`) : null, h('p', { class: 'dim' }, `An AI that reads only ${r.drawers.some(d => d.id === 'pages:figures') ? 'the records of the business, and nothing about people' : 'what lies in this cabinet'}. ${r.never} `, h('button', { type: 'button', class: 'plain', onclick: () => teach(r) }, `What I should know for ${r.name}`)));
  need.placeholder = r ? `Ask about ${r.name}` : talk.with ? `Ask about ${roomOf(talk.with).name.toLowerCase()}` : document.body.dataset.blank === 'true' ? 'Such as supply chain' : 'Ask anything'; $('under') && under();
}
// What this company wants its colleague to know, in its own words.
function teach(r) { const box = h('textarea', { rows: 6, maxLength: 2000, 'aria-label': `What I should know for ${r.name}` }, r.brief); sheet({ el: $('world') }, `What should I know for ${r.name}?`, [], async () => { await layOut({ do: 'brief', room: r.id, text: box.value }); }, 'Keep', { show: h('div', { class: 'teach' }, h('p', { class: 'dim' }, 'How you do things here, what matters to you, what to avoid. It is told to the model each time.'), box) }); }
