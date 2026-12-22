'use strict';
/* The Rattle kernel, in every window: what AI may do with what is here, what the kernel decided, and the same question asked again */
const verdicts = new Set(), TOLDS = { done: ['ok', 'Allowed'], blocked: ['bad', 'Refused'], failed: ['warn', 'Allowed, then failed'], running: ['', 'Running'] };
const clock = t => { const d = new Date(t); return d.toDateString() === new Date().toDateString() ? d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' }) : d.toLocaleDateString(undefined, { day: 'numeric', month: 'short' }); };
const micros = n => n < 1000 ? `${Math.max(1, Math.round(n))} µs` : `${(n / 1000).toFixed(1)} ms`;
const partsOf = parts => h('ul', { class: 'parts-of' }, parts.map(p => h('li', { class: p.held ? 'ok' : 'bad' }, h('span', { 'aria-label': p.held ? 'Holds' : 'Doesn’t hold' }), p.what)));
const written = d => `sys_mcp_call(${d.call.join(', ')}) = ${d.said}`;

async function decision(w, id) {
  let d; try { d = await api('/api/desk/again', { id }); } catch (e) { return toast(e.message, true); }
  sheet(w, `${d.label}: ${TOLDS[d.outcome][1].toLowerCase()}`, [], () => copy(written(d)), 'Copy the call', { show: h('div', { class: 'verdict' }, h('p', { class: 'dim' }, `${new Date(d.when).toLocaleString()}${d.app ? `, for ${nameOf(d.app)}` : ''}. ${d.why || ''}`),
    d.parts ? [partsOf(d.parts), h('p', {}, d.same ? `Asked again just now, the kernel gave the same answer in ${micros(d.micros)}.` : h('span', { class: 'bad' }, 'Asked again just now, the kernel gave another answer. Stop using AI here and report this.'), d.checked != null && ' The proof checker confirmed it against the specification.'), h('details', {}, h('summary', {}, 'The call and the rule'), h('pre', {}, written(d)), h('pre', {}, d.rule), h('p', { class: 'dim' }, `Proven for every input: ${d.means.charAt(0).toLowerCase()}${d.means.slice(1)}.`))]
      : h('p', { class: 'dim' }, 'This one is from before the kernel’s numbers were kept, so it can’t be asked again.')) });
}
const decided = (w, rows, all) => rows.length ? h('div', { class: 'decided' }, rows.map(r => h('button', { type: 'button', title: 'See why, and ask the kernel again', onclick: () => decision(w, r.id) }, h('time', {}, clock(r.when)), h('span', {}, r.label, all && r.app && h('small', {}, nameOf(r.app))), mark(...TOLDS[r.outcome])))) : h('p', { class: 'dim' }, 'Nothing yet. Each call an AI makes shows here.');

// One panel at a time beside a window: this one, or the assistant.
function rattle(w) {
  const old = w.el.querySelector('aside'); if (old) { const mine = old.classList.contains('kernel'); if (mine) { old.remove(); w.el.classList.remove('sided'); verdicts.delete(w.kernel); return; } beside(w); }
  const body = h('div', { class: 'held' }), box = h('aside', { class: 'kernel', 'aria-label': 'Rattle kernel' }, body); let shown;
  w.kernel = async () => {
    if (!w.el.contains(box)) return verdicts.delete(w.kernel); let d; try { d = await api('/api/desk/kernel', { window: w.id }); } catch (e) { return body.replaceChildren(h('p', { class: 'bad' }, e.message)); }
    const now = JSON.stringify({ ...d, asked: 0 }); if (now === shown) return; const first = !shown; shown = now; const fresh = !first && d.recent[0];
    body.replaceChildren(h('h3', {}, 'Rattle kernel'), d.stopped ? h('p', { class: 'bad' }, 'All AI is stopped. The kernel refuses every call.') : '',
      ...(d.may.length ? [h('p', { class: 'dim' }, `What AI may do in ${APPS[w.id].name}`), h('div', { class: 'may' }, d.may.map(m => h('div', {}, m.label, mark(m.allowed ? 'ok' : 'warn', m.allowed ? 'Allowed' : m.changes ? 'Asks you' : 'Refused')))), h('button', { class: 'plain', onclick: () => launch('permissions') }, 'Change')] : []),
      h('h4', {}, 'Decisions', d.counts && h('small', {}, `${d.counts.allowed.toLocaleString()} allowed and ${d.counts.refused.toLocaleString()} refused in 7 days`)), decided(w, d.recent, !d.may.length), h('button', { class: 'plain', onclick: () => launch('proof', { at: 'ask' }) }, 'Ask the kernel yourself'));
    if (fresh) body.querySelector('.decided button')?.classList.add('new');
  };
  w.el.append(box); w.el.classList.add('sided'); verdicts.add(w.kernel); w.kernel();
}

/* The kernel's own window: a lock with six pins. Each pin is one thing that has to be true, and an AI's call is the key. Taking one
   away cuts that key and puts the question to the running kernel. The lock turns if the kernel says yes, and only then. */
function proof(w) {
  const ALL = { caller: true, app: true, tool: true, valid: true, approved: true, remote: false, private: false, consent: false, size: 512 }, PINS = ['caller', 'app', 'tool', 'valid', 'approved', 'size']; let held = { ...ALL }, said, seen, log, turn = 0, played;
  const at = standing(w, { label: 'A lock cut open. Each of its six pins is one part of the kernel’s rule.', view: [[-2.6, 1.5, 0], [-11, 9, 29], { floor: -5, reach: 14, near: 7, far: 52, fov: 30, lamps: [2.6, .35, .3, .3], room: 1, panels: [[7, 5, 5.5, -2.5, 10, 1.6], [2, 9, 9, 1, 7, 4]] }], aside: [[4.6, 1.4, 0], [1, 8, 30]], build: async show => {
    const { lock } = await import('/three/lock.js'); while (!said) await ask(); const m = lock(show, { names: said.parts.map(p => p.what) }); show.onpick = hit => flip(+hit.id); played = said; m.ask(said.parts.map(p => p.held)); return m; } });
  const flip = i => { const k = PINS[i]; if (k === 'approved' && held.remote && (held.private || !held.consent)) Object.assign(held, { remote: false }); else if (k === 'size') held.size = held.size > 0 && held.size <= (said?.limit ?? Infinity) ? 0 : 512; else held[k] = !held[k]; ask(); };
  async function ask() {
    const mine = ++turn; let d; try { d = await api('/api/desk/judge', held); } catch (e) { return at.say('The kernel didn’t answer.', e.message, button('Try again', ask, 'main')); } if (mine !== turn) return; said = d; at.model?.ask(d.parts.map(p => p.held)).then(() => mine === turn && tell()); if (!at.model) tell(); chapters();
  }
  function tell() {
    const d = said, wrong = d.parts.filter(p => !p.held), bits = `The kernel answered in ${micros(d.micros)}${d.checked != null ? ', and the proof checker agreed' : ''}.`;
    if (wrong.length === 0) at.say('Every AI call is a key. Six pins decide.', `All six are true here, so it turns. Click a pin to make it false. ${bits}`); else at.say(wrong.length > 1 ? `Refused, for ${wrong.length} reasons.` : 'Refused.', `${!d.released && !d.parts[4].held && held.approved ? held.private ? 'Private data stays here, whatever anyone agreed to.' : 'Nobody agreed to send this data away.' : wrong[0].else} ${bits}`, button('Put it right', () => { held = { ...ALL }; return ask(); }, 'main'));
    at.root.querySelector('.stage3').setAttribute('data-said', d.said);
  }
  const question = () => {
    const size = h('input', { type: 'number', min: 0, value: held.size, 'aria-label': 'Size of the request in bytes', onchange: () => { held.size = Math.max(0, Math.floor(+size.value || 0)); ask(); } }), tick = (k, text) => h('label', { class: 'tick' }, h('input', { type: 'checkbox', class: 'switch', checked: held[k], onchange: e => { held[k] = e.target.checked; ask(); } }), text);
    return [h('div', { class: 'question' }, tick('caller', 'An app asks, not the system itself'), tick('app', 'The app was let in to the connection'), tick('tool', 'A person looked at the tool'), tick('valid', 'Its permission is still valid'), tick('approved', 'A setting or a person allowed the call'), h('label', {}, 'Size of the request, in bytes', size), h('h3', {}, 'Where the data goes'), tick('remote', 'It leaves this computer'), tick('private', 'It is private'), tick('consent', 'Someone agreed to send it')),
      said ? [h('h3', { class: 'next' }, said.said ? 'Allowed' : mark('bad', 'Refused')), h('pre', {}, `release_data(${said.flow.join(', ')}) = ${said.released}\n${written(said)}`), h('p', { class: 'dim' }, 'Nothing is called, whatever the answer.')] : ''];
  };
  const theorems = () => {
    if (!seen) { check(); return h('p', { class: 'none' }, 'Checking every theorem…'); } if (seen.error) return h('p', { class: 'none bad' }, seen.error);
    const p = seen.proof, areas = [...new Set(p.theorems.map(t => t.area))];
    return [h('p', { class: p.ok ? '' : 'bad' }, p.ok ? `All ${p.theorems.length} hold, for every possible input and not only for ones that were tried. Checked at ${new Date(seen.checked).toLocaleTimeString()} in ${p.seconds.toFixed(2)} seconds. ` : p.why, h('button', { class: 'plain', onclick: () => { seen = null; chapters(); } }, 'Check again')),
      ...areas.map(a => part(a, '', grid([['What is proven', t => t.means || t.name, 'main'], ['', t => button('Statement', () => sheet(w, t.means || t.name, [], () => copy(t.stated), 'Copy', { show: h('div', {}, h('p', { class: 'dim' }, `${t.name}, in ${t.file}`), h('pre', { class: 'stated' }, `${t.name} : ${t.stated}`)) })), 'acts']], p.theorems.filter(t => t.area === a)))),
      part('What this rests on', '', h('p', { class: 'why' }, seen.receipt || 'No matching Linux proof receipt for these sources.'), h('p', { class: 'why' }, seen.compiled === 'linked' ? 'A local Rattle build is selected. Compare its digest with the Linux receipt.' : 'This computer runs the Rust version of the rules. The checker can compare each of its decisions with the specification.'), h('p', { class: 'why' }, 'The proofs cover the kernel’s rules. The gate that asks it, the desktop and the AI models are tested, not proven.'))];
  };
  async function check() { try { seen = await api('/api/desk/assurance'); } catch (e) { seen = { error: e.message }; } chapters(); }
  function chapters() {
    const c = log?.counts, tried = c ? c.allowed + c.refused : 0;
    at.chapters([['decisions', 'What it decided', !log ? 'Reading the journal' : log.stopped ? 'All AI is stopped' : tried ? `${c.allowed.toLocaleString()} allowed, ${c.refused.toLocaleString()} refused in 7 days` : 'Nothing asked yet', log?.stopped && 'bad', () => [h('p', {}, 'Every call an AI makes stops here first. Pick one to see the exact question and ask it again.'), decided(w, log?.recent || [], true), h('p', { class: 'dim next' }, log?.projection ? 'On this computer the rules run from their Rust version. The Rattle build itself runs on Linux. The proof checker compares each decision with the same specification.' : 'The compiled Rattle kernel is running.')]],
      ['ask', 'Ask it anything', 'Change every part of the question', '', question], ['proofs', 'What is proven', seen?.proof ? seen.proof.ok ? `${seen.proof.theorems.length} theorems hold` : 'Not established' : 'Check it now', seen?.proof && !seen.proof.ok && 'bad', theorems]]);
  }
  w.kernel = async () => { try { log = await api('/api/desk/kernel', {}); } catch (e) { return toast(e.message, true); } chapters(); };
  verdicts.add(w.kernel); const ended = w.closed; w.closed = () => { ended?.(); verdicts.delete(w.kernel); }; chapters(); w.kernel(); ask();
  return { show: at.root, go: k => { if (['decisions', 'ask', 'proofs'].includes(k.at) && at.at !== k.at) at.open(k.at); } };
}

/* Security: a vault door whose bolts are the attempts to break in. A drill throws them, one attempt each */
function shield(w) {
  let d, busy = false, n = 0; const wait = ms => new Promise(r => setTimeout(r, ms)), quiet = matchMedia('(prefers-reduced-motion:reduce)').matches;
  const s = standing(w, { label: 'A vault door seen from behind. Each bolt is one attempt to break in. Drag to turn it.', view: [[-8.4, .5, 0], [-25, 6.5, 43], { floor: -40, reach: 24, near: 12, far: 70, fov: 30, lamps: [2.5, .12, .22, .22], room: .62 }], aside: [[10.8, 0, 0], [-2, 5, 55]],
    build: async studio => { const { vault } = await import('/three/vault.js'); while (!d) await wait(30); const list = d.drill?.tries, m = vault(studio, { count: list?.length || d.attempts, names: list?.map(x => x.what) }); const c = studio.controls; c.minAzimuthAngle = -.75; c.maxAzimuthAngle = .75; c.minPolarAngle = .95; c.maxPolarAngle = 2; c.enablePan = false; studio.onpick = hit => { if (d.drill) { s.open(s.at === 'tries' ? '' : 'tries'); if (s.at) s.root.querySelector(`[data-try="${hit.id}"]`)?.scrollIntoView({ block: 'center' }); } }; return m; } });
  const reach = c => c.folder ? `Only ${c.folder}` : c.loose ? 'Your files, except keys, browser data and RattleOS' : 'Only its own', net = c => c.net === 'all' ? 'Yes' : c.net === 'away' ? 'Other computers only' : 'None';
  // The bolts show what was found. A new result comes in one attempt at a time.
  function bolts(slow) { const m = s.model, list = d.drill?.tries; if (!m || !list) return; m.throwBolts(); list.forEach((x, i) => { const go = () => m.mark(i, x.held ? 'held' : 'through'); if (!slow) go(); }); }
  async function drill() {
    if (busy) return; busy = true; s.open(''); s.model?.bolts.forEach((b, i) => s.model.mark(i, '')); s.model?.draw(); draw();
    try { d = await api('/api/desk/shield', {}); const list = d.drill.tries, m = s.model; list.forEach((x, i) => { if (m?.bolts[i]) m.bolts[i].g.userData.name = x.what; }); m?.throwBolts(); if (m && !quiet) { await wait(650); for (n = 0; n < list.length && w.el.isConnected; n++) { m.mark(n, list[n].held ? 'held' : 'through'); draw(); await wait(85); } } else bolts(); }
    catch (e) { toast(e.message, true); } busy = false; n = 0; draw();
  }
  // Everything someone needs who has to look into it later, with a print that shows whether the file was changed.
  const evidence = oops(async () => { const { recent, counts } = await api('/api/desk/kernel', {}), held = { made: new Date().toISOString(), engine: d.engine, projection: d.projection, cell: d.cage, computer: d.machine, attempts: d.drill, case: d.case, connections: d.cells, refusals: d.alarms, decisions: { counts, recent } }, text = JSON.stringify(held), print = [...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text)))].map(x => x.toString(16).padStart(2, '0')).join(''); save(`security-evidence-${held.made.slice(0, 10)}.json`, text); toast(`Saved. Its SHA-256 starts with ${print.slice(0, 16)}. Keep that somewhere else.`); });
  const test = attacks(w, () => draw());
  const again = kind => button(d.drill ? 'Try again' : 'Try to break in', drill, kind);
  const tries = () => { const list = d.drill?.tries || []; return [h('p', { class: 'why' }, 'The numbers are those on the door. A test program was locked in like a connection and tried to get out. Forged calls went to the kernel.'), ...[['program', 'A connection’s program that was taken over', d.cage && `Stopped by ${d.cage === 'seatbelt' ? 'macOS' : 'Linux'}`], ['call', 'An AI that was talked into something', 'Stopped by the kernel']].map(([by, name, who]) => part(name, list.filter(x => x.by === by).every(x => x.held) && who, h('ol', { class: 'tries' }, list.map((x, i) => x.by === by && h('li', { 'data-try': i, onpointerenter: () => s.model?.pick(i), onpointerleave: () => s.model?.pick(-1) }, h('span', { class: 'num' }, i + 1), h('div', {}, x.what, (!x.held || by === 'call') && h('small', {}, x.why)), mark(x.held ? 'ok' : 'bad', x.held ? 'Stopped' : 'Got through'))))))]; };
  const real = () => [h('p', { class: 'why' }, `${d.case.name}. An attacker let an AI do most of the work. Each stage was tried here, against a tool that was taken over.`), h('ol', { class: 'casesteps' }, d.case.stages.map(x => h('li', {}, h('div', {}, h('b', {}, x.name), h('p', {}, x.weak, x.ours && h('span', { class: 'dim' }, ' Our reading of the report.')), x.tries.length > 0 && h('p', { class: 'dim' }, x.tries.map(t => `${t.what}: ${t.held ? 'stopped' : 'got through'}`).join('. ') + '.'), x.yours && h('p', { class: 'dim' }, x.yours)), mark(...{ stopped: ['ok', 'Stopped here'], through: ['bad', 'Got through'], untried: ['', 'Not tried yet'], yours: ['warn', 'Yours to close'] }[x.state])))),
    h('p', { class: 'why' }, `Not known: ${d.case.unknown.join(' ')}`), h('p', { class: 'acts next' }, d.drill ? button('Save the evidence', evidence, '') : again(''), h('a', { class: 'plain', href: d.case.address, target: '_blank', rel: 'noreferrer' }, d.case.by))];
  const cells = () => [grid([['Connection', c => c.name, 'main'], ['Files', reach], ['Network', net], ['', c => mark(!c.held ? 'bad' : c.loose ? 'warn' : 'ok', !c.held ? 'Not held' : c.loose ? 'Partly held' : 'Held')]], d.cells, null, 'wraps'), part('What AI may change', '', h('p', {}, d.changes.alone.length ? `${d.changes.alone.join(', ')}: without asking. Everything else that changes records asks you.` : `Nothing by itself. All ${d.changes.all} changes to your records ask you first.`), d.private.length > 0 && h('p', {}, `${d.private.map(nameOf).join(', ')}: data never leaves this computer.`), h('p', { class: 'next' }, button('Permissions', () => launch('permissions'))))];
  const limits = () => [h('ul', { class: 'plainly' }, ['Someone who controls macOS or Linux itself. RattleOS runs on top of it.', 'A person who approves the wrong thing.', 'What a cloud model’s provider does with text you agreed to send.', 'A program of your own that you connect. It keeps access to most of your files.'].map(x => h('li', {}, x))), part('The five controls for a factory', 'Named by SANS and Dragos', grid([['Control', c => c[0], 'main'], ['RattleOS does', c => c[1]], ['You do', c => c[2]]], d.controls, null, 'wraps'))];
  function draw() {
    if (!d) return; const t = d.drill?.tries, through = t?.filter(x => !x.held).length, open = [...d.alarms.map(a => [`${nameOf(a.app) || 'An AI'} was refused ${a.count} times within a minute`, `${new Date(a.at).toLocaleString()}. This can be harmless, or a model that was talked into something.`, () => launch('proof')]), ...d.changed.map(c => [`${c.name} has a tool that changed since you looked at it`, 'It stays off until you look again.', () => launch('connections', { at: c.id })]), ...(d.cage ? [] : [['Connections run without a cell', 'Install bubblewrap (bwrap) to hold them in.', null]]), ...d.machine.filter(m => m.on === false).map(m => [`${m.name} is off`, `${m.about} ${m.how}`, null])];
    if (busy) s.say(n ? `${Math.min(n + 1, t.length)} of ${t.length}` : 'Trying…', 'Nothing on this computer changes.');
    else if (t) s.say(through ? `${many(through, 'attempt')} got through.` : `All ${t.length} attempts were stopped.`, `Each bolt is one attempt to break in. ${through ? 'A drawn bolt is one that got through.' : 'Point at one to see which.'}`, again(through ? 'main' : ''));
    else s.say('Can it be broken into?', `Find out. ${d.attempts} attempts on this computer, each a bolt on this door. Nothing is changed.`, again('main'));
    const st = d.case.stages.filter(x => x.state !== 'yours'), stopped = st.filter(x => x.state === 'stopped').length, yours = d.case.stages.length - st.length;
    s.chapters([open.length > 0 && ['open', 'For you to close', many(open.length, 'thing'), 'bad', () => open.map(([a, b, go]) => h('div', { class: 'todo tall' }, h('div', {}, a, h('small', {}, b)), go && button('Open', go)))],
      t && ['tries', 'What was tried', through ? `${through} of ${t.length} got through` : `${t.length} of ${t.length} stopped`, through ? 'bad' : '', tries], ['real', 'A real break-in, tried here', t ? `${stopped} of ${st.length} stages stopped, ${yours} yours` : 'Not tried yet', t && stopped < st.length ? 'bad' : '', real],
      ['model', 'Attack your AI model', test.note(), test.bad() ? 'bad' : '', () => test.box], ['cells', 'What each connection can reach', d.cage ? `${d.cells.filter(c => c.held && !c.loose).length} of ${d.cells.length} fully held` : 'Not held', d.cage ? '' : 'bad', cells], ['limits', 'What it can’t stop', '', '', limits]]);
  }
  async function update() { try { const first = !d; d = await api('/api/desk/shield'); if (!busy) draw(); test.look(); if (first) s.ready.then(() => bolts()); } catch (e) { s.say('Security can’t be read.', e.message); } }
  return { show: s.root, update, go: k => k.at && d && s.open(k.at) };
}

