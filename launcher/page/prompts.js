'use strict';
/* Prompt tests. Two versions of a prompt answer the same cases and stand on scales (three/scales.js): a case that only one of them got
   right is a weight on its pan. Whether the difference is more than chance is said by engine/src/fair.rs, and the needle shows it. */
const askPrompts = (what, body = {}) => api('/api/desk/prompts', { do: what, ...body });
const MARKING = { label: ['A label', 'Right when the reply is that label and nothing else'], number: ['A number', 'Right when the reply gives this number as its answer'], words: ['A few words', 'Right when the reply says this and doesn’t take it back'], fields: ['Fields', 'Right when every field of its JSON is'], none: ['By eye', 'You pick the better of two replies without knowing whose they are'] };

function prompts(w) {
  let list, d, timer, wish = null, sent = null, bench;
  const at = standing(w, { label: 'Scales with a version of the prompt on each side', view: [[0, 6, 0], [-9, 11, 40], { floor: 0, reach: 22, near: 14, far: 90, fov: 24, lamps: [2.3, .5, .6, .55], room: .9 }], aside: [[0, 6, 0], [-9, 11, 40]], span: [-9.6, 9.6, -.6, 13.2], build: async show => {
    const { scales } = await import('/three/scales.js'); bench = scales(show); weigh(); show.onpick = ({ id }) => { const c = id.startsWith('case ') && d?.cases.find(c => c.id === +id.slice(5)); if (c) oneCase(c); else if (d?.result) at.open('cases'); }; return bench; } });
  // A case that both got right or both got wrong weighs nothing. One that is kept back is a weight without a name.
  function weigh() {
    if (!bench) return; const r = d?.now ? null : d?.result, x = r && best(r); if (!x) { const [b, a] = d?.versions || []; return bench.weigh([{ name: a ? named(a) : b ? named(b) : 'Before', cases: [] }, { name: a ? named(b) : b ? 'The next one' : 'After', cases: [] }], 0, false); }
    const good = (row, s) => r.blind ? row.pick === s : !!row.sides[s]?.every(y => y.right), only = (s, other, n) => { const known = r.rows.filter(q => q.counts !== false && (r.blind ? q.pick === s : q.sides[s] && q.sides[other] && good(q, s) && !good(q, other))).slice(0, n).map(q => ({ id: q.id, name: q.input.slice(0, 90) })); return [...known, ...Array.from({ length: n - known.length }, () => ({ id: '', name: 'A case that is kept back' }))]; };
    const z = (x.won - x.lost) / Math.sqrt(Math.max(1, x.won + x.lost)); bench.weigh([{ name: side(r, r.sides[0]), cases: only(0, x.side, x.lost) }, { name: side(r, r.sides[x.side]), cases: only(x.side, 0, x.won) }], z / 1.96 * .435, x.says === 'better' || x.says === 'worse');
  }
  const show = said => { d = said; draw(); }, tried = async fn => { try { return await fn(); } catch (e) { toast(e.message, true); return null; } }, pick = async (id, run) => { const got = await tried(() => askPrompts('look', { id, run })); if (got) show(got); };
  const local = () => list.models.filter(m => !m.remote), modelNow = () => d.result?.sides.at(-1).model || local()[0]?.id || '', named = s => `Version ${s.n}`, both = r => new Set(r.sides.map(s => s.model)).size > 1, side = (r, s) => both(r) ? `${named(s)} with ${s.label}` : named(s);
  const pct = v => `${Math.round(v * 100)}%`, wanted = c => c.answers.map(a => typeof a === 'object' ? Object.entries(a).map(([k, v]) => `${k}: ${v ?? 'nothing'}`).join(', ') : a).join(' or ');

  // Words that a person writes
  function fresh() {
    const box = h('textarea', { rows: 10, required: true, maxLength: 20000, placeholder: 'Sort this message. Say complaint, question or order, and nothing else.' });
    sheet(w, 'Which prompt?', [], async () => { const got = await askPrompts('create', { text: box.value }); await look(got.id); }, 'Keep it', { show: h('div', { class: 'form2' }, h('label', {}, 'The prompt, as the model gets it', box), h('p', { class: 'dim' }, 'Each case is put after it. If it belongs somewhere else, write {{input}} there.')) }); box.focus();
  }
  const fromFile = () => pickSheet(async f => tried(async () => { const got = await askPrompts('cases', { id: d.id, csv: (await sheetOf(f)).text }); show(got); toast(`${many(got.added, 'case')} added.`); }));
  function oneCase(c) {
    const given = h('textarea', { rows: 6, required: true, maxLength: 20000, placeholder: 'My order came broken and nobody answers the phone.', readOnly: !!c }), right = h('input', { placeholder: 'complaint' }), several = c?.answers.some(a => typeof a === 'object'); given.value = c?.input || ''; right.value = c && !several ? c.answers.join(' | ') : '';
    const row = c && d.result?.rows.find(r => r.id === c.id), gone = () => own?.remove(); let own;
    sheet(w, c ? 'One case' : 'Add a case', [], several ? undefined : async () => { show(await askPrompts('cases', { id: d.id, rows: [{ input: given.value, answers: right.value.split('|').map(x => x.trim()).filter(Boolean) }] })); }, c ? 'Save' : 'Add it', { keep: 'Close', show: h('div', { class: 'form2' }, h('label', {}, 'What the prompt gets', given), several ? h('p', {}, h('b', {}, 'Right: '), wanted(c)) : h('label', {}, 'The right answer, with | between two that are equally right', right),
      row && h('div', {}, row.sides.map((all, s) => all ? replies(d.result, row, all, s, gone) : h('p', { class: 'dim' }, `${side(d.result, d.result.sides[s])}: kept back, so what it said isn’t shown.`))), c && h('p', {}, h('button', { class: 'plain', type: 'button', onclick: async () => { const got = await tried(() => askPrompts('drop', { case: c.id })); if (got) { gone(); show(got); } } }, 'Take this case out'))) }); own = w.el.lastChild; if (!c) given.focus();
  }
  // What one side said to one case, the mark, and a person's own word on it.
  const replies = (r, row, all, s, after) => h('div', { class: 'reply' }, h('p', {}, h('b', {}, side(r, r.sides[s])), all.length > 1 && ` ${all.filter(x => x.right).length} of ${all.length} times right`), [...new Map(all.map(x => [x.text, x])).values()].map(x => h('div', {}, h('blockquote', {}, x.text ?? 'No reply'), h('p', { class: 'dim' }, x.own ? `You marked it as ${x.right ? 'right' : 'wrong'}.` : x.right ? 'Right.' : x.why, ' ', x.text !== null && !r.blind && h('button', { class: 'plain', type: 'button', onclick: async () => { const got = await tried(() => askPrompts('correct', { id: d.id, run: r.run, case: row.id, text: x.text, right: !x.right })); if (got) { after?.(); show(got); } } }, x.right ? 'No, it’s wrong' : 'No, it’s right')))));

  // One test
  async function start(sides, turns = 1, consent = false) { const got = await tried(() => askPrompts('start', { id: d.id, sides, turns, consent })); if (got) { show(got); watch(); } return !!got; }
  async function watch() {
    clearTimeout(timer); if (!w.el.isConnected) return; const was = d?.now;
    try { const now = (await api('/api/desk/prompts')).now; if (d) { d.now = now; if (was && !now) { await pick(d.id); if (d.result?.failed) toast(d.result.failed, true); return; } draw(); } } catch (e) { toast(e.message, true); }
    if (d?.now) timer = setTimeout(watch, 1200);
  }
  function compare() {
    const last = d.versions[0], picked = { versions: new Set([last.id, ...(d.versions[1] ? [d.versions[1].id] : [])]), models: new Set([modelNow()].filter(Boolean)) }, turns = h('select', {}, [[1, 'Once'], [3, 'Three times, to see if it wavers'], [5, 'Five times']].map(([v, t]) => h('option', { value: v }, t))), agree = h('input', { type: 'checkbox' }), count = h('p', { class: 'dim', 'aria-live': 'polite' }), far = () => list.models.filter(m => m.remote && picked.models.has(m.id)), leave = h('label', { class: 'tick' }, agree, h('span', {}));
    const told = () => { const n = picked.versions.size * picked.models.size, all = n * d.cases.length * +turns.value, each = d.result?.sides.map(s => s.seconds).filter(Boolean)[0]; leave.hidden = !far().length; leave.lastChild.textContent = `Send the prompt and ${many(d.cases.length, 'case')} to ${list3(far().map(m => m.label))}`; count.textContent = `${many(all, 'reply').replace('replys', 'replies')}${each && !far().length ? `, about ${seconds(all * each)}` : ''}.`; };
    const tick = (set, id, label) => h('label', { class: 'tick' }, h('input', { type: 'checkbox', checked: picked[set].has(id), onchange: e => { picked[set][e.target.checked ? 'add' : 'delete'](id); told(); } }), h('span', {}, label)); turns.onchange = told; told();
    // The oldest version comes first: it is the one that the others are measured against.
    const go = async () => { if (!picked.versions.size || !picked.models.size) throw new Error('Pick at least one version and one model.'); if (far().length && !agree.checked) throw new Error('Tick that it may be sent, or pick a model on this computer.'); await start([...picked.models].flatMap(m => d.versions.filter(v => picked.versions.has(v.id)).reverse().map(v => ({ version: v.id, model: m }))), +turns.value, agree.checked); };
    sheet(w, 'What should be compared?', [], go, 'Start', { show: h('div', { class: 'form2' }, h('div', { class: 'may' }, h('b', {}, 'Versions'), d.versions.map(v => tick('versions', v.id, `Version ${v.n}, ${clock(v.made * 1000)}`))), h('div', { class: 'may' }, h('b', {}, 'Models'), list.models.map(m => tick('models', m.id, m.remote ? m.label : `${m.label}, on this computer`)), !list.models.length && h('button', { class: 'plain', type: 'button', onclick: () => launch('connections', { at: 'here' }) }, 'Get a model first')), h('label', {}, 'Ask each case', turns), leave, count) });
  }

  // The strips. Cases that both got right come first, then those that only one did, and those that nobody did.
  function strips(r) {
    const rows = r.rows.filter(x => x.sides.some(Boolean) || x.kept), good = (x, s) => r.blind ? x.pick === s : x.sides[s] ? x.sides[s].every(y => y.right) : null, open_ = rows.filter(x => x.sides.some(Boolean) && (!r.blind || x.pick !== null)).sort((a, b) => { const k = x => r.sides.map((_, s) => good(x, s) ? 0 : 1).join(''); return k(a) < k(b) ? -1 : k(a) > k(b) ? 1 : a.id - b.id; }), hidden = r.done - open_.length;
    return h('div', { class: 'strips' }, r.sides.map((s, i) => h('div', {}, h('b', {}, side(r, s)), h('span', { class: 'ticked', role: 'img', 'aria-label': `${s.right} of ${s.of} right` }, open_.map(x => h('i', { class: good(x, i) ? 'yes' : '', onpointerenter: e => tip(e, [x.input.slice(0, 160), r.blind ? '' : x.sides[i]?.[0].right ? 'Right' : x.sides[i]?.[0].why || ''].filter(Boolean)), onpointerleave: () => $('tip').hidden = true, onclick: () => { const c = d.cases.find(y => y.id === x.id); if (c) oneCase(c); } })), hidden > 0 && h('u', { style: `flex:${hidden}` }, i === 0 && `${hidden} kept back`)), h('span', { class: 'num' }, `${s.right} of ${s.of}`))));
  }

  // What it comes to, in one line
  const best = r => r.against.filter(x => x.says === 'better').sort((x, y) => y.gap - x.gap)[0] || r.against[0];
  function verdict(r) {
    const [a, ...others] = r.sides, against = best(r), b = against && r.sides[against.side];
    if (r.failed && !r.done) return ['No result.', r.failed];
    if (!others.length) return [`${a.right} of ${a.of} right.`, `${side(r, a)} with ${a.label}. On cases like these it is likely right between ${pct(a.lower)} and ${pct(a.upper)} of the time. Write a second version to see if it does better.`];
    if (r.blind && r.open.length) return ['Which is better?', `${many(r.open.length, 'pair')} to look at. You aren’t told which version wrote what.`];
    const used = r.done - r.fresh, onlyNew = used > 0 ? ` Only ${many(r.fresh, 'case')} count${r.fresh === 1 ? 's' : ''}, since this version was written after you saw what went wrong in the others.` : '';
    if (!b) return ['Not enough to tell.', `${side(r, others[0])} got ${others[0].right} of ${others[0].of} right, and ${side(r, a).toLowerCase()} got ${a.right}.${onlyNew} It takes at least ${r.few} that nobody looked at. Add some.`];
    const chance = against.p < .001 ? 'less than once in 1,000 tries' : `${Math.max(1, Math.round(against.p * 1000))} times in 1,000`, liked = r.blind ? 'was liked better in' : 'got the right answer in';
    if (against.says === 'better') return [`${side(r, b)} is better.`, `It alone ${liked} ${many(against.won, 'case')}, and ${side(r, a).toLowerCase()} alone ${against.lost ? against.lost : 'none'}. If both were equally good, that would happen ${chance}.${onlyNew}`];
    if (against.says === 'worse') return [`Keep ${named(a).toLowerCase()}.`, `${side(r, b)} got ${b.right} of ${b.of}, and ${side(r, a).toLowerCase()} got ${a.right}. That is more than chance.${onlyNew}`];
    return ['Too close to call.', against.won + against.lost === 0 ? `Both got the same ${r.blind ? 'cases' : 'cases right'}.${onlyNew}` : `${side(r, b)} did better on ${against.won} and worse on ${against.lost}. Chance does that too.${against.needed ? ` About ${Math.max(against.needed, r.fresh + 1).toLocaleString()} ${onlyNew ? 'cases that you haven’t looked at' : 'cases'} would show whether it is real.` : ''}${onlyNew}`];
  }

  // Two replies, side by side, in an order that chance decides and that stays while they are looked at.
  let turned = {}; const flip = (r, id) => turned[`${r.run}.${id}`] ??= crypto.getRandomValues(new Uint8Array(1))[0] < 128;
  function pairs(r) {
    const row = r.rows.find(x => x.id === r.open[0]); if (!row) return h('p', { class: 'none' }, 'All are compared.'); const order = flip(r, row.id) ? [1, 0] : [0, 1], say = s => tried(async () => { show(await askPrompts('pick', { id: d.id, run: r.run, case: row.id, side: s })); });
    return [h('p', {}, row.input), h('div', { class: 'blind' }, order.map((s, i) => h('div', {}, h('blockquote', {}, row.sides[s]?.[0].text ?? 'No reply'), button(i ? 'The right one is better' : 'The left one is better', () => say(s), '')))), h('p', { class: 'acts' }, button('They are equally good', () => say(-1), ''))];
  }

  function versions() {
    const last = d.versions[0], box = h('textarea', { rows: 12, maxLength: 20000, 'aria-label': 'The prompt' }), note = h('input', { placeholder: 'What did you change?', maxLength: 300, 'aria-label': 'What did you change?' }); box.value = sent ?? last.text; const go = h('button', { class: 'do main', type: 'button', disabled: true }), changed = () => { sent = box.value === last.text ? null : box.value; go.disabled = !sent; go.textContent = d.cases.length && modelNow() ? `Save it and compare with version ${last.n}` : 'Save it as a new version'; }; box.oninput = changed; changed();
    go.onclick = async () => { const got = await tried(() => askPrompts('write', { id: d.id, text: box.value, note: note.value })); if (!got) return; sent = null; d = got; const model = modelNow(); if (d.cases.length && model && !list.models.find(m => m.id === model)?.remote) { at.open(''); await start([{ version: last.id, model }, { version: got.versions[0].id, model }]); } else { show(got); compare(); } };
    return [box, h('p', { class: 'acts' }, note, go), d.versions.length > 1 && h('div', { class: 'older' }, d.versions.map(v => h('details', {}, h('summary', {}, h('b', {}, `Version ${v.n}`), h('span', {}, v.note || clock(v.made * 1000))), h('pre', {}, v.text), h('p', { class: 'acts' }, button('Copy', () => copy(v.text), ''), v !== last && button('Start from this one', () => { sent = v.text; at.open(''); at.open('versions'); }, '')))))];
  }

  function misses(r) {
    const kept = r.rows.filter(x => x.kept && !x.sides.some(Boolean)).length, rows = r.rows.filter(x => x.sides.some(all => all && !all.every(y => y.right)));
    return [r.why.some(x => x.length > 1) && h('dl', { class: 'reasons' }, r.sides.flatMap((s, i) => r.why[i].length ? [h('dt', {}, side(r, s)), h('dd', {}, r.why[i].map(([k, n]) => `${/^It says …/.test(k) ? 'Something else' : k.replace(/\.$/, '')} (${n})`).join(', '))] : [])),
      rows.length ? rows.map(x => h('div', { class: 'miss' }, h('p', {}, x.input.length > 400 ? `${x.input.slice(0, 400)}…` : x.input), h('p', { class: 'dim' }, `Right is ${wanted(x)}.`), h('div', { class: 'blind' }, x.sides.map((all, s) => all && !all.every(y => y.right) && replies(r, x, all, s))))) : h('p', { class: 'none' }, 'Nothing went wrong in the cases that are shown.'),
      kept > 0 && h('div', { class: 'miss' }, h('p', {}, `What was said to ${many(kept, 'case')} is kept back, so that they can judge the next version fairly.`), h('p', { class: 'acts' }, button('Show them all the same', async () => { const got = await tried(() => askPrompts('reveal', { id: d.id, run: r.run })); if (got) { show(got); toast('A new version won’t be judged by these any more. Add new cases for that.'); } }, '')))];
  }

  function cases() {
    const r = d.result, of = (c, i) => { const row = r?.rows.find(x => x.id === c.id); if (!row) return ''; const all = row.sides[i]; return all ? all.every(y => y.right) ? 'Right' : 'Wrong' : 'Kept back'; };
    return [r && r.done > 0 && !(r.blind && r.open.length) && strips(r), h('p', { class: 'acts' }, button('Add from Excel or CSV', fromFile, d.cases.length ? '' : 'main'), button('Write one', () => oneCase(), '')), !d.cases.length ? h('p', {}, 'The first column of the file is what the prompt gets, and the second one the right answer. With more columns, each is a field that the reply has to get right.') : grid([['What the prompt gets', c => c.input.length > 120 ? `${c.input.slice(0, 120)}…` : c.input, 'main'], ['Right answer', c => wanted(c) || h('span', { class: 'dim' }, 'None')], ...(r && !r.blind ? r.sides.slice(0, 3).map((s, i) => [side(r, s), c => of(c, i)]) : [])], d.cases, oneCase)];
  }

  function marking() {
    const way = h('select', { onchange: () => save_() }, [['', `Found from your answers: ${MARKING[d.way][0].toLowerCase()}`], ...Object.entries(MARKING).map(([k, [t]]) => [k, t])].map(([v, t]) => h('option', { value: v }, t))), words = h('input', { type: 'number', min: 1, max: 5000, value: d.rules.words || '', placeholder: 'No limit' }), never = h('input', { value: (d.rules.never || []).join(' | '), placeholder: 'as an AI | unfortunately' }), always = h('input', { value: (d.rules.always || []).join(' | '), placeholder: 'Best regards' }); way.value = d.own ? d.way : '';
    const list_ = i => i.value.split('|').map(x => x.trim()).filter(Boolean), save_ = async () => { const got = await tried(() => askPrompts('judge', { id: d.id, way: way.value || null, rules: { words: Math.round(+words.value) || undefined, never: list_(never), always: list_(always) } })); if (got) show(got); }; for (const i of [words, never, always]) i.onchange = save_;
    return [h('div', { class: 'form2' }, h('label', {}, 'What is a right answer?', way), h('p', { class: 'dim' }, `${MARKING[d.way][1]}. No model marks it. If a mark is wrong, open the case and say so.`), h('label', {}, 'At most this many words', words), h('label', {}, 'It must never say', never), h('label', {}, 'It must always say', always))];
  }

  const earlier = () => grid([['When', r => clock(r.at * 1000), 'main'], ['Compared', r => r.sides.map(s => side(r, s)).join(' and ')], ['', r => r.failed || (r.id === d.result?.run ? 'Shown now' : '')]], d.runs.filter(r => r.ended), r => { at.open(''); pick(d.id, r.id); });
  const costs = r => grid([['', s => side(r, s), 'main'], ['Right', s => `${s.right} of ${s.of}`, 'num'], ...(r.turns > 1 ? [['Not the same each time', s => s.wavers, 'num']] : []), ['One reply takes', s => s.seconds ? seconds(s.seconds) : '', 'num'], ['Tokens read', s => count(s.read), 'num'], ['Tokens written', s => count(s.wrote), 'num'], ...(r.sides.some(s => s.cost !== null) ? [['1,000 replies cost', s => s.cost === null ? 'No price known' : s.cost === 0 ? 'Nothing' : dollars(s.cost * 1000), 'num']] : [])], r.sides);

  function draw() {
    clearTimeout(timer); if (!list) return; const others = list.prompts.length > 1 && ['all', 'Your prompts', many(list.prompts.length, 'prompt'), '', () => grid([['Prompt', p => p.name, 'main'], ['Versions', p => p.versions, 'num'], ['Cases', p => p.cases, 'num'], ['Last tested', p => p.tried ? clock(p.tried * 1000) : '']], list.prompts, p => { at.open(''); sent = null; look(p.id); })];
    weigh(); if (!d) { at.say('Is the new prompt better?', 'Paste a prompt that you use, and a few cases with the right answer. Then you see whether a change makes it better, or only looks like it.', button('Paste a prompt', fresh, 'main')); return at.chapters([others]); }
    const r = d.result, now = d.now?.prompt === d.id ? d.now : null, model = modelNow(), last = d.versions[0], ready = d.cases.length > 0, remote = list.models.find(m => m.id === model)?.remote, left = now && now.done > 2 && (Date.now() / 1000 - now.began) / now.done * (now.of - now.done);
    if (now) { at.say(`${now.done} of ${now.of} replies.`, `The model is answering.${left ? ` About ${seconds(Math.max(1, left))} to go.` : ''} You can close this window.`, button('Stop', () => tried(() => askPrompts('stop')), '')); timer = setTimeout(watch, 1200); }
    else if (r) { const [word, line] = verdict(r), asks = r.blind && r.open.length > 0; at.say(word, line, asks ? button('Look at them', () => at.open('pairs'), 'main') : button('Change the prompt', () => at.open('versions'), 'main'), button('Compare others', compare, '')); }
    else at.say(ready ? `${many(d.cases.length, 'case')}, not tried yet.` : 'Now it needs cases.', ready ? `The prompt is “${d.name}”.` : 'What the prompt gets, and the right answer to it. Twenty are a good start.', ...(ready ? [button('Try it on them', () => model && !remote ? start([{ version: last.id, model }]) : compare(), 'main'), button('Compare', compare, '')] : [button('Add from Excel or CSV', fromFile, 'main'), button('Write one', () => oneCase(), '')]));
    const wrong = r && r.rows.filter(x => x.sides.some(all => all && !all.every(y => y.right))).length;
    at.chapters([r?.blind && r.open.length > 0 && ['pairs', 'Pick the better one', many(r.open.length, 'pair'), '', () => pairs(r), false, true], ['versions', 'The prompt', `Version ${last.n}${last.note ? `, ${last.note}` : ''}`, '', versions, true, true], ['cases', 'Cases', d.cases.length ? many(d.cases.length, 'case') : 'None yet', '', cases, false, true],
      r && !r.blind && ['misses', 'What went wrong', wrong ? many(wrong, 'case') : 'Nothing that is shown', '', () => misses(r), false, true], r && r.done > 0 && ['costs', 'Time and cost', r.sides.at(-1).seconds ? `${seconds(r.sides.at(-1).seconds)} for a reply` : '', '', () => costs(r), false, true], ['marking', 'How a reply is marked', MARKING[d.way][0], '', marking, true],
      d.runs.length > 1 && ['earlier', 'Earlier tests', many(d.runs.length, 'test'), '', earlier, false, true], others, ['more', 'More', 'Another prompt, or delete this one', '', () => h('p', { class: 'acts' }, button('Another prompt', fresh, ''), button('Delete this prompt', async () => { const got = await tried(() => askPrompts('remove', { id: d.id })); if (got) { list = got; d = null; at.open(''); draw(); toast('Deleted, with its cases and replies.'); } }, ''))]]);
  }
  async function look(id) { list = await api('/api/desk/prompts'); const to = id || list.now?.prompt || list.prompts[0]?.id; if (to) d = await askPrompts('look', { id: to }); else d = null; draw(); if (d?.now) watch(); if (wish) { const g = wish; wish = null; go(g); } }
  async function go(g) {
    if (!list) { wish = g; return; }
    if (g?.text) { const same = await tried(() => askPrompts('create', { text: g.text, name: g.name || '' })); if (same) { if (g.cases?.length) await tried(() => askPrompts('cases', { id: same.id, rows: g.cases })); await look(same.id); } }
    else if (g?.id) await look(g.id); else if (typeof g === 'string') at.open(g);
  }
  w.closed = (was => () => { clearTimeout(timer); was?.(); })(w.closed); look().catch(e => toast(e.message, true));
  return { show: at.root, update: () => {}, go };
}
