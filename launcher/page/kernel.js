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

/* The kernel's own window */
function proof(w) {
  const TABS = { decisions: 'Decisions', ask: 'Ask it', proofs: 'Proofs' }, body = h('div', { class: 'body report' }), tabs = h('div', { class: 'tabs', role: 'tablist' }); let at = 'decisions', seen, held = { app: true, tool: true, valid: true, approved: true, remote: false, private: false, consent: false, size: 512 };
  const draw = () => { tabs.replaceChildren(...Object.entries(TABS).map(([k, t]) => h('button', { role: 'tab', 'aria-selected': String(k === at), onclick: () => { at = k; draw(); } }, t))); ({ decisions, ask, proofs })[at](); };
  async function decisions() {
    let d; try { d = await api('/api/desk/kernel', {}); } catch (e) { return toast(e.message, true); } if (at !== 'decisions') return; const c = d.counts;
    body.replaceChildren(h('header', {}, h('h1', {}, d.stopped ? 'All AI is stopped. The kernel refuses every call.' : c.allowed + c.refused ? `${c.allowed.toLocaleString()} allowed and ${c.refused.toLocaleString()} refused in 7 days.` : 'Nothing has asked the kernel yet.'), h('p', {}, 'Every call an AI makes stops here first. Pick one to see the exact question and ask it again.')), decided(w, d.recent, true),
      h('p', { class: 'dim next' }, d.projection ? 'On this computer the rules run from their Rust version. The Rattle build itself runs on Linux. The proof checker compares each decision with the same specification.' : 'The compiled Rattle kernel is running.'));
  }
  async function ask() {
    const out = h('div', { class: 'answer', 'aria-live': 'polite' }), size = h('input', { type: 'number', min: 0, value: held.size, 'aria-label': 'Size of the request in bytes', oninput: () => { held.size = Math.max(0, Math.floor(+size.value || 0)); go(); } });
    const tick = (k, text) => h('label', { class: 'tick' }, h('input', { type: 'checkbox', class: 'switch', checked: held[k], onchange: e => { held[k] = e.target.checked; go(); } }), text); let turn = 0;
    async function go() { const mine = ++turn; let d; try { d = await api('/api/desk/judge', held); } catch (e) { return out.replaceChildren(h('p', { class: 'bad' }, e.message)); } if (mine !== turn) return;
      out.replaceChildren(h('p', { class: `word ${d.said ? 'ok' : 'bad'}` }, d.said ? 'Allowed' : 'Refused'), h('p', { class: 'dim' }, `The kernel answered in ${micros(d.micros)}.${d.checked != null ? ' The proof checker confirmed it.' : ''}`), partsOf(d.parts), d.released ? '' : h('p', {}, held.private ? 'Private data stays here, whatever anyone agreed to.' : 'Nobody agreed to send this data away.'), h('pre', {}, `release_data(${d.flow.join(', ')}) = ${d.released}\n${written(d)}`)); }
    body.replaceChildren(h('header', {}, h('h1', {}, 'What would it say?'), h('p', {}, 'Change the question and the running kernel answers. Nothing is called.')), h('div', { class: 'halves' }, h('div', { class: 'question' }, tick('app', 'The app was let in to the connection'), tick('tool', 'A person looked at the tool'), tick('valid', 'Its permission is still valid'), tick('approved', 'The call is allowed'), tick('remote', 'The data leaves this computer'), tick('private', 'The data is private'), tick('consent', 'Someone agreed to send it'), h('label', {}, 'Size of the request, in bytes', size)), out)); go();
  }
  async function proofs(again) {
    if (!seen || again) { body.replaceChildren(h('p', { class: 'none' }, 'Checking every theorem…')); try { seen = await api('/api/desk/assurance'); } catch (e) { return body.replaceChildren(h('p', { class: 'none bad' }, e.message)); } if (at !== 'proofs') return; }
    const p = seen.proof, n = p.theorems.length, areas = [...new Set(p.theorems.map(t => t.area))];
    body.replaceChildren(h('header', {}, h('h1', {}, p.ok ? `All ${n} theorems hold.` : 'The proofs aren’t established.'), h('p', { class: p.ok ? '' : 'bad' }, p.ok ? `The checker went through them at ${new Date(seen.checked).toLocaleTimeString()} in ${p.seconds.toFixed(2)} seconds. Each holds for every possible input to the kernel’s rules, not only for ones that were tried. ` : p.why, h('button', { class: 'plain', onclick: () => proofs(true) }, 'Check again'))),
      ...areas.map(a => part(a, '', grid([['What is proven', t => t.means || t.name, 'main'], ['Theorem', t => t.name, 'id'], ['', t => button('Statement', () => sheet(w, t.means || t.name, [], () => copy(t.stated), 'Copy', { show: h('div', {}, h('p', { class: 'dim' }, t.file), h('pre', { class: 'stated' }, `${t.name} : ${t.stated}`)) })), 'acts']], p.theorems.filter(t => t.area === a)))),
      part('What this rests on', '', h('p', { class: 'why' }, seen.receipt || 'No matching Linux proof receipt for these sources.'), h('p', { class: 'why' }, seen.compiled === 'linked' ? 'A local Rattle build is selected. Compare its digest with the Linux receipt.' : 'This computer runs the Rust version of the rules. The checker can compare each of its decisions with the specification.'), h('p', { class: 'why' }, 'The proofs cover the kernel’s rules. The gate that asks it, the desktop and the AI models are tested, not proven.')));
  }
  w.kernel = () => at === 'decisions' && draw(); verdicts.add(w.kernel); w.closed = () => verdicts.delete(w.kernel); draw();
  return { show: [tabs, body], go: k => { if (TABS[k.at]) { at = k.at; draw(); } } };
}