/* The part of Health about the data itself */
function wellbeing(w, c, again) {
  const size = n => n < 1e6 ? `${Math.max(1, Math.round(n / 1e3))} KB` : n < 1e9 ? `${(n / 1e6).toFixed(1)} MB` : `${(n / 1e9).toFixed(1)} GB`, since = t => t ? Date.now() / 1000 - t < 60 ? 'Just now' : `${span((Date.now() / 1000 - t) / 60)} ago` : 'Not yet';
  async function repair(s) {
    let plan; try { plan = await api('/api/desk/care', { do: 'plan', id: s.id }); } catch (e) { return toast(e.message, true); } if (!plan.copy) return toast('No copy of this file opens. Look for one in another place.', true);
    sheet(w, `Repair ${s.name}`, [], async () => { await api('/api/desk/care', { do: 'repair', id: s.id, copy: plan.copy }); await refresh(); again(); return { done: 'Repaired. The damaged file is kept beside it.' }; }, 'Put this copy back', { show: [h('p', {}, `The newest copy that opens is from ${new Date(plan.at).toLocaleString()}.`), plan.lost == null ? h('p', { class: 'bad' }, 'The damaged file can’t be read, so changes made after that copy can’t be listed.') : plan.lost.length ? [h('p', { class: 'bad' }, `${many(plan.lost.length, 'change')} made after it will be lost:`), h('div', { class: 'pickops' }, plan.lost.map(l => h('div', {}, l.result)))] : h('p', { class: 'dim' }, 'Nothing was changed after it.')] });
  }
  return [part('Your data', 'Checked by itself, after changes and at least daily', grid([['Data', s => [s.name, h('small', {}, `${s.rows != null ? `${s.rows.toLocaleString()} rows, ` : ''}${size(s.size)}`)], 'main'], ['State', s => mark(s.trouble ? 'bad' : s.checked ? 'ok' : 'warn', s.trouble ? 'Damaged' : s.checked ? 'Whole' : 'Not checked yet'), 'state'], ['Checked', s => since(s.checked), 'date'], ['Copies', s => !s.copied ? 'None' : s.broken.length ? mark('bad', `${s.broken.length} of ${s.copies} don’t open`) : s.opened === s.copies ? `${s.copies}, all open` : `${s.copies}, ${s.opened} tried`, 'num'], ['', s => s.trouble && s.copied && button('Repair', () => repair(s), 'main'), 'acts']], c.stores), c.stores.filter(s => s.trouble).map(s => h('p', { class: 'bad' }, `${s.name}: ${s.trouble}`)), h('p', { class: 'next' }, button('Check everything now', async () => { await api('/api/desk/care', { do: 'check' }); again(); }, ''))),
    c.rhythms.length > 0 && part('Still coming in?', 'Compared with each one’s own usual pace', grid([['Data', r => r.name, 'main'], ['Newest', r => r.days ? `${many(r.days, 'day')} ago` : 'Today'], ['Usual wait', r => r.usual ? `Up to ${many(Math.ceil(r.usual), 'day')}` : 'Too little history'], ['', r => mark(r.late ? 'warn' : 'ok', r.late ? 'Quiet for long' : r.usual ? 'Fresh' : ''), 'state']], c.rhythms, r => launch(r.app)))];
}
