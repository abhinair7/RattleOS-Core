'use strict';
/* Agents: describe a problem, pick what one may use, and watch it work. The Rust engine runs it, and changes wait for a person. */
const askAgents = (what, body = {}) => api('/api/desk/agents', { do: what, ...body });
const DEED = { running: ['warn', 'Working'], waiting: ['warn', 'Waits for you'], done: ['ok', 'Done'], failed: ['bad', 'Failed'], refused: ['bad', 'Refused'] };
const ENDED = { time: 'It ran out of time.', tokens: 'It used up its tokens.', steps: 'It used up its steps.', length: 'Its answer was cut off at the longest length.', circles: 'It was going round in circles, so it had to answer.' };

function agents(w) {
  const root = h('div', { class: 'body' }), stage = h('div', { style: 'display:contents' }); let data, set, gaps = [], plain, run, timer, shown, dropped, tasked;
  w.closed = () => clearTimeout(timer);
  const look = async () => { data = await api('/api/desk/agents'); run = data.run; };

  // A task that another window hands over
  const given = oops(async task => { const said = await askAgents('suggest', { text: task }); gaps = said.gaps; plain = said.simpler; use(said.cases[0], task, said.cases); });

  // First screen: one question
  function start() {
    set = null; const ask = question({ src: '/art/objects/gripper.webp', head: 'What should the agent do?', text: 'You choose what it may read and change. The Rattle kernel decides every step it takes.', hint: 'Compare supplier invoices with our orders…', does: h('button', { class: 'do main' }, 'Set it up'), more: [run && button('Back to the last one', () => { use(shown?.case || data.cases[0], run.ask); }, '')], go: oops(async t => { const said = await askAgents('suggest', { text: t }); gaps = said.gaps; plain = said.simpler; use(said.cases[0], said.text, said.cases); }), picks: data.cases.map(c => [c.name, '', () => { gaps = []; plain = null; use(c, ''); }]) });
    stage.replaceChildren(ask.root); ask.box.focus({ preventScroll: true });
  }

  function use(c, text, others = [c]) {
    const uses = k => c.uses.includes(k), embed = data.embedders[0] || null;
    set = { ...c, case: c, others, ask: text, check: '', pages: [], model: (data.models.find(m => !m.remote) || data.models[0])?.id, consent: false, documents: [], tables: {}, hosts: '', connections: false, embed };
    if (!embed) set.way = 'words';
    // The setup that did best on the person's own questions. How it searches holds for every agent that reads documents. The rest was tested only for answering from them.
    const best = data.best, there = best && data.models.some(m => m.id === best.model && !m.remote) && (!best.embed || data.embedders.includes(best.embed));
    if (there && uses('documents')) { Object.assign(set, { size: best.size, way: best.way, count: best.count, rerank: best.rerank, embed: best.embed, model: best.model }); if (c.id === 'search') Object.assign(set, { temperature: best.temperature, search: false, max_tokens: 400, rules: best.rules, ...(best.context && { context: best.context }) }); set.tested = c.id === 'search' ? `Your best setup: ${best.right} of ${best.of} right when tested on your questions.` : 'Searches documents the way that did best on your questions.'; }
    shown = set; paint();
  }

  // Which documents, tables, sites and connections it gets. Nothing is ticked that a person didn't allow.
  const pin = (action, body) => oops(async () => {
    const removed = data.pins.find(p => p.id === body.id);
    data.pins = (await askAgents(action, body)).pins;
    if (action === 'unpin' && set.pages.includes(body.id)) {
      set.pages = set.pages.filter(k => k !== body.id);
      set.documents = set.documents.filter(id => id !== removed?.document || data.pins.some(p => p.document === id && set.pages.includes(p.id)));
    }
    paint();
  });
  function scopeChanged() {
    set.consent = false;
    const consent = stage.querySelector('[data-agent-consent]');
    if (consent) consent.checked = false;
    paintWork();
  }
  function reach() {
    const model = data.models.find(m => m.id === set.model), usable = d => !(d.stays && model?.remote);
    // A run selects a subset of the existing grants. Changing a durable grant belongs in Documents.
    const doc = d => !d.may
      ? h('button', { class: 'plain', type: 'button', onclick: () => launch('documents', { document: d.id }) }, 'Review access for ' + d.name)
      : h('label', { class: 'tick' }, h('input', { type: 'checkbox', checked: set.documents.includes(d.id) && usable(d), disabled: !usable(d), onchange: e => {
        set.pages = set.pages.filter(k => !data.pins.some(p => p.id === k && p.document === d.id));
        set.documents = set.documents.filter(x => x !== d.id);
        if (e.target.checked) set.documents.push(d.id);
        scopeChanged();
      } }), d.name, !usable(d) && ' (local model only)');
    const table = (b, t) => { const now = set.tables[b.id]?.[t.name] || [], pick = h('select', { 'aria-label': `What it may do with ${t.name}`, onchange: () => { (set.tables[b.id] ||= {})[t.name] = pick.value ? pick.value.split(',') : []; scopeChanged(); } }, [['', 'Not at all'], ['find', 'Read'], ['find,add', 'Read and add'], ['find,add,edit', 'Read, add and change']].map(([v, n]) => h('option', { value: v }, n))); pick.value = now.join(','); return h('div', {}, h('span', {}, t.name, h('small', { class: 'dim' }, ` ${b.name}`)), pick); };
    return [
      data.pins?.length > 0 && h('section', {}, h('h2', {}, 'Saved sources'),
        h('p', { class: 'dim' }, 'Select a page to narrow a document search. Your notes stay on this computer and are never sent to the model.'),
        data.pins.map(p => {
          const d = data.documents.find(x => x.id === p.document);
          const useDoc = oops(async () => {
            await look();
            if (!data.pins.some(x => x.id === p.id && x.saved === p.saved)) { paint(); throw Error('This page is no longer saved.'); }
            set.consent = false;
            if (!set.pages.includes(p.id)) set.pages.push(p.id);
            if (!set.documents.includes(p.document)) set.documents.push(p.document);
            paint();
          });
          const note = h('textarea', { rows: 2, maxLength: 1000, value: p.note || '', placeholder: 'What should you remember?', 'aria-label': 'Note for ' + p.name });
          return h('div', {}, h('p', {}, p.name + ', page ' + p.page, h('small', { class: 'dim' },
            ', saved ' + new Date(p.saved * 1000).toLocaleDateString() + ', expires ' + new Date(p.expires * 1000).toLocaleString())),
            p.durable && h('details', {}, h('summary', {}, p.note || 'Add a private note'), note,
              h('button', { class: 'plain', onclick: () => pin('annotate', { id: p.id, note: note.value })() }, 'Save note')),
            h('button', { class: 'plain', disabled: !d?.may || !usable(d) || set.pages.includes(p.id), onclick: useDoc }, set.pages.includes(p.id) ? 'Page selected' : 'Select page'),
            h('button', { class: 'plain', onclick: pin('unpin', { id: p.id }) }, 'Remove'));
        })),
      h('section', {}, h('h2', {}, 'Documents'), data.documents.length > 0 && h('p', { class: 'dim' }, 'Choose only what this task needs. New agents and model changes start with no documents selected. Manage lasting access in Documents.'), data.documents.length ? h('div', { class: 'may' }, data.documents.map(doc)) : h('button', { class: 'plain', onclick: () => launch('documents') }, 'Add documents')),
      h('section', {}, h('h2', {}, 'Tables'), data.bases.length ? h('div', { class: 'may' }, data.bases.flatMap(b => b.tables.map(t => table(b, t)))) : h('button', { class: 'plain', onclick: () => launch('bases', { at: 'new' }) }, 'Make a database')),
      h('section', {}, h('h2', {}, 'Web sites it may read'), h('input', { value: set.hosts, placeholder: 'example.com, another.org', 'aria-label': 'Web sites it may read', style: 'width:100%', oninput: e => { set.hosts = e.target.value; }, onchange: scopeChanged })),
      h('section', {}, h('h2', {}, 'Connections'), data.connections.length ? h('label', { class: 'tick' }, h('input', { type: 'checkbox', checked: set.connections, onchange: e => { set.connections = e.target.checked; scopeChanged(); } }), data.connections.join(', ')) : h('button', { class: 'plain', onclick: () => launch('connections', { at: L?.connections.length ? 'apps' : 'add' }) }, 'Let agents use a connection')),
    ];
  }
  // Every setting, one click behind.
  function more() {
    const num = (key, name, props) => h('label', {}, name, h('input', { type: 'number', value: set[key], step: 1, ...props, onchange: e => { if (e.target.value !== '') set[key] = +e.target.value; } }));
    const flag = (key, name) => h('label', { class: 'tick' }, h('input', { type: 'checkbox', checked: set[key], onchange: e => { set[key] = e.target.checked; } }), name);
    const choose = (key, name, list) => h('label', {}, name, (s => { s.value = set[key] ?? ''; return s; })(h('select', { onchange: e => { set[key] = e.target.value || null; if (key === 'embed') { set.way = set.embed ? 'both' : 'words'; paint(); } } }, list.map(([v, n]) => h('option', { value: v }, n)))));
    const near = data.models.find(m => m.id === set.model)?.place === 'here';
    return h('details', { open: set.open, ontoggle: e => { set.open = e.target.open; } }, h('summary', {}, 'All settings'),
      h('label', { style: 'margin-top:12px' }, 'Instructions', h('textarea', { rows: 6, maxLength: 8000, value: set.rules, oninput: e => { set.rules = e.target.value; } })),
      h('div', { class: 'try' }, num('temperature', 'Temperature', { min: 0, max: 2, step: .1 }), num('top_p', 'Top p', { min: .01, max: 1, step: .01 }), num('max_tokens', 'Longest answer, in tokens', { min: 64, max: 32000 }), near && num('context', 'Context, in tokens', { min: 2048, max: 262144 }), num('steps', 'Most steps', { min: 0, max: 40 }), num('seconds', 'Most seconds', { min: 30, max: 3600 })),
      near && h('div', { style: 'margin-top:10px' }, flag('think', 'Think before answering, which is slower')),
      h('h2', { style: 'margin-top:16px' }, 'Searching documents'),
      h('div', { class: 'try' }, choose('embed', 'Embedding model', [['', 'None'], ...data.embedders.map(e => [e, e])]), set.embed ? choose('way', 'Search by', [['both', 'Words and meaning'], ['words', 'Words'], ['meaning', 'Meaning']]) : h('label', {}, 'Search by', h('input', { value: 'Words', disabled: true })), num('count', 'Passages each time', { min: 1, max: 30 }), num('size', 'Passage size, in characters', { min: 200, max: 8000 })),
      !data.embedders.length && h('p', { class: 'dim', style: 'margin-top:8px' }, 'Searching by meaning needs an embedding model, such as nomic-embed-text. ', h('button', { class: 'plain', onclick: () => launch('connections', { at: 'here' }) }, 'Download one')),
      h('div', { class: 'may', style: 'margin-top:10px' }, flag('search', 'Let it search again with other words'), flag('rerank', 'Have the model sort what was found')));
  }
  function form() {
    const model = data.models.find(m => m.id === set.model), pick = h('select', { 'aria-label': 'Model', onchange: () => { set.model = pick.value; set.documents = []; set.pages = []; set.consent = false; set.tested = null; paint(); } }, data.models.map(m => h('option', { value: m.id }, m.place === 'here' ? `${m.label}, on this computer` : m.label))); pick.value = set.model || '';
    return h('div', {}, h('button', { class: 'plain', onclick: oops(async () => { await look(); start(); }) }, 'New agent'), h('h1', {}, set.name),
      set.others.length > 1 && h('p', { class: 'dim' }, 'Or: ', set.others.filter(o => o.id !== set.id).map((o, i) => [i ? ', ' : '', h('button', { class: 'plain', onclick: () => use(o, set.ask, set.others) }, o.name)])),
      plain && h('div', { class: 'note' }, h('p', {}, `You may not need an agent for this. ${plain.name} did best in ${plain.of} of 100 cases like it, works without AI and gives the same answer every time.`), h('p', { class: 'next' }, button('Look at that first', () => launch('builder', { text: plain.text }), ''))),
      gaps.map(g => h('div', { class: 'note bad' }, g)),
      h('section', {}, h('h2', {}, 'Model'), data.models.length ? pick : h('button', { class: 'plain', onclick: () => launch('connections', { at: 'here' }) }, 'Download a model first'), model?.remote && h('label', { class: 'tick', style: 'margin-top:8px' }, h('input', { type: 'checkbox', 'data-agent-consent': 'true', checked: set.consent, onchange: e => { set.consent = e.target.checked; } }), `Send what it reads to ${model.label}`)),
      set.tested && h('p', { class: 'dim' }, set.tested, ' ', h('button', { class: 'plain', onclick: () => launch('tune') }, 'See the test')), reach(), more());
  }

  // What it does, and its answer
  const go = (follow = false, text = set.ask) => oops(async () => {
    const { others, case: _, uses, name, open, hosts, tested, ...rest } = set; if (!text.trim()) throw Error('Give it a task first.');
    run = (await askAgents('start', { ...rest, ask: text, follow, hosts: hosts.split(/[\s,]+/).filter(Boolean) })).run; paintWork(); watch();
  })();
  async function watch() {
    clearTimeout(timer); if (!w.el.isConnected) return; const before = JSON.stringify(run);
    try { ({ run } = await askAgents('run')); } catch (e) { toast(e.message, true); }
    if (JSON.stringify(run) !== before) { paintWork(); agentWaits = run?.waiting ? 1 : 0; tray(); } if (run?.busy) timer = setTimeout(watch, 500);
  }
  const work = h('div', { 'aria-live': 'polite' });
  function paintWork() {
    const idle = !set.documents.length && !set.hosts && !set.connections && !Object.values(set.tables).some(t => Object.values(t).some(m => m.length));
    const task = h('textarea', { rows: 4, maxLength: 20000, value: set.ask, 'aria-label': 'Its task', placeholder: 'A question, a customer’s message, or the text to work on', oninput: e => { set.ask = e.target.value; } });
    const decide = yes => oops(async () => { ({ run } = await askAgents('decide', { run: run.id, id: run.waiting.id, approve: yes })); paintWork(); watch(); })();
    const deed = s => s.state === 'note' ? h('li', { class: 'dim' }, s.label) : h('li', {}, h('span', {}, s.label), mark(...DEED[s.state]), s.said && h('details', {}, h('summary', {}, 'What came back'), h('pre', {}, s.said)));
    const next = h('input', { 'aria-label': 'Follow-up', placeholder: 'Ask a follow-up', style: 'flex:1', maxLength: 20000 });
    const checks = [['', 'You say so'], ['quote', 'It quotes a document you picked, word for word'], ['write', 'The database confirms a change']];
    const check = h('select', { disabled: !!run?.busy, onchange: e => { set.check = e.target.value; } },
      checks.map(([v, label]) => h('option', { value: v }, label)));
    check.value = run?.busy ? run.check : set.check;
    const docs = data.documents.filter(d => d.may && set.documents.includes(d.id));
    const tables = data.bases.flatMap(b => b.tables.filter(t => set.tables[b.id]?.[t.name]?.length).map(t => b.name + ' / ' + t.name + ' (' + set.tables[b.id][t.name].join(', ') + ')'));
    const canWrite = Object.values(set.tables).some(b => Object.values(b).some(actions => actions.some(a => a === 'add' || a === 'edit')));
    const remote = data.models.find(m => m.id === set.model)?.remote;
    const scope = [...docs.map(d => {
      const pages = data.pins.filter(p => p.document === d.id && set.pages.includes(p.id));
      return pages.length ? d.name + ', pages ' + pages.map(p => p.page).join(', ') : d.name;
    }), ...tables, set.hosts.trim(), ...(set.connections ? data.connections : [])].filter(Boolean);
    work.replaceChildren(...[
      h('section', {}, h('h2', {}, 'Task'), task,
        !run?.busy && h('div', { role: 'status', 'data-secret': 'apart' },
          h('p', {}, docs.length ? many(docs.length, 'document') + ' selected for this task.' : 'No documents selected.'),
          scope.length > 0 && h('p', { class: 'dim' }, `It may use ${list3(scope)}.`),
          canWrite && h('p', {}, 'This task may propose database changes. Review each change before approval.'),
          remote && h('p', {}, 'This model runs off this computer. Review the selected sources before sharing.'),
          set.connections && h('p', {}, 'Connected tools may have effects outside this workspace. Check their permissions before running.')),
        h('label', {}, 'It works when', h('div', {}, check)),
        h('div', { class: 'ends', style: 'justify-content:start;margin-top:8px' }, run?.busy ? button('Stop', oops(async () => { ({ run } = await askAgents('stop')); watch(); }), '') : h('button', { class: 'do main', disabled: !data.models.length || data.stopped, onclick: () => go() }, run ? 'Run again' : 'Run'), data.stopped ? h('span', { class: 'dim' }, 'All AI is stopped.') : idle && !run?.busy && h('span', { class: 'dim' }, 'It can only use what you write here. Pick what else it may read on the left.'))),
      run && h('section', {}, h('h2', {}, run.queued ? 'Waiting for a model slot' : run.busy ? `${run.model} is working` : 'What it did'), run.steps.length ? h('ul', { class: 'deeds' }, run.steps.map(deed)) : h('p', { class: 'dim' }, run.busy ? 'It is reading the task…' : 'It used no tools.'), run.busy && run.room && h('p', { class: 'dim' }, `What it reads at once is ${Math.min(100, Math.round(run.room.share * 100))}% full.${run.room.aside ? ` ${many(run.room.aside, 'old result')} set aside. It can read ${run.room.aside === 1 ? 'it' : 'them'} again.` : ''}`)),
      run?.waiting && h('div', { class: 'asks' }, h('b', {}, run.waiting.label), asked(run.waiting.touched, run.waiting.details), madeUp(run.waiting), run.waiting.final && h('p', { class: 'dim' }, run.waiting.final), h('div', { class: 'ends', style: 'justify-content:start' }, button(run.waiting.changes ? 'Make this change' : 'Allow this once', () => decide(true), 'main'), button('Decline', () => decide(false), ''))),
      run?.receipts?.length > 0 && h('section', {}, run.receipts.map(r => h('p', { class: r.verified ? 'dim' : 'warn' }, r.table + ', row ' + r.row + (r.verified ? ', saved values checked' : ', saved but unverified. Check before retrying.')))),
      run?.check && !run.busy && h('section', {}, h('h2', {}, run.issue ? 'The check failed' : 'The check passed'),
        run.issue ? h('p', { class: 'warn' }, run.issue) : h('p', {}, `${checks.find(([v]) => v === run.check)?.[1]}.`)),
      run?.answer && h('section', {}, h('h2', {}, run.failed ? 'It didn’t finish' : OPEN_ENDS[run.end] ? 'Answer, not proven yet' : 'Answer'), h('div', { class: 'verdict' + (run.failed ? ' error' : '') }, run.answer), run.end === 'unsure' && h('p', { class: 'warn', style: 'margin-top:12px' }, 'A call of this run got no answer, so nobody knows if it happened. ', h('button', { class: 'plain', onclick: () => launch('work') }, 'Look and settle it')), run.claims && h('p', { class: 'warn', style: 'margin-top:12px' }, 'It says that it changed something. This run changed nothing in your records.'),
        run.unseen?.length > 0 && h('p', { class: 'warn', style: 'margin-top:12px' }, `${run.unseen.join(', ')} ${run.unseen.length === 1 ? 'stands' : 'stand'} in nothing that it read. It may have worked ${run.unseen.length === 1 ? 'that' : 'those'} out, or made ${run.unseen.length === 1 ? 'it' : 'them'} up, so check before you use ${run.unseen.length === 1 ? 'it' : 'them'}.`),
        run.sources.length > 0 && h('div', { class: 'may', style: 'margin-top:12px' }, run.sources.map(s => h('details', {}, h('summary', {}, `[${s.number}] ${s.name}, ${whereIn(s).toLowerCase()}`), h('p', { class: 'dim', style: 'white-space:pre-wrap;margin-top:4px' }, s.text),
          !run.busy && !run.failed && h('button', { class: 'plain', onclick: pin('pin', { run: run.id, number: s.number }) }, 'Save source for one hour'),
          !run.busy && !run.failed && h('button', { class: 'plain', onclick: pin('remember', { run: run.id, number: s.number }) }, 'Remember for 30 days')))),
        !run.failed && h('p', { class: 'dim', style: 'margin-top:12px' }, `${run.model}, ${Math.round(run.took || 0)} seconds, ${((run.read || 0) + (run.wrote || 0)).toLocaleString()} tokens.${run.saved > 99 ? ` Setting aside ${many(run.aside, 'old result')} kept about ${run.saved.toLocaleString()} more from being read.` : ''}${run.stopped ? ` ${ENDED[run.stopped] || ''}` : ''}`)),
      run && !run.busy && !run.failed && h('form', { style: 'display:flex;gap:8px', onsubmit: e => { e.preventDefault(); if (next.value.trim()) go(true, next.value); } }, next, h('button', { class: 'do' }, 'Ask')),
    ].filter(Boolean));
  }
  function paint() { const left = form(), old = stage.querySelector('.crew>:first-child'), y = old?.scrollTop || 0; stage.replaceChildren(h('div', { class: 'crew' }, left, work)); left.scrollTop = y; paintWork(); }

  // Rows that were dropped here become part of the task. Where they came from is told along, so that private ones stay here.
  function take(d) { if (run?.busy) return toast('An agent is still working. Stop it first.', true); gaps = []; plain = null; use(data.cases[0], `\n\nData, ${d.name}:\n${tabbed(d)}`); set.from = [d.source]; const t = stage.querySelector('textarea[aria-label="Its task"]'); t?.focus(); t?.setSelectionRange(0, 0); if (t) t.scrollTop = 0; }
  oops(async () => { await look(); if (dropped) { take(dropped); dropped = null; } else if (tasked) await given(tasked); else if (run && (run.busy || run.waiting)) { use(data.cases[0], run.ask); watch(); } else start(); })();
  // Documents, tables or models may have changed in another window.
  return { show: [stage], update: () => { if (data && !run?.busy) oops(async () => { const was = JSON.stringify([data.documents, data.bases, data.models, data.connections, data.stopped, data.pins]); await look(); if (set && was !== JSON.stringify([data.documents, data.bases, data.models, data.connections, data.stopped, data.pins]) && !stage.contains(document.activeElement)) paint(); })(); }, go: g => { if (g.task) { if (run?.busy) return toast('An agent is still working. Stop it first.', true); if (data) given(g.task); else tasked = g.task; return; } if (g.take) { if (data) take(g.take); else dropped = g.take; } else if (g.at === 'new' && !run?.busy && data) start(); } };
}