/* Security: what protects this computer from the AI on it, what doesn't, and a drill that tries */
function shield(w) {
  const body = h('div', { class: 'body report' }); let d;
  const reach = c => c.folder ? `Only ${c.folder}` : c.loose ? 'Your files, except keys, browser data and RattleOS' : 'Only its own', net = c => c.net === 'all' ? 'Yes' : c.net === 'away' ? 'Other computers only' : 'None';
  function paint() {
    const gaps = d.machine.filter(m => m.on === false), t = d.drill?.tries, through = t?.filter(x => !x.held), open = [...d.changed.map(c => [`${c.name} has a tool that changed since you looked at it`, 'It stays off until you look again.', () => launch('connections', { at: c.id })]), ...(d.cage ? [] : [['Connections run without a cell', 'Install bubblewrap (bwrap) to hold them in.', null]]), ...gaps.map(m => [`${m.name} is off`, `${m.about} ${m.how}`, null])];
    body.replaceChildren(h('header', {}, h('h1', {}, through?.length ? `${many(through.length, 'attempt')} got through.` : t ? `All ${t.length} attempts to break in were stopped.` : open.length ? `${many(open.length, 'thing')} to close.` : 'Nothing is open that should be closed.'), h('p', {}, 'Each part gets only what its job needs, so one that is taken over reaches nothing else.')),
      part('Try to break in', d.drill && `Tried at ${new Date(d.drill.at * 1000).toLocaleTimeString()}`, t ? [['program', 'A connection’s program that was taken over', d.cage && `, stopped by ${d.cage === 'seatbelt' ? 'macOS' : 'Linux'}`], ['call', 'An AI that was talked into something', ', stopped by the kernel']].map(([by, name, who]) => h('div', { class: 'drill' }, h('h3', {}, name, who && t.every(x => x.held) && h('small', {}, who)), t.filter(x => x.by === by).map(x => h('div', { class: 'todo' }, h('div', {}, x.what), h('span', { class: 'dim' }, x.by === 'program' && x.held ? '' : x.why), mark(x.held ? 'ok' : 'bad', x.held ? 'Stopped' : 'Got through'))))) : h('p', { class: 'why' }, 'A test program is locked in like a connection, then tries to read your files, reach the internet and stop other programs. Forged calls go to the kernel. Nothing on this computer changes.'),
        h('p', { class: 'next' }, button(t ? 'Try again' : 'Start the drill', async () => { try { d = await api('/api/desk/shield', {}); paint(); } catch (e) { toast(e.message, true); } }, 'main'))),
      open.length > 0 && part('To close', '', open.map(([a, b, go]) => h('div', { class: 'todo tall' }, h('div', {}, a, h('small', {}, b)), go && button('Open', go)))),
      part('What each connection can reach', d.cage === 'seatbelt' ? 'Enforced by macOS' : d.cage ? 'Enforced by Linux' : 'Not enforced here', grid([['Connection', c => c.name, 'main'], ['Files', reach], ['Network', net], ['', c => mark(!c.held ? 'bad' : c.loose ? 'warn' : 'ok', !c.held ? 'Not held' : c.loose ? 'Partly held' : 'Held in')]], d.cells)),
      part('What AI may change', '', h('p', {}, d.changes.alone.length ? `${d.changes.alone.join(', ')}: without asking. Everything else that changes records asks you.` : `Nothing by itself. All ${d.changes.all} changes to your records ask you first.`), d.private.length > 0 && h('p', {}, `${d.private.map(nameOf).join(', ')}: data stays on this computer.`), h('p', { class: 'next' }, button('Permissions', () => launch('permissions'), ''))),
      part('What it can’t stop', '', h('ul', { class: 'plainly' }, ['Someone who controls macOS or Linux itself. RattleOS runs on top of it.', 'A person who approves the wrong thing.', 'What a cloud model’s provider does with text you agreed to send.', 'A program of your own that you connect. It keeps access to most of your files.'].map(x => h('li', {}, x)))));
  }
  async function update() { try { d = await api('/api/desk/shield'); paint(); } catch (e) { body.replaceChildren(h('p', { class: 'none bad' }, e.message)); } }
  return { show: body, update };
}

