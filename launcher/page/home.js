'use strict';
/* The start: one field that everything can be said to, typed or spoken. What comes of it happens right here. An answer from the records
   stands there at once, a change waits for a yes, and an agent reads what the job needs while you watch. */
const talk = { turns: null, before: null, options: null, into: null, pending: null, run: null, timer: 0, last: '', at: -1 };
// What fits a company that has only just begun, and one that has records.
const tries = () => { const r = here(); if (r) return [...new Set(r.drawers.map(d => ASKS[d.id]).filter(Boolean))].slice(0, 3); return S.machines.length || S.orders.length ? ['Who owes us money?', 'What should we order next?', S.machines.some(m => m.stopped) ? `Why does ${S.machines.find(m => m.stopped).name} keep stopping?` : 'Which orders can ship?'] : ['Where does AI pay for us?', 'We retype orders from emails', 'Remember: we close at noon']; };
const need = h('input', { id: 'need', placeholder: 'What do you need?', 'aria-label': 'What do you need?', autocomplete: 'off', spellcheck: false, maxLength: 4000, oninput: () => { talk.at = -1; under(); meanwhile(need, under); }, onkeydown: e => {
  const n = $('under').querySelectorAll('[role=option]').length;
  if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && n) { e.preventDefault(); const step = e.key === 'ArrowDown' ? 1 : -1; talk.at = talk.at < 0 ? step > 0 ? 0 : n - 1 : talk.at + step >= n || talk.at + step < 0 ? -1 : talk.at + step; under(); }
  else if (e.key === 'ArrowUp' && !need.value && talk.last) { e.preventDefault(); need.value = talk.last; }
  else if (e.key === 'Escape') { e.stopPropagation(); if (need.value) { need.value = ''; under(); } else if (talk.turns?.children.length) settle(); }
} });
// What this person wants to know each time, answered now.
const pins = { all: [], async load() { try { this.all = (await api('/api/desk/pins')).pins; under(); } catch { /* The rest of the start works without them. */ } }, async drop(p) { this.all = (await api('/api/desk/pins', { remove: p.id })).pins; under(); } };
const near4 = () => { const text = need.value.trim(); if (!text) return []; const known = instantly(text); return [known, ...find(text).filter(r => !/^(Solve|Ask): /.test(r.name))].filter(Boolean).slice(0, 4); };
function under() {
  const near = near4(), line = (label, all) => h('p', {}, h('span', {}, label), all.map(([name, go]) => h('button', { type: 'button', onclick: go }, name)));
  $('under').replaceChildren(...need.value.trim() ? near.map((r, i) => h('button', { type: 'button', role: 'option', 'aria-selected': String(i === talk.at), onclick: () => { need.value = ''; under(); r.go(); } }, h('b', {}, r.name), h('small', {}, r.note)))
    : [!here() && pins.all.length > 0 && h('div', { class: 'pins' }, pins.all.map(p => h('div', {}, h('button', { type: 'button', class: p.gone ? 'gone' : '', onclick: () => p.go ? launch('bases', p.go) : tell(p.question) }, h('b', {}, p.question), h('small', {}, p.text)), h('button', { type: 'button', class: 'off', 'aria-label': `Stop showing: ${p.question}`, title: 'Stop showing this', onclick: oops(() => pins.drop(p)) }, '×')))),
      line(here() ? 'Ask' : 'Try', tries().map(t => [t, () => tell(t)]))].filter(Boolean));
}
function home() {
  pins.load(); if ($('front').children.length) { under(); return index(); }
  talk.turns = h('div', { class: 'turns', 'aria-live': 'polite' });
  const speak_ = h('button', { type: 'button', class: 'speak', 'aria-label': 'Speak', title: 'Speak, or hold the space bar', onpointerdown: e => e.preventDefault(), onclick: () => { need.focus(); if (hear.why) return toast(hear.why, true); hear.on ? finish() : listen(); } }, icon('M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5.500 11a6.500 6.500 0 0 0 13 0M12 17.500V21'));
  // The day comes first, as a person would say it. The field to ask in stands below it.
  talk.today = h('section', { id: 'today', hidden: true });
  talk.who = h('header', { id: 'who' }); talk.rest = h('nav', { id: 'index', 'aria-label': 'What RattleOS tested' }); $('front').replaceChildren(talk.who, talk.today, talk.rest, talk.turns, h('form', { onsubmit: e => { e.preventDefault(); const near = near4(), text = need.value.trim(), one = near[talk.at] || !roomNamed(text) && near.find(r => r.name.toLowerCase() === text.toLowerCase()); if (!text) return; if (one) { need.value = ''; under(); return one.go(); } tell(text); } }, need, speak_), h('div', { id: 'under', role: 'listbox', 'aria-label': 'What fits' }));
  under(); index(); if (document.body.classList.contains('bare') && document.activeElement === document.body) need.focus({ preventScroll: true }); setInterval(() => { if (!document.hidden && document.body.classList.contains('bare')) { index(); if (pins.all.length) pins.load(); } }, 30000);
}
// What was tested when RattleOS started, and is tested again while it runs. Only what needs a person has a colour.
async function index() {
  let d; try { d = await api('/api/desk/front'); } catch { return; }
  const open_ = d.parts.filter(p => p.state !== 'ok'), first = S.summary?.needs?.[0], news = first && problem(null, first);
  // The day in a sentence, before anything else.
  talk.today.hidden = !news; document.body.classList.toggle('told', !!news); 
  if (news && talk.today.dataset.said !== news.head + news.text) { talk.today.dataset.said = news.head + news.text; talk.today.replaceChildren(h('h1', {}, news.head), h('p', {}, news.text), h('button', { type: 'button', class: 'primary', onclick: () => launch('overview') }, 'See what to do')); under(); }
  $('index').replaceChildren(...open_.filter(p => !news || p.app !== 'overview').map(p => h('button', { class: 'bad', onclick: () => launch(p.app, p.go || undefined) }, h('span', {}, p.name), h('span', {}, p.said))), h('button', { title: d.parts.filter(p => p.state === 'ok').map(p => `${p.name}: ${p.said}`).join('\n'), onclick: () => launch('health') }, h('span', {}, open_.length ? 'Everything else' : 'Everything'), h('span', {}, 'Tested, and it works')));
}
function settle() { clearInterval(talk.timer); if (talk.run?.busy) api('/api/desk/agents', { do: 'stop' }).catch(() => {}); if (talk.pending) api('/api/desk/confirm', { id: talk.pending, yes: false }).catch(() => {}); Object.assign(talk, { before: null, options: null, into: null, pending: null, run: null }); talk.turns.replaceChildren(); document.body.classList.remove('talking'); under(); need.focus(); }

