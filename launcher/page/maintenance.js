'use strict';
/* Maintenance: which machine breaks down how often, what comes with age and what by chance, and how many spares to keep.
   The records are the stops, the sums are in engine/src/upkeep.rs. */
const COMES = { wear: 'With age', chance: 'By chance, at any age', early: 'Soon after the last repair', few: 'Too few to say' };
const hoursOf = v => v == null ? '' : v < 1 ? `${Math.round(v * 60)} min` : `${v.toLocaleString(undefined, { maximumFractionDigits: v < 10 ? 1 : 0 })} h`;

function maintenance(w) {
  const at = standing(w, { label: 'Machines' }); let d, turn = 0, spare = null;
  const send = async body => { d = await api('/api/desk/upkeep', body); paint(); }, none = text => h('p', { class: 'none' }, text);
  const every = m => m.between == null ? `Over ${hoursOf(m.low)}` : hoursOf(m.between), faults = () => d.kinds.filter(k => k.fault);
  const price = k => sheet(w, `What does “${k.reason}” cost?`, [['planned', 'Changing the part in time, with the work', { required: true, inputMode: 'decimal', value: k.costs?.[0] ?? '' }], ['broken', 'A breakdown, with the time that it costs', { required: true, inputMode: 'decimal', value: k.costs?.[1] ?? '' }]], v => send({ reason: k.reason, planned: +v.planned.replace(',', '.'), broken: +v.broken.replace(',', '.') }), 'Save');

  const machines = () => [grid([['Machine', m => m.name, 'main'], ['Runs between breakdowns', every, 'num'], ['Likely between', m => m.between == null ? '' : `${hoursOf(m.low)} and ${hoursOf(m.high)}`, 'num hide'], ['A repair takes', m => hoursOf(m.repair), 'num'], ['Ready', m => m.ready == null ? '' : share(m.ready), 'num'], ['Breakdowns', m => m.times || '', 'num'], ['', m => m.stands ? mark('bad', m.stands) : '', 'state']], [...d.machines].sort((a, b) => b.times - a.times)),
    h('p', { class: 'dim next' }, `Since ${near(d.since)}, counted in ${d.shifts ? 'hours of your shifts' : 'all hours of the day, since no shifts are set'}. Few breakdowns leave a wide range.`)];
  const kinds = () => faults().length ? [grid([['Breakdown', k => k.reason, 'main'], ['How it comes', k => k.more ? [`${COMES[k.state]}, `, mark('bad', 'more often lately')] : COMES[k.state]], ['Times', k => k.times, 'num'], ['Time lost', k => hoursOf(k.lost), 'num'], ['On', k => k.on.join(', '), 'hide'], ['Change after', k => k.change ? `${hoursOf(k.change.from)} to ${hoursOf(k.change.to)}` : k.costs ? 'Not early' : '', 'num'], ['', k => button('What it costs', () => price(k)), 'acts stay']], faults()),
    h('p', { class: 'dim next' }, 'Changing a part early only pays when it wears out. With the two costs, Mellobell says after how many hours of running that is cheapest. It takes each repair as a new start.')] : [none('No breakdown was noted.')];
  const counted = () => [h('div', { class: 'ticks' }, d.kinds.map(k => h('label', { class: 'tick' }, h('input', { type: 'checkbox', checked: k.fault || null, onchange: e => { e.target.disabled = true; send({ reason: k.reason, fault: e.target.checked }).catch(x => { toast(x.message, true); paint(); }); } }), h('span', {}, k.reason, ' ', h('small', { class: 'dim' }, many(k.times, 'time')))))), h('p', { class: 'dim next' }, 'Tick what is a breakdown. Setting up or waiting for material says nothing about a machine.')];
  const ask = () => sheet(w, 'How many should be kept?', [['needed', 'How many were needed', { type: 'number', min: 0, required: true }], ['days', 'In how many days', { type: 'number', min: 1, required: true, value: 365 }], ['wait', 'Days until a new one arrives', { type: 'number', min: 1, required: true }], ['price', 'Price of one', { inputMode: 'decimal', required: true }], ['down', 'What a day without it costs', { inputMode: 'decimal', required: true }]], async v => { spare = await api('/api/desk/upkeep', Object.fromEntries(Object.entries(v).map(([k, x]) => [k, +String(x).replace(',', '.')]))); at.open('spares'); paint(); }, 'Work it out');
  const spares = () => [spare ? [h('p', { class: 'word' }, spare.keep ? `Keep ${spare.keep}.` : 'Keep none. Order one when it is needed.'), grid([['Kept', l => l.n, 'main'], ['One is there when needed', l => share(l.there), 'num'], ['Cost in a year', l => round(l.cost), 'num'], ['', l => l.n === spare.keep ? mark('ok', 'Cheapest') : '', 'state']], spare.levels.map((l, n) => ({ ...l, n }))), h('p', { class: 'dim next' }, 'Keeping one costs a fifth of its price a year here. How often it is needed is only known from what was seen, and that doubt is counted in.')] : none('Say how often a part was needed and how long a new one takes.'), h('p', { class: 'acts next' }, button(spare ? 'Another part' : 'Work out a part', ask, 'main'))];

  function paint() {
    at.picture(thing('drill'), 'A torque wrench with its sockets');
    if (!d) return at.say('Looking at every stop…');
    if (d.trouble) { at.say('That couldn’t be worked out.', d.trouble, button('Try again', load, 'main')); at.row(); return at.chapters([]); }
    if (!d.kinds.length) { at.say('No machine has stopped yet.', 'Note a stop in Production with its reason. From three breakdowns of a kind on, Mellobell says whether it comes with age.', button('Open Production', () => launch('production'), 'main')); at.row(); return at.chapters([['spares', 'Spare parts', spare ? `Keep ${spare.keep}` : 'How many to keep', '', spares]]); }
    const all = faults(), more = all.find(k => k.more), old = all.find(k => k.state === 'wear'), worst = [...d.machines].sort((a, b) => b.times - a.times)[0];
    const [head, text] = more ? [`“${more.reason}” happens more often lately.`, `${many(more.times, 'time')} on ${more.on.join(', ')}, and more towards the end than chance explains.`] : old ? [`“${old.reason}” comes with age.`, old.change ? `Changing the part after ${hoursOf(old.change.from)} to ${hoursOf(old.change.to)} of running costs least.` : `Half of the parts last ${hoursOf(old.half)}. Say what a change and a breakdown cost, and Mellobell says when to change.`]
      : worst?.times ? [`${worst.name} breaks down most.`, `About every ${hoursOf(worst.between)} of running. Nothing shows that it comes with age, so changing parts early would only cost money.`] : ['No machine broke down.', 'All stops were for something else.'];
    at.say(head, text, more || old ? button('See it', () => at.open('kinds'), 'main') : button('See every machine', () => at.open('machines'), 'main'), button('Spare parts', () => at.open('spares'), ''));
    at.chapters([['machines', 'Every machine', worst?.times ? `${worst.name}: ${worst.times}` : 'None broke down', '', machines, false, true], ['kinds', 'What breaks', all[0]?.reason || 'Nothing', more && 'bad', kinds, false, true], ['spares', 'Spare parts', spare ? `Keep ${spare.keep}` : 'How many to keep', '', spares, false, true], ['counted', 'What counts', `${all.length} of ${d.kinds.length} reasons`, '', counted]]);
    at.row();
  }
  async function load() { const mine = ++turn; let got; try { got = await api('/api/desk/upkeep'); } catch (e) { got = { trouble: e.message }; } if (mine !== turn) return; d = got; paint(); }
  paint(); load();
  return { show: at.root, update() { load(); }, go: k => { if (k.at) at.open(k.at); } };
}