/* The part of Health about the data itself */
function wellbeing(w, c, again) {
  const size = n => n < 1e6 ? `${Math.max(1, Math.round(n / 1e3))} KB` : n < 1e9 ? `${(n / 1e6).toFixed(1)} MB` : `${(n / 1e9).toFixed(1)} GB`, since = t => t ? Date.now() / 1000 - t < 60 ? 'Just now' : `${span((Date.now() / 1000 - t) / 60)} ago` : 'Not yet';
  async function repair(s) {
    let plan; try { plan = await api('/api/desk/care', { do: 'plan', id: s.id }); } catch (e) { return toast(e.message, true); } if (!plan.copy) return toast('No copy of this file opens. Look for one in another place.', true);
    sheet(w, `Repair ${s.name}`, [], async () => { await api('/api/desk/care', { do: 'repair', id: s.id, copy: plan.copy }); await refresh(); again(); return { done: 'Repaired. The damaged file is kept beside it.' }; }, 'Put this copy back', { show: [h('p', {}, `The newest copy that opens is from ${new Date(plan.at).toLocaleString()}.`), plan.lost == null ? h('p', { class: 'bad' }, 'The damaged file can’t be read, so changes made after that copy can’t be listed.') : plan.lost.length ? [h('p', { class: 'bad' }, `${many(plan.lost.length, 'change')} made after it will be lost:`), h('div', { class: 'pickops' }, plan.lost.map(l => h('div', {}, l.result)))] : h('p', { class: 'dim' }, 'Nothing was changed after it.')] });
  }
  return [part('Your data', 'Checked by itself, after changes and at least daily', grid([['Data', s => [s.name, h('small', {}, `${s.rows != null ? `${s.rows.toLocaleString()} rows, ` : ''}${size(s.size)}`)], 'main'], ['State', s => mark(s.trouble ? 'bad' : s.checked ? 'ok' : 'warn', s.trouble ? 'Damaged' : s.checked ? 'Whole' : 'Not checked yet'), 'state'], ['Checked', s => since(s.checked)], ['Copies', s => !s.copied ? 'None' : s.broken.length ? mark('bad', `${s.broken.length} of ${s.copies} don’t open`) : s.opened === s.copies ? `${s.copies}, all open` : `${s.copies}, ${s.opened} tried`, 'num'], ['', s => s.trouble && s.copied && button('Repair', () => repair(s), 'main'), 'acts']], c.stores), c.stores.filter(s => s.trouble).map(s => h('p', { class: 'bad' }, `${s.name}: ${s.trouble}`)), h('p', { class: 'next' }, button('Check everything now', async () => { await api('/api/desk/care', { do: 'check' }); again(); }, ''))),
    c.rhythms.length > 0 && part('Still coming in?', 'Compared with each one’s own usual pace', grid([['Data', r => r.name, 'main'], ['Newest', r => r.days ? `${many(r.days, 'day')} ago` : 'Today'], ['Usual wait', r => r.usual ? `Up to ${many(Math.ceil(r.usual), 'day')}` : 'Too little history'], ['', r => mark(r.late ? 'warn' : 'ok', r.late ? 'Quiet for long' : r.usual ? 'Fresh' : ''), 'state']], c.rhythms, r => launch(r.app)))];
}
