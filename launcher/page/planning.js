'use strict';
/* Planning: which work order runs when on which machine, what will be late and why, and whether a date can be promised.
   The order is worked out in engine/src/schedule.rs. Nothing here moves a machine. */
const WAYS_IN = { behind: 'It waits its turn', shared: 'It shares the machines', ahead: 'It goes first' };
const chanceOf = v => v == null ? 'Not known' : v >= .995 ? 'Sure' : v <= .005 ? 'No chance' : `${Math.round(v * 100)} of 100`;

function planning(w) {
  const at = standing(w, { label: 'The plan for the machines' }); let d, turn = 0, one = null, asked = null, answer = null;
  const dateOf = iso => near(iso.slice(0, 10)), job = id => S.work_orders.find(j => j.id === id), lacks = j => j.waits.map(x => x.material.toLowerCase());
  // Why a work order is late, in one line.
  const why = j => !j.late ? '' : j.due < nowDay() ? 'Already overdue' : j.alone_late ? j.waits.length ? `Waits for ${list3(lacks(j))}` : 'Too much work for the time that is left' : 'Other work is in front of it';

  // Every step on its machine. Hours in which nobody works are left out, so that the bars show work and not nights.
  function board() {
    const last = d.steps.reduce((m, s) => s.end > m ? s.end : m, d.now), open = d.open.filter(o => o[0] < last), width = o => (new Date(o[1]) - new Date(o[0])) / 6e4, all = Math.max(1, sumOf(open, width)), place = iso => { let sum = 0; for (const o of open) { if (iso >= o[1]) sum += width(o); else { if (iso > o[0]) sum += (new Date(iso) - new Date(o[0])) / 6e4; break; } } return sum / all * 100; };
    const days = [...new Set(open.map(o => o[0].slice(0, 10)))], every = Math.ceil(days.length / 10), bad = new Set(d.jobs.filter(j => j.late).map(j => j.id));
    return h('div', { class: 'gantt' }, h('p', { class: 'key' }, h('span', {}, h('i', { class: 'one' }), 'In time'), h('span', {}, h('i', { class: 'two' }), 'Will be late')), h('div', { class: 'lanes' }, d.machines.flatMap(m => [h('span', {}, h('img', { src: photo('machines', `${m.name} ${m.kind}`) || thing('gear'), alt: '' }), m.name), h('div', { class: 'lane' },
      days.map(x => h('i', { class: 'dayline', style: `left:${place(`${x}T00:00`)}%` })), m.stopped && h('i', { class: 'blank', title: `Stopped: ${m.stopped}`, style: `width:${place(d.steps.filter(s => s.on === m.name).reduce((a, s) => s.begin < a ? s.begin : a, m.until))}%` }),
      d.steps.filter(s => s.on === m.name).map(s => { const x = place(s.begin), wide = Math.max(.3, place(s.end) - x); return h('button', { ...told([`${s.name}, work order ${s.job}`, s.product, `${capital(atTime(s.begin))} to ${atTime(s.end)}`]), class: `${bad.has(s.job) ? 'open' : ''}${one && one !== s.job ? ' off' : ''}`, style: `left:${x}%;width:calc(${wide}% - 2px)`, onclick: () => { one = one === s.job ? null : s.job; paint(); } }, wide > 3 ? s.job : ''); }))]),
      h('span'), h('div', { class: 'when' }, days.map((x, i) => i % every ? '' : h('small', { style: `left:${place(`${x}T00:00`)}%` }, x === nowDay() ? 'Today' : near(x))))),
      h('p', { class: 'dim next' }, one ? `Only work order ${one} is lit. Pick it again to see all of them.` : 'Pick a bar to follow its work order from machine to machine. Nights and days off are left out.'));
  }

  const orders = () => [grid([['', j => h('img', { class: 'thumb', src: good(j.product), alt: '' }), 'pic'], ['Work order', j => h('span', { class: 'firm' }, h('b', {}, `${j.id}, ${j.product}`), h('small', {}, why(j) || `${j.quantity - j.good} to make`)), 'main'], ['Needed by', j => dateOf(j.due), 'date'], ['Will be done', j => h('span', { class: j.late ? 'bad' : '' }, dateOf(j.end)), 'date'], ['Safe to promise', j => j.safe ? dateOf(j.safe) : 'Not known', 'date'], ['In time?', j => h('span', { class: j.chance != null && j.chance < .5 ? 'bad' : '' }, chanceOf(j.chance)), 'num'], ['Holds', j => j.money ? round(j.money) : '', 'num hide']], [...d.jobs].sort((a, b) => a.due.localeCompare(b.due)), j => { one = j.id; at.open('board'); }),
    h('p', { class: 'dim next' }, '“Safe to promise” is the day by which it is done 9 times of 10. That comes from how long your own runs took and how often machines stopped.')];

  function holds() {
    const rows = [...d.machines].sort((a, b) => (b.saves || 0) - (a.saves || 0) || b.load - a.load), first = rows[0];
    return [first?.saves > .02 && h('p', { class: 'word' }, `${first.name} holds everything up. If it were a tenth quicker, ${inPercent(first.saves)} of the lateness would be gone.`),
      grid([['Machine', m => h('span', { class: 'firm' }, h('b', {}, m.name), h('small', {}, m.stopped ? `Stopped: ${m.stopped}` : m.kind)), 'main'], ['Work for it', m => hours(m.load), 'num'], ['Busy until', m => m.load ? capital(atTime(m.until)) : 'Free', 'date'], ['A tenth quicker takes off', m => m.saves == null ? '' : m.saves < .005 ? 'Nothing' : `${inPercent(m.saves)} of the lateness`, 'num']], rows, m => launch('production', { find: m.name })),
      h('p', { class: 'dim next' }, 'A machine that is busy isn’t always the one that holds the others up. So the plan was made again for each machine, a tenth quicker, to see what it changes. Time saved anywhere else changes no date.')];
  }

  function trust() {
    const c = d.check, rule = d.jobs.filter(j => j.rule_late).length, now = d.jobs.filter(j => j.late).length, worth = k => sumOf(d.jobs, j => Math.max(0, daysTo(j.due, j[k].slice(0, 10))) * (j.money || 1));
    return [c && part('How long work takes', '', h('p', {}, `Before each of the last ${c.of.toLocaleString()} runs, the times of the runs before it gave a range that should hold 8 of 10. It held ${c.inside.toLocaleString()}, which is ${inPercent(c.inside / c.of)}.`)),
      part('Which work comes first', '', h('p', {}, `Most companies start what is due first. That way ${many(rule, 'work order')} would be late, and with this plan ${many(now, 'is', 'are')}.${worth('end') < worth('rule') ? ' Work that customers wait for counts more than work for the shelf.' : ''}`)),
      part('What it doesn’t know', '', h('p', {}, 'Who is ill, what a person knows about a job, and anything that nobody has recorded. It is a proposal. You decide what runs.'))];
  }

  const work = async () => { try { answer = await api('/api/desk/promise', asked); paint(); } catch (x) { toast(x.message, true); } };
  // One more job, tried in three ways against all the work that is there.
  function promise() {
    const product = h('input', { list: 'made', required: true, value: asked?.product || (S.products.length === 1 ? S.products[0].name : ''), placeholder: S.products[0]?.name || '' }), names = h('datalist', { id: 'made' }, S.products.map(p => h('option', { value: p.name }))), many_ = h('input', { type: 'number', min: 1, required: true, value: asked?.quantity || '' }), by = h('input', { type: 'date', required: true, min: nowDay(), value: asked?.day || '' });
    const go = async e => { e.preventDefault(); const b = e.submitter; b.disabled = true; asked = { product: product.value.trim(), quantity: +many_.value, day: by.value }; await work(); b.disabled = false; };
    return [h('form', { class: 'wanted', onsubmit: go }, h('label', {}, 'Product', product, names), h('label', {}, 'How many', many_), h('label', {}, 'By', by), h('button', { class: 'do main' }, 'Can we?')), answer && reply()];
  }
  function reply() {
    const a = answer.asked, lost = x => x.others.filter(o => o.is < o.was - .1), ways = answer.ask, fine = ways.filter(x => x.chance == null ? !x.late : x.chance >= .9), best = fine.find(x => !lost(x).length) || fine[0], soon = [...ways].sort((x, y) => lost(x).length - lost(y).length || (x.safe || x.end).localeCompare(y.safe || y.end))[0];
    const what = `${a.quantity} × ${a.product}`, stock = a.free ? `${a.free} are free in stock, so ${a.make} have to be made. ` : '', needs = a.waits.length ? `${capital(list3(a.waits.map(x => x.material.toLowerCase())))} ${a.waits.length > 1 ? 'have' : 'has'} to be ordered first. ` : '';
    // The longest wait or run on the way to its end. Where all three ways end on one day, going first doesn't help, and the same thing says why.
    const shown = best || soon, sets = [...shown?.sets || []].sort((x, y) => y.time - x.time)[0], same = new Set(ways.map(x => (x.safe || x.end).slice(0, 10))).size === 1;
    const because = !sets ? '' : sets.what === 'material' ? `The date hangs on ${list3(sets.material.map(m => m.toLowerCase()))}: nothing can start before ${dateOf(sets.until)}. ` : sets.what === 'machine' ? sets.stopped ? `The date hangs on ${sets.machine}, which is stopped: ${sets.stopped}. ` : `The date hangs on ${sets.machine}, which has other work until ${atTime(sets.until)}. ` : `The date hangs on ${sets.machine}, which needs ${hours(sets.time)} for this alone. `;
    const free = a.off?.length ? `Nobody works on ${list3(a.off.map(o => o.first === o.last ? `${dateOf(o.first)} (${o.name})` : `${dateOf(o.first)} to ${dateOf(o.last)} (${o.name})`))}. ` : '';
    if (!a.make) return [h('p', { class: 'word' }, `Yes. All ${a.quantity} are in stock, and no order waits for them.`)];
    return [h('p', { class: 'word' }, best ? `Yes, by ${dateOf(a.day)}${lost(best).length ? `, but ${list3(lost(best).map(o => `work order ${o.id}`))} would likely be late for it` : best.way === 'behind' ? ', without moving any other work' : best.way === 'ahead' ? ', if it goes first' : ', if it goes in between the other work'}.` : `No. ${what} can’t safely be done by ${dateOf(a.day)}. You could promise ${dateOf(soon.safe || soon.end)}.`), h('p', {}, because + (same && sets && sets.what !== 'machine' ? 'Going first wouldn’t make it sooner.' : '')), h('p', { class: 'dim', style: 'margin-bottom:14px' }, stock + needs + free),
      grid([['How', x => WAYS_IN[x.way], 'main'], ['Done', x => dateOf(x.end), 'date'], ['Safe to promise', x => x.safe ? dateOf(x.safe) : 'Not known', 'date'], ['In time?', x => chanceOf(x.chance), 'num'], ['Who waits for it', x => lost(x).length ? h('span', { class: 'bad' }, lost(x).map(o => `Work order ${o.id}, ${o.product}: ${chanceOf(o.was).toLowerCase()} before, ${chanceOf(o.is).toLowerCase()} after${o.money ? `. ${round(o.money)} hang on it` : ''}`).join('. ')) : 'Nobody', '']], ways),
      h('p', { class: 'acts next' }, button('Plan it', () => jobForm(w, { product: a.product, quantity: a.make, due: a.day }), best ? 'main' : ''), h('span', { class: 'dim' }, `${what} are worth ${round(a.money)}.`))];
  }

  async function load() { const mine = ++turn; let got; try { got = await api('/api/desk/planned'); } catch (e) { got = { trouble: e.message }; } if (mine !== turn || !w.el.isConnected) return; d = got; paint(); }
  function paint() {
    at.picture(thing('punch'), 'A time clock');
    if (!d) return at.say('Working out what runs when…');
    const missing = (head, text, ...acts) => { at.say(head, text, ...acts); at.row(); at.chapters([]); };
    if (d.trouble) return missing('The plan couldn’t be made.', d.trouble, button('Try again', load, 'main'));
    if (!d.hours.length) return missing('When does the company work?', 'A plan needs the working hours, and the steps that each product goes through.', button('Enter a shift', () => hoursForm(w), 'main'), S.company.sample && button('Add example records', examples, ''));
    if (!d.jobs.length) return missing(d.without.length ? 'How are these made?' : 'Nothing has to be made.', d.without.length ? `${list3([...new Set(d.without.map(x => x.product))])} can’t be planned until someone writes down the steps.` : 'Every work order is finished.', d.without.length ? button('Write down the steps', () => launch('production', { product: d.without[0].product }), 'main') : button('New work order', () => jobForm(w), 'main'));
    const behind = d.jobs.filter(j => j.late), first = [...d.machines].sort((a, b) => (b.saves || 0) - (a.saves || 0))[0], worst = [...behind].sort((a, b) => b.money - a.money || a.due.localeCompare(b.due))[0];
    at.say(behind.length ? `${behind.length} of ${many(d.jobs.length, 'work order')} will be late.` : 'Every work order will be done in time.', behind.length ? `${first?.saves > .02 ? `${first.name} holds up the most.` : `${worst.product} can’t be done by ${dateOf(worst.due)}, even if it goes first.`}${d.without.length ? ` ${many(d.without.length, 'work order')} can’t be planned, because nobody has written down the steps.` : ''}` : `The last one is done ${atTime(d.jobs.reduce((m, j) => j.end > m ? j.end : m, ''))}.`,
      button('Can we promise…?', () => at.open('promise'), 'main'), button('What runs next', () => launch('production', { at: 'next' }), ''));
    at.chapters([['board', 'What runs when', `Until ${dateOf(d.jobs.reduce((m, j) => j.end > m ? j.end : m, ''))}`, '', board, false, true], ['jobs', 'Work orders', behind.length ? `${behind.length} late` : 'All in time', behind.length && 'bad', orders, false, true], ['machines', 'What holds it up', first?.saves > .02 ? first.name : 'No machine', '', holds, false, true],
      ['promise', 'Can we promise…?', answer ? `${answer.asked.quantity} × ${answer.asked.product}` : 'Try a date', '', promise, false, true], ['trust', 'Can I trust it?', d.check ? `Held ${inPercent(d.check.inside / d.check.of)} of past runs` : 'Too few runs yet', '', trust]]);
    at.row([...d.jobs].sort((a, b) => b.late - a.late || a.due.localeCompare(b.due)).slice(0, 8).map(j => h('button', { type: 'button', ...on('job', job(j.id)), onclick: () => { one = j.id; at.at === 'board' ? paint() : at.open('board'); } }, h('img', { src: good(j.product), alt: '', draggable: false }), h('b', {}, j.product), h('span', { class: j.late ? 'bad' : '' }, `${dateOf(j.end)}, ${j.late ? `${many(daysTo(j.due, j.end.slice(0, 10)), 'day')} late` : 'in time'}`))));
  }
  const examples = async () => { try { toast((await api('/api/desk/example', { making: true })).done); await refresh(); } catch (e) { toast(e.message, true); } };
  return { show: at.root, update() { paint(); load(); }, go: k => { if (k.product) { asked = { product: k.product, quantity: k.quantity, day: k.day }; answer = null; at.open('promise'); if (k.quantity && k.day) work(); } else if (k.at || k.find) at.open(k.at || k.find); } };
}