/* One thing that was said, and what came of it */
async function tell(text, aloud_) {
  need.value = ''; talk.last = text; talk.at = -1; under(); document.body.classList.add('talking');
  const out = h('div', { class: 'out' }), root = h('article', {}, h('h2', {}, text), out), show = (...x) => { out.replaceChildren(...x.flat(3).filter(x => x != null && x !== false)); root.scrollIntoView({ block: root.offsetHeight > root.parentNode.clientHeight ? 'start' : 'end' }); }, told = words => { if (aloud_) speak(words); };
  talk.turns.append(root); show(h('p', { class: 'dim' }, 'Looking…')); need.focus();
  try {
    if (/^(undo|take (it|that) back)( that| it| please)*[.!]?$/i.test(text)) { const last = undoable; undoable = []; if (!last.length) return show(h('p', {}, 'There is nothing to take back.')); await takeBack(last); return show(h('p', {}, 'Taken back.')); }
    const to = !talk.pending && !talk.into && roomNamed(text); if (to) { await walk(to.id); return show(h('p', {}, to.id ? `This is ${to.name}.` : 'Back at the front desk.')); }
    const free = !talk.pending && !talk.into, me = here(), own = me && free && small(text, me); if (own) { show(h('h1', {}, own)); return told(own); }
    // Hestipuff's answers about people are never passed on to another colleague.
    const staff = free && await api('/api/desk/office', { do: 'ask', text, room: office.room }).catch(() => null);
    if (staff?.say) { await escort(text, root, staff); talk.before = staff.room === homeOf('person')?.id ? null : { ask: text, answer: staff.say }; show(h('h1', {}, staff.say), staff.rows.length > 0 && h('table', {}, h('tbody', {}, staff.rows.map(([k, v]) => h('tr', {}, h('td', {}, k), h('td', { class: 'num' }, v))))), staff.how && h('p', { class: 'dim' }, staff.how)); return told(staff.say); }
    // Athenclaw says how it would be built before anything is.
    const built = free && !staff?.say && (me?.drawers.some(d => d.id === 'pages:agents') || /\b(agents?|assistant|(chat)?bot|copilot|automation|worker)\b/i.test(text)) && await api('/api/desk/office', { do: 'plan', text, room: office.room }).catch(() => null);
    if (built?.plan) { const who = roomOf(built.room); if (who && office.room !== who.id) { root.insertBefore(h('p', { class: 'dim' }, `${who.who} in ${who.name} builds that. Come along.`), out); await walk(who.id); } show(planned(built.plan)); return told(built.plan.say || `I would start with ${built.plan.name}. ${built.plan.why}`); }
    const { before, options, into, pending } = talk; Object.assign(talk, { options: null, into: null });
    const say = (words, more) => api('/api/desk/say', { text: words, context: { waiting: !!pending, options, before }, ...more });
    let a = into ? await say(text, { into }) : null; if (a?.kind !== 'do') a = await say(text);
    if (pending && ['yes', 'no'].includes(a.kind)) return await talk.decide(a.kind === 'yes', show, told);
    if (pending) { talk.pending = null; api('/api/desk/confirm', { id: pending, yes: false }).catch(() => {}); }
    await answerTo(a, text, show, told);
  } catch (e) { show(h('p', { class: 'bad' }, e.message)); }
}
// A plan for something to build: how the problem looks, the steps it takes and who does each, what has to be there, and what can go wrong.
function planned(p) {
  if (!p.hurts) return [h('h1', {}, p.say), h('div', { class: 'ends' }, p.ways.map(w => button(w, () => tell(`Build an agent for ${w[0].toLowerCase()}${w.slice(1)}`), '')))];
  const go = () => p.build.task ? launch('agents', { task: `${p.build.task.ask}. ${p.build.task.rules}` }) : p.build.say ? solveFor(p.build.say) : launch(p.build.app), missing = p.needs.filter(n => !n.here);
  return [h('h1', {}, p.for ? `${p.for}: I’d start with “${p.name}”.` : `${p.name}.`), h('p', {}, p.hurts), h('p', {}, h('b', {}, p.why)),
    h('ol', { class: 'plan' }, p.steps.map(s => h('li', { 'data-who': s.who }, h('b', {}, s.name), h('span', {}, s.say)))),
    h('dl', { class: 'links' }, h('dt', {}, 'Where it fails'), h('dd', {}, p.fails), h('dt', {}, 'AI model'), h('dd', {}, p.model.say), h('dt', {}, 'To connect'), h('dd', {}, missing.length ? missing.map(n => n.app ? h('button', { type: 'button', class: 'plain', onclick: () => launch(n.app) }, n.name) : n.name) : 'Everything it needs is here.'),
      p.time && [h('dt', {}, 'Work'), h('dd', {}, `About ${p.time} hours, with what has to be connected`)], p.worth && [h('dt', {}, 'Could be worth'), h('dd', {}, `${bare(p.worth.low * 100)} to ${bare(p.worth.high * 100)} a month at a usual size of company. `, h('button', { type: 'button', class: 'plain', onclick: () => launch('industry', { text: p.for }) }, 'Work it out for yours'))]),
    h('div', { class: 'ends' }, button('Build it', go, 'main'), p.model.get && button('Get the model first', () => launch('models'), '')), p.next.length > 0 && h('p', { class: 'dim' }, 'Next in line: ', p.next.map((n, i) => [i ? ', ' : '', h('button', { type: 'button', class: 'plain', onclick: () => tell(n.ask) }, n.name)]))];
}
// What anybody asks a colleague first. It needs no model.
function small(text, r) { const q = text.toLowerCase().trim().replace(/[.!?]+$/, ''); return /^(hi|hello|hey|good (morning|afternoon|evening)|what'?s (up|new|going on)|how is it going|how are things)( there| \w+)?$/.test(q) ? r.hello : /^(who are you|what (do|can) you do|what do you know|how can you help( me)?)$/.test(q) ? `I am ${r.who}, for ${r.name}. I know ${r.good[0].toLowerCase()}${r.good.slice(1)}. ${r.never}` : null; }
// The answer is given where it lies, by whoever knows it, and the person is taken along. What concerns several departments is answered at the front desk.
async function escort(text, root, at) {
  const to = at || await api('/api/desk/office', { do: 'where', text, room: office.room }).catch(() => null), from = here(), next = roomOf(to?.room);
  if (next) { if (from && next !== from) root?.insertBefore(h('p', { class: 'dim' }, `${next.who} in ${next.name} knows that. Come along.`), root.lastChild); if (next.id !== office.room || to.drawer !== office.drawer) await walk(next.id, to.drawer); }
  else if (to?.also && from) { root?.insertBefore(h('p', { class: 'dim' }, `${to.also.map(id => roomOf(id).who).join(' and ')} each know a part of that, so it is answered at the front desk.`), root.lastChild); await walk(null); }
}
async function answerTo(a, text, show, told) {
  if (a.kind === 'answer' || a.kind === 'agent') await escort(text, talk.turns.lastChild);
  if (a.kind === 'answer') { const r = await api('/api/desk/answer', { text: a.text }); talk.before = { ask: text, answer: a.say }; show(replies(r, text)); return told(a.say); }
  if (a.kind === 'do') return proposed(a, show, told);
  if (a.kind === 'agent') return agentHere(a, text, show, told);
  if (a.kind === 'choose' || a.kind === 'more') {
    const words = a.question || a.say; talk.options = a.options || null; if (a.kind === 'more' && a.then?.kind === 'do') talk.into = { name: a.then.name, arguments: a.then.arguments, field: a.field };
    show(h('h1', {}, words), a.options && h('div', { class: 'ends' }, a.options.map(o => button(o.label, async () => { talk.options = null; try { await answerTo(o.then.kind === 'do' ? await api('/api/desk/say', { text: '1', context: { options: [{ label: '1', then: o.then }] } }) : o.then, text, show, told); } catch (e) { show(h('p', { class: 'bad' }, e.message)); } }, '')))); return told(words);
  }
  if (a.kind === 'ask') { show(h('p', {}, 'The Assistant looks at it.')); return launch('assistant', a.text || text); }
  if (a.kind === 'solve' || a.kind === 'industry') { show(h('p', {}, a.kind === 'solve' ? 'This is worth building once, so that it runs by itself. The Builder has it.' : 'Where AI pays has it.')); return a.kind === 'solve' ? solveFor(a.text || text) : launch('industry', { text: a.text || text }); }
  if (a.kind === 'help' || a.kind === 'yes' || a.kind === 'no') return show(h('h1', {}, a.kind === 'help' ? a.say || 'I didn’t get that.' : 'There is nothing to decide right now.'), h('div', { class: 'ends' }, tries().map(t => button(t, () => tell(t), ''))));
  show(h('p', {}, a.kind === 'open' && APPS[a.app] ? `Opening ${APPS[a.app].name}.` : a.say || 'Done.')); return perform(a, text, false);
}
// A change is shown whole, and nothing happens before the yes.
function proposed(a, show, told) {
  if (!a.id) { show(h('h1', {}, a.say)); return told(a.say); }
  talk.pending = a.id; talk.decide = async (yes, show_ = show, told_ = told) => { talk.pending = null; const r = await api('/api/desk/confirm', { id: a.id, yes }); if (yes) { undoable = ways(r.all); await refresh(); } talk.before = null; show(h('p', {}, `${a.label}: ${yes ? 'yes' : 'no'}.`)); show_(h('h1', {}, yes ? r.done : 'Nothing was changed.'), yes && undoable.length > 0 && h('div', { class: 'ends' }, button('Undo', async () => { const last = undoable; undoable = []; await takeBack(last); show_(h('p', {}, 'Taken back.')); }, ''))); told_(yes ? r.done : 'Nothing was changed.'); };
  const tap = yes => async () => { try { await talk.decide(yes); } catch (e) { show(h('p', { class: 'bad' }, e.message)); } need.focus(); };
  show(h('h1', {}, `${a.label}?`), asked(a.touched, a.details), h('div', { class: 'ends' }, button('Yes, do it', tap(true), 'main'), button('No', tap(false), ''))); told(`${a.label}. Yes or no?`);
}
// The facts stand there at once. The agent reads them and what else it may, says what it thinks, and is gone.
async function agentHere(a, text, show, told) {
  const found = a.facts.map(f => { const sum = v => v == null ? '' : f.unit === 'money' ? money(v) : `${v.toLocaleString()} ${f.unit}`; return h('section', { class: 'found' }, h('p', {}, h('button', { class: 'plain', type: 'button', onclick: () => launch(f.window) }, f.label), h('span', { class: 'dim' }, `${f.of.toLocaleString()}${f.since ? ` since ${day(f.since)}` : ''}`)), h('table', {}, h('tbody', {}, f.most.map(([what, times, much]) => h('tr', {}, h('td', {}, what), h('td', { class: 'num' }, times ? times === 1 ? 'once' : `${times} times` : ''), h('td', { class: 'num' }, sum(much))))))); });
  // What stands out in the records is said at once. Reading more into it can take a model a while.
  const [top] = a.facts, most = top?.most[0], plain = most && most[1] > 1 && top.of > most[1] ? `${capital(most[0])}, ${most[1]} of ${top.of} times${top.since ? ` since ${day(top.since)}` : ''}.` : null;
  const facts_ = found.length > 0 && [plain && h('h1', {}, plain), h('div', { class: 'founds' }, found)], state = h('p', { class: 'dim' }), words = h('div', { class: 'verdict' }), acts = h('div', { class: 'ends' });
  if (a.stopped) return show(facts_, h('p', {}, 'All AI is stopped, so this is what the records say.'), h('div', { class: 'ends' }, button('Let AI work again', () => halt(false), '')));
  if (!a.models.length) {
    // The records come first. Then what a model would add, and which one suits this computer.
    const more = await api('/api/desk/advice').catch(() => null), load = async id => { try { await api('/api/desk/pulls', { name: id }); launch('connections', { at: 'here' }); } catch (e) { toast(e.message, true); } };
    return show(facts_ || h('h1', {}, 'The records don’t say.'), h('p', {}, found.length ? 'That is what your records say. A model could read more into it.' : 'A model could read your documents and records for this.'), more && advised(more, load), h('div', { class: 'ends' }, button('Build something for it', () => solveFor(text), '')));
  }
  // In a department it reads the records of that department and no others. The gate holds it to that.
  const at = here(), reads = [...a.reads.filter(r => !at || at.reads.includes(r.name)).map(r => r.label.toLowerCase()), a.documents.length && (!at || at.drawers.some(d => d.id === 'documents')) && 'your documents'].filter(Boolean); show(facts_, words, state, acts); state.textContent = 'Starting…';
  if (talk.run?.busy) await api('/api/desk/agents', { do: 'stop' });
  let run; for (let n = 0; ; n++) try { ({ run } = await api('/api/desk/agents', { do: 'spawn', text, before: talk.before, ...(at ? { room: at.id } : {}) })); break; } catch (e) { if (n > 20 || !/still working/.test(e.message)) throw e; await new Promise(r => setTimeout(r, 200)); }
  const mine = run.id, began = Date.now(); clearInterval(talk.timer); let asking = false;
  const paint = () => {
    talk.run = run; const passed = Math.round((Date.now() - began) / 1000), open = !run.busy && OPEN_ENDS[run.end]; words.textContent = run.answer || ''; words.classList.toggle('bad', !!run.failed);
    state.textContent = run.busy ? `${run.answer ? 'Writing' : run.queued ? 'Waiting until the model is free' : reads.length ? `Reading ${list3(reads)}` : 'Thinking'}… ${passed > 3 ? `${passed} s. ` : ''}It can’t change anything.` : [open, `${run.model}, ${Math.round(run.took || passed)} s.`].filter(Boolean).join('. ');
    const key = run.busy ? 'busy' : 'done'; if (acts.dataset.key === key) return; acts.dataset.key = key;
    acts.replaceChildren(...run.busy ? [button('Stop', () => api('/api/desk/agents', { do: 'stop' }).catch(() => {}), '')] : [button('Build this for good', () => solveFor(text), run.failed ? '' : 'main'), ...(run.failed ? [button('Ask the Assistant', () => launch('assistant', text), '')] : [])]);
    if (!run.busy) { clearInterval(talk.timer); if (!run.failed) { talk.before = { ask: text, answer: run.answer.slice(0, 1500) }; told(run.answer); } }
  };
  paint(); talk.timer = setInterval(async () => { if (asking) return; asking = true; try { const got = (await api('/api/desk/agents', { do: 'run' })).run; if (!got || got.id !== mine) { clearInterval(talk.timer); state.textContent = 'Another agent took over. Ask again if you still need this.'; } else { const grew = got.answer !== run.answer; run = got; paint(); if (grew) words.scrollIntoView({ block: 'nearest' }); } } catch (e) { state.textContent = e.message; } finally { asking = false; } }, 400);
}
