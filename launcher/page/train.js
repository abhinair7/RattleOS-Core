'use strict';
/* A model that learns to predict one column of a table. It is judged on rows that it never saw. */
const LEARNS = ['number', 'whole', 'yes', 'choice'];
const percent = (n, of) => `${Math.round(100 * n / of)}%`;

function trained(w, { base, table, look }) {
  const box = h('div', { class: 'body' }), can = table.columns.filter(c => LEARNS.includes(c.kind)), ask = (what, more) => askBase(what, { id: base.id, table: table.name, ...more });
  const mine = () => base.models.filter(m => m.table === table.name); let now = mine()[0], fresh = !now;
  const good = v => typeof v === 'number' ? v.toLocaleString(undefined, { maximumSignificantDigits: 4 }) : v;
  const WAYS = { best: 'The better of both', trees: 'Decision trees', network: 'Neural network' };
  const learn = async (target, skip = [], way = 'best', together = null) => { const m = await ask('train', { target, skip, way, together }); base.models = m.models; now = m; fresh = false; draw(); };
  function start() {
    const target = h('select', { 'aria-label': 'What to predict' }, can.map(c => h('option', {}, c.name))), skip = new Set(), way = h('select', {}, Object.entries(WAYS).map(([id, name]) => h('option', { value: id }, name))), together = h('select', {}); target.value = can.findLast(c => c.kind === 'yes')?.name || can.at(-1)?.name;
    const others = h('div', { class: 'ticks' }), fill = () => { skip.clear(); together.replaceChildren(h('option', { value: '' }, 'Nothing'), ...table.columns.filter(c => c.name !== target.value).map(c => h('option', { value: c.name }, c.name))); together.value = table.columns.find(c => c.name !== target.value && /^(donor|patient|subject|animal|batch|lot|plate|site)\b/i.test(c.name))?.name || ''; others.replaceChildren(...table.columns.filter(c => c.name !== target.value).map(c => h('label', { class: 'tick' }, h('input', { type: 'checkbox', checked: true, onchange: e => e.target.checked ? skip.delete(c.name) : skip.add(c.name) }), c.name))); }; target.onchange = fill; fill();
    if (!can.length) return h('div', { class: 'lean' }, h('h1', {}, 'Nothing here can be predicted yet'), h('p', {}, 'A model can predict a number, yes or no, or one of a list. Add such a column first.'));
    const go = button('Train', oops(async () => { go.textContent = 'Learning…'; try { await learn(target.value, [...skip], way.value, together.value || null); } finally { go.textContent = 'Train'; } }), 'main');
    return h('div', { class: 'lean' }, h('h1', {}, 'What do you want to know in advance?'), h('p', {}, `Pick a column of ${table.name}. The model learns from the other columns, here on this computer, and is then tested on rows that it never saw.`), h('div', { class: 'ends', style: 'justify-content:start' }, target, go),
      h('details', {}, h('summary', { class: 'dim' }, 'More choices'), h('div', { class: 'try', style: 'margin:12px 0' }, h('label', {}, 'Method', way), h('label', {}, 'Keep together in the test', together)), h('p', { class: 'dim' }, 'Rows from one donor, patient or batch are alike. Kept together, the test shows how the model does on new ones.'), h('p', { class: 'dim', style: 'margin:8px 0' }, 'Untick anything that you only know afterwards.'), others));
  }
  function report(m) {
    const right = percent(1 - m.error, 1), plain = percent(1 - m.simple, 1);
    const head = !m.better ? `It can’t predict ${m.target} from these columns` : m.amount ? `Off by ${good(m.error)} on average` : `Right ${right} of the time`;
    const than = m.amount ? `Always guessing ${good(m.guess)} would be off by ${good(m.simple)}.` : `Always answering “${m.guess}” would be right ${plain} of the time.`;
    return h('div', { class: 'lean' }, h('p', {}, `Predicts ${m.target}${m.way ? `, with ${m.way === 'network' ? 'a neural network' : 'decision trees'}${m.compared ? ', which did better' : ''}` : ''}`), h('h1', {}, head), h('p', {}, `Tested on ${m.together ? `${many(m.tested, 'row')} whose ${m.together} it never saw, out` : m.newest ? `the newest ${many(m.tested, 'row')}` : many(m.tested, 'row')} of ${m.rows.toLocaleString()}${m.together ? '' : ', which it never learned from'}. ${than}${m.better ? '' : ` The model ${m.amount ? `was off by ${good(m.error)}` : `was right ${right}`}, so the difference can be chance.`}`),
      m.leak && h('div', { class: 'note bad' }, h('span', {}, `${m.leak} alone gives the answer away. If it’s only filled in afterwards, leave it out.`), button(`Train without ${m.leak}`, oops(() => learn(m.target, [m.leak], m.compared ? 'best' : m.way, m.together)), '')),
      m.flagged && m.better && h('p', {}, `It said yes ${many(m.flagged.said, 'time')}, and ${m.flagged.right} were right. There were ${m.flagged.all} in all, so it missed ${m.flagged.all - m.flagged.right}.`),
      m.better && [h('h2', {}, 'What it goes by'), h('div', { class: 'weigh' }, m.matters.slice(0, 8).flatMap(x => [h('span', {}, x.name), h('i', { style: `--fit:${100 * x.share / (m.matters[0].share || 1)}%`, title: `${x.name}: ${percent(x.share, 1)}` }), h('span', { class: 'num' }, percent(x.share, 1))])), attempt(m)],
      m.left.length > 0 && h('p', {}, `Left out: ${m.left.map(l => `${l.name} (${l.why[0].toLowerCase()}${l.why.slice(1)})`).join(', ')}.`));
  }
  function attempt(m) {
    const inputs = {}, said = h('p', { class: 'said-so', 'aria-live': 'polite' }), open = h('div'); const fields = m.matters.map(x => table.columns.find(c => c.name === x.name)).filter(Boolean);
    const words = p => p.sure == null ? good(p.guess) : `${p.guess} (${percent(p.sure, 1)} sure)`;
    const field = c => inputs[c.name] = c.kind === 'yes' || c.kind === 'choice' ? h('select', {}, h('option', { value: '' }, 'Not known'), (c.kind === 'yes' ? ['yes', 'no'] : c.choices).map(x => h('option', { value: x }, x))) : h('input', { type: c.kind === 'date' ? 'date' : 'text', placeholder: 'Not known' });
    const form = h('form', { class: 'design', onsubmit: oops(async e => { e.preventDefault(); said.textContent = ''; const p = await ask('predict', { model: m.id, values: Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.value || null])) }); said.textContent = `${m.target}: ${words(p)}`; }) }, h('div', { class: 'try' }, fields.map(c => h('label', {}, c.name, field(c)))), h('div', {}, h('button', { class: 'do main' }, 'Predict')), said);
    const latest = oops(async () => { const r = await askBase('rows', { id: base.id, table: table.name, limit: 1, from: Math.max(0, table.rows - 1) }); table.columns.forEach((c, i) => { const v = r.rows[0]?.[i + 1]; if (inputs[c.name]) inputs[c.name].value = v == null ? '' : v === true ? 'yes' : v === false ? 'no' : v; }); }); latest();
    const gaps = button(`Predict the rows without ${m.target}`, oops(async () => { const r = await ask('predict', { model: m.id }); open.replaceChildren(r.open.length ? grid([['Row', p => p.id, 'id'], [m.target, words, 'main']], r.open) : h('p', { class: 'dim' }, `Every row already has a value for ${m.target}.`)); }), '');
    return [h('h2', {}, 'Try it'), form, h('div', {}, gaps), open];
  }
  function draw() {
    const all = mine(); box.replaceChildren(...[fresh ? start() : report(now), !fresh && h('div', { class: 'lean', style: 'padding-top:0' }, h('div', { class: 'ends', style: 'justify-content:start' }, button('Train another', () => { fresh = true; draw(); }, ''), button('Train again on today’s rows', oops(() => learn(now.target, (now.matters && table.columns.filter(c => c.name !== now.target && !now.matters.some(x => x.name === c.name) && !now.left.some(x => x.name === c.name)).map(c => c.name)) || [], now.compared === false ? now.way : 'best', now.together)), ''))),
      all.length > (fresh ? 0 : 1) && h('div', { class: 'lean', style: 'padding-top:0' }, h('h2', {}, 'Models from this table'), grid([['Predicts', m => h('button', { class: 'see', onclick: () => { now = m; fresh = false; draw(); } }, m.target), 'main'], ['Trained', m => new Date(m.id.replace(/^(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d).*/, '$1-$2-$3T$4:$5:$6')).toLocaleString()], ['Result', m => !m.better ? 'No better than guessing' : m.amount ? `Off by ${good(m.error)}` : `Right ${percent(1 - m.error, 1)}`], ['', m => button('Remove', oops(async () => { base.models = (await ask('drop model', { model: m.id })).models; if (now?.id === m.id) { now = mine()[0]; fresh = !now; } draw(); })), 'acts stay']], all))].filter(Boolean));
  }
  draw(); return box;
}
