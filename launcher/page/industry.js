'use strict';
/* Where AI pays: a company says what it does, and sees which few connections open the most value for it, in which order, and how it
   finds out whether that is true. The plan is worked out in engine/src/reach.rs from the files in trades/. No AI is asked. */
const FIELDS = { hvac: 'dial', buildings: 'switch', construction: 'helmet', energy: 'turbine', making: 'gear', space: 'anemometer', compute: 'gpu', money: 'safe', selling: 'scales', moving: 'container', land: 'wheat', care: 'clipboard', professional: 'binder', leisure: 'bell', property: 'keys', public: 'badge' };
const HOWS = { rule: ['A fixed rule', 'No AI. It does the same thing each time.'], table: ['One shared table', 'No AI. At your size, that is enough.'], calculation: ['A calculation', 'No AI. The same numbers always give the same answer.'], search: ['Search', 'It finds what was written down before, and shows where.'], forecast: ['A forecast', 'It learns from your own past, and says how sure it is.'], model: ['A language model', 'It reads and drafts. A person checks each one.'], agent: ['An agent', 'It looks things up by itself, and may change nothing.'] };

const NUMBER = ['', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine'];
function industry(w) {
  const at = standing(w, { label: 'Where AI pays' }), shown = h('div', { class: 'body' }); let d, turn = 0, one = null, area = null, picked = [], listed = false, tried = {}, said = '';
  const cash = v => { const n = Math.abs(v), p = n < 100 ? 1 : 10 ** (Math.floor(Math.log10(n)) - 1); return new Intl.NumberFormat(undefined, { style: 'currency', currency: S.company.currency, maximumFractionDigits: 0 }).format(Math.round(v / p) * p); };
  const lower = s => s[0].toLowerCase() + s.slice(1), idea = id => d.plan.ideas.find(i => i.id === id), base = id => d.plan.bases.find(b => b.id === id), from = ([name, url]) => h('a', { href: url, target: '_blank', rel: 'noreferrer' }, name);
  const sure = v => v > .985 ? 'Nearly sure' : `${Math.round(v * 100)} of 100`, near2 = b => b.short || b.name;
  const send = async body => { try { d = await api('/api/desk/industry', body); one = null; paint(); return true; } catch (e) { toast(e.message, true); return false; } };
  const show = v => v.unit === 'money' ? cash(v.value) : v.unit === 'share' ? `${+(v.value * 100).toFixed(1)}%` : v.value < 10 && v.value % 1 ? String(+v.value.toFixed(1)) : (+v.value.toPrecision(v.said ? 12 : 2)).toLocaleString();
  const rough = (a, b, unit) => `${show({ value: a, unit })} to ${show({ value: b, unit })}`;

  // Before a company has said what it does.
  function ask() {
    const say = async text => { said = text; if (await send({ do: 'say', text }) && d.unknown) toast('No industry was heard in that. Say it in other words, or pick one below.', true); };
    const q = question({
      src: thing('dial'), head: 'What does your company do?', text: 'It works out where AI would pay for you, what your IT team should connect first, and how you find out if it’s true.',
      hint: 'We cool data centers with 60 technicians', label: 'What your company does', go: say, does: h('button', { class: 'do main' }, 'Show me'), more: [button('The official list', () => { listed = true; paint(); }, '')],
      picks: d.fields.map(f => [f.name, f.line, () => { area = f.id; picked = []; paint(); }]),
    });
    q.root.classList.add('trades'); q.box.value = said; return q.root;
  }
  // One line of work with what it means, to tick. The same list picks them at the start and changes them later.
  const tick = (l, on, go) => h('label', {}, h('input', { type: 'checkbox', checked: on, onchange: e => go(e.target.checked) }), h('span', {}, h('b', {}, l.name), h('small', {}, l.does)));
  function choose() {
    const f = d.fields.find(f => f.id === area), go = button('Work it out', () => send({ do: 'lines', lines: picked }), 'main'), able = () => { go.disabled = !picked.length; };
    able(); return h('div', { class: 'body report sectors pick' }, h('p', { class: 'acts' }, button('Back', () => { area = null; paint(); }, '')), h('div', {}, h('h3', { class: 'big' }, f.name), h('p', { class: 'lead' }, 'What of this do you do? You can pick several.')), h('div', { class: 'works' }, f.lines.map(l => tick(l, picked.includes(l.id), on => { picked = on ? [...picked, l.id] : picked.filter(x => x !== l.id); able(); }))), h('div', { class: 'acts next' }, go));
  }
  function list() {
    const area = c => d.industries.find(i => i.code.includes('-') ? +c.slice(0, 2) >= +i.code.slice(0, 2) && +c.slice(0, 2) <= +i.code.slice(3) : i.code === c.slice(0, 2)), sectors = d.industries.filter(i => i.code.includes('-') || i.code.length === 2);
    return h('div', { class: 'body report sectors' }, h('p', { class: 'acts' }, button('Back', () => { listed = false; paint(); }, '')), h('p', { class: 'word' }, 'Every company has a place here.'), h('p', { class: 'dim' }, 'The United States, Canada and Mexico sort their companies like this. The sectors are complete, and below them stand the industries that people name most.'),
      sectors.map(s => part(s.name, s.code, h('div', { class: 'names' }, [s, ...d.industries.filter(i => i !== s && !sectors.includes(i) && area(i.code) === s)].map(i => h('button', { type: 'button', title: i.name, onclick: () => { listed = false; send({ do: 'pick', code: i.code }); } }, i === s ? 'Something else here' : i.short || i.name))))));
  }

  /* What hangs on what: from the company through the connections to what they open. A line is as wide as the money that it brings in a
     month, and the paler line around it is as wide as it could be. */
  function loom() {
    const p = d.plan, ideas = p.order.slice(0, 6).map(idea), used = p.bases.filter(b => b.used && ideas.some(i => i.needs.includes(b.id))); if (!ideas.length) return '';
    const W = 1000, H = 520, top = Math.max(...ideas.map(i => i.high)), thick = v => Math.max(1.2, v / top * 54), bx = i => used.length === 1 ? W / 2 : 120 + i * (W - 240) / (used.length - 1), ix = i => ideas.length === 1 ? W / 2 : 84 + i * (W - 168) / (ideas.length - 1), curve = (x1, y1, x2, y2) => `M${x1} ${y1}C${x1} ${(y1 + y2) / 2} ${x2} ${(y1 + y2) / 2} ${x2} ${y2}`;
    const lines = ideas.flatMap((i, n) => i.needs.filter(b => used.some(u => u.id === b)).flatMap((b, _, all) => { const x = bx(used.findIndex(u => u.id === b)); return [['wide', i.high], ['true', i.brings]].flatMap(([c, v]) => [drawn('path', { class: c, 'data-of': i.id, pathLength: 1, d: curve(W / 2, 0, x, 190), 'stroke-width': thick(v / all.length) }), drawn('path', { class: c, 'data-of': i.id, pathLength: 1, d: curve(x, 190, ix(n), 380), 'stroke-width': thick(v / all.length) })]); }));
    lines.sort((a, b) => (a.getAttribute('class') === 'true') - (b.getAttribute('class') === 'true'));
    const root = h('div', { class: 'loom' }, drawn('svg', { viewBox: `0 0 ${W} 380`, preserveAspectRatio: 'none', 'aria-hidden': 'true' }, ...lines)), light = id => root.querySelectorAll('[data-of]').forEach(x => x.classList.toggle('off', !!id && x.dataset.of !== id));
    root.append(...used.map((b, i) => h('button', { type: 'button', class: 'knot', style: `left:${bx(i) / W * 100}%`, title: b.name, onclick: () => at.open('connect') }, h('span', {}, near2(b)), h('small', {}, b.have ? 'Here already' : `${Math.round(b.hours)} hours`))),
      ...ideas.map((i, n) => h('button', { type: 'button', class: 'end', style: `left:${ix(n) / W * 100}%`, onpointerenter: () => light(i.id), onpointerleave: () => light(), onfocus: () => light(i.id), onblur: () => light(), onclick: () => { one = i.id; at.at === 'first' ? paint() : at.open('first'); } }, h('b', {}, `${cash(i.brings)}`), h('span', {}, i.name))));
    return root;
  }

  const bar = i => { const x = h('i', { class: 'until', 'aria-hidden': 'true' }), top = Math.max(1, ...d.plan.ideas.map(k => k.high || 0)); x.style.setProperty('--a', `${Math.max(0, i.low) / top * 100}%`); x.style.setProperty('--b', `${Math.max(0, i.high) / top * 100}%`); x.style.setProperty('--m', `${Math.max(0, i.brings) / top * 100}%`); return x; };
  const starts = i => i.first.say ? ['Build it', () => solveFor(i.first.say)] : [`Open ${APPS[i.first.app].name}`, () => launch(i.first.app)];
  const pick = i => { one = i.id; at.at === 'first' ? paint() : at.open('first'); }, months = v => v < 1 ? 'Within a month' : `After ${v < 2 ? 'a month' : `${Math.round(v)} months`}`;
  function detail(i) {
    const p = d.plan, how = HOWS[i.way], t = tried[i.id], out = i.does === 'out';
    return [h('p', { class: 'acts' }, button(at.at === 'first' ? 'All that comes first' : 'Back', () => { one = null; paint(); }, '')), h('h3', { class: 'big' }, i.name), h('p', { class: 'word' }, i.hurts), h('p', { class: 'lead' }, i.what),
      out ? h('p', {}, 'You left this out.') : h('dl', { class: 'case' }, [['How', how[0], how[1]], i.must && i.brings <= 0 ? ['Costs in a month', cash(i.brings), 'The law asks for it, so it doesn’t have to pay.'] : ['Brings in a month', cash(i.brings), `Most likely ${rough(Math.max(0, i.low), i.high, 'money')}. ${i.time ? 'This is working time that becomes free. It is money only if you use it for something.' : i.earns ? 'This is new income.' : 'This is income or cost, and not only time.'}`], ['Work for your team', many(Math.round(i.hours), 'hour'), i.needs.some(b => !base(b).have) ? `Connect first: ${list3(i.needs.filter(b => !base(b).have).map(b => lower(near2(base(b)))))}.` : 'Everything it needs is connected already.'], i.once && ['Runs on', i.once > 1 ? `Up to ${i.once.toLocaleString()} answers at once` : 'This computer', i.once > 1 ? 'In the busiest hour. One graphics card can write many answers at once, and Compute works out which.' : 'It has one answer to write at a time.'], !(i.must && i.brings <= 0) && ['Pays within a year', sure(i.pays), 'If it had to pay for its connections alone.']].filter(Boolean).flatMap(([k, v, more]) => [h('dt', {}, k), h('dd', {}, h('b', {}, v), h('small', {}, more))])),
      i.why && h('p', { class: 'dim' }, 'Elsewhere: ', from(i.why), '.'), i.must && part('What the law asks', '', h('p', {}, i.must), i.law && h('p', {}, from(i.law))),
      i.proof && part('How you find out if it works', '', t ? h('p', {}, `Half of the company tries it, and the other half goes on as before. Of 100, about ${t.share < .1 ? +(t.share * 100).toFixed(1) : Math.round(t.share * 100)} are ${t.what}. If it makes that ${Math.round(t.less * 100)}% fewer, you see it after about ${many(t.weeks, 'week')}, because it takes ${t.each.toLocaleString()} on each side. Before that, a better number can be luck.`) : h('p', { class: 'dim' }, 'Working it out…')),
      i.after && part('What it opens later', '', h('p', {}, i.after)),
      h('div', { class: 'acts next' }, out ? '' : button(...starts(i), 'main'), button(out ? 'Put it back' : 'Leave it out', () => send({ do: 'idea', id: i.id, in: out }), ''))];
  }
  async function trial(i) { if (!i?.proof || tried[i.id]) return; try { tried[i.id] = await api('/api/desk/industry', { do: 'trial', id: i.id }); if (one === i.id) paint(); } catch (e) { toast(e.message, true); } }

  function first() {
    const p = d.plan; if (one) { const i = idea(one); trial(i); return detail(i); }
    if (!p.order.length) return [h('p', { class: 'word' }, 'Nothing here pays for its work yet.'), h('p', {}, 'That can change with your own numbers. Many of them are still guesses.'), h('p', { class: 'acts' }, button('Give your numbers', () => at.open('numbers'), 'main'))];
    const saved = p.apart - p.together, small = p.month < p.all * .98;
    return [h('p', { class: 'word' }, `${many(p.order.length, 'idea')} in ${Math.max(1, Math.round(p.months))} months, with ${Math.round(p.hours)} hours of work.`),
      grid([['', i => i.step.place, 'num'], ['', i => h('span', { class: 'firm' }, h('b', {}, i.name), h('small', {}, i.hurts)), 'main'], ['How', i => HOWS[i.way][0], 'hide'], ['Connects', i => i.step.connects.length ? list3(i.step.connects.map(b => near2(base(b)))) : 'Nothing new', 'cut hide'], ['Runs', i => months(i.step.months), 'date'], ['In a month', i => [cash(i.brings), bar(i)], 'num']], p.order.map(idea), pick),
      h('p', { class: 'dim next' }, `The order brings the money soonest.${saved > 5 ? ` Because these share connections, your team saves ${Math.round(saved)} hours against doing each one alone.` : ''}${small ? ` Everything that pays would bring ${cash(p.all)} a month. The rest pays as well, and comes after the first year.` : ''}`),
      h('div', { class: 'acts next' }, button(`Begin with “${idea(p.order[0]).name}”`, () => pick(idea(p.order[0])), 'main'), button(`Your team has ${many(Math.round(p.team), 'hour')} a month`, hoursOf, ''))];
  }
  const hoursOf = () => sheet(w, 'How many hours a month can your IT team spend on new things?', [['value', 'Hours a month', { type: 'number', min: 1, required: true, value: Math.round(d.plan.team) }]], async v => { if (!await send({ do: 'team', value: +v.value })) throw new Error('That can’t be right.'); }, 'Work it out again');
  function connect() {
    const p = d.plan, rows = [...p.bases].sort((a, b) => b.used - a.used || b.opens.length - a.opens.length), worth = b => sumOf(b.opens.map(idea), i => i.brings);
    return [h('p', { class: 'word' }, p.order.length ? `${many(rows.filter(b => b.used && !b.have).length, 'new connection')} open${rows.filter(b => b.used && !b.have).length === 1 ? 's' : ''} everything that comes first.` : 'Nothing has to be connected yet.'),
      grid([['', b => h('span', { class: 'firm' }, h('b', {}, b.name), h('small', {}, b.opens.length ? `Opens ${list3(b.opens.map(i => lower(idea(i).name)))}` : 'Not needed for what comes first')), 'main'], ['Work', b => b.have ? 'Done' : many(Math.round(b.hours), 'hour'), 'num'], ['Opens in a month', b => b.opens.length ? cash(worth(b)) : '', 'num hide'], ['', b => button(b.have ? 'We don’t have it' : 'We have it', () => send({ do: 'have', base: b.id, yes: !b.have })), 'tail'], ['', b => button('Open', () => launch(b.app)), 'tail hide']], rows),
      h('p', { class: 'dim next' }, 'An idea that needs two connections counts in both rows. Every connection reads only what you allow, and the Rattle kernel refuses the rest.')];
  }
  const GROUP = [['do', 'Comes first'], ['later', 'Pays too, and comes after that'], ['ask', 'Could pay. Your numbers decide'], ['leave', 'Not worth it at your size'], ['out', 'You left these out']];
  function every() {
    const p = d.plan; if (one) { const i = idea(one); trial(i); return detail(i); }
    const live = p.ideas.filter(i => i.way), count = (...k) => live.filter(i => k.includes(i.way)).length, fresh = live.filter(i => i.earns && i.does !== 'leave');
    return [h('p', { class: 'word' }, `Of ${live.length} ideas, ${count('rule', 'table', 'calculation') || 'none'} need no AI at all, and ${count('agent') || 'none'} need${count('agent') === 1 ? 's' : ''} an agent.`), fresh.length > 0 && h('p', {}, `${many(fresh.length, 'idea')} would earn something new: ${list3(fresh.map(i => lower(i.name)))}.`),
      GROUP.map(([g, name]) => { const rows = p.ideas.filter(i => i.does === g).sort((a, b) => (a.step?.place ?? 99) - (b.step?.place ?? 99) || (b.brings || 0) - (a.brings || 0)); return rows.length > 0 && part(name, '', grid([['', i => h('span', { class: 'firm' }, h('b', {}, i.name), h('small', {}, i.hurts)), 'main'], ['How', i => i.way ? HOWS[i.way][0] : '', 'hide'], ['Pays in a year', i => i.way ? sure(i.pays) : '', 'num hide'], ['In a month', i => i.way ? [i.brings > 0 ? cash(i.brings) : 'Nothing', bar(i)] : '', 'num']], rows, pick)); })];
  }
  function numbers() {
    const p = d.plan, given = p.numbers.filter(n => n.said).length, change = n => sheet(w, n.ask, [['value', n.unit === 'share' ? 'Percent' : n.unit === 'money' ? `In ${S.company.currency}` : 'Number', { type: 'number', min: 0, step: 'any', required: true, value: n.said ? +(n.unit === 'share' ? n.value * 100 : n.value).toFixed(2) : '' }]], async v => { if (!await send({ do: 'number', key: n.key, value: n.unit === 'share' ? +v.value / 100 : +v.value })) throw new Error('That can’t be right.'); }, 'Use it');
    const next = p.ask && p.numbers.find(n => n.key === p.ask.key);
    return [h('p', { class: 'word' }, given ? `${given} of ${p.numbers.length} numbers are yours. The rest are guesses.` : 'All of these numbers are guesses.'), next && h('p', {}, p.ask.changes ? `“${next.ask}” is worth the most to know, because it could change what comes first.` : `No other number would change what comes first. “${next.ask}” would say most about how much it brings.`),
      grid([['', n => h('span', { class: 'firm' }, h('b', {}, n.ask), h('small', {}, n.from === 'you' ? 'From you' : n.from === 'records' ? 'From your records' : `A guess: ${rough(n.low, n.high, n.unit)}`)), 'main'], ['Used now', n => n.said ? show(n) : h('span', { class: 'dim' }, `about ${show(n)}`), 'num'], ['', n => [button(n.said ? 'Change' : 'Enter yours', () => change(n)), n.from === 'you' && button('Guess again', () => send({ do: 'number', key: n.key, value: null }))], 'tail']], p.numbers),
      h('p', { class: 'dim next' }, 'What an idea can save is a range as well. Those ranges are judgement and not measurements, and they stand in the files of the folder “trades”, where you can change them. A trial in your own company is what decides.')];
  }

  function work() {
    const p = d.plan, mine = p.lines.map(l => l.id), found = id => { const i = idea(id); return i && h('button', { type: 'button', class: 'link', onclick: () => { one = id; at.open('ideas'); } }, i.name); };
    return [...p.lines.map(l => part(l.name, '', h('dl', { class: 'case' }, [['What changed', l.now, l.source ? from(l.source) : 'This is our own view. We have no source for it yet.'], ['What helps today', h('span', { class: 'names' }, l.ideas.map(found))], ['What could come next', l.next.what, `What is missing: ${l.next.until}`]].map(([a, b, c]) => [h('dt', {}, a), h('dd', {}, h('b', {}, b), c && h('small', {}, c))])))),
      ...p.beside.map(f => part(`${f.name}: what else do you do?`, '', h('div', { class: 'works' }, [...p.lines.filter(l => l.field === f.name), ...f.lines].map(l => tick(l, mine.includes(l.id), on => send({ do: 'lines', lines: on ? [...mine, l.id] : mine.filter(x => x !== l.id) }).then(ok => { if (!ok) paint(); }))))))];
  }
  function law() { const all = d.plan.ideas.filter(i => i.must && i.does !== 'out'); return all.length === 1 ? detail(all[0]) : all.map(i => part(i.name, '', h('p', {}, i.must), h('p', {}, i.law && from(i.law)), h('p', { class: 'acts' }, button('What helps', () => { one = i.id; at.open('ideas'); }, '')))); }

  async function load(body) { const mine = ++turn; let got; try { got = await api('/api/desk/industry', body); } catch (e) { got = { trouble: e.message }; } if (mine !== turn || !w.el.isConnected) return; d = got; if (d.unknown) toast('No industry was heard in that. Pick one below.', true); paint(); }
  function paint() {
    if (d && !d.plan && !d.trouble) { at.root.hidden = true; shown.hidden = false; shown.className = 'whole-window'; return shown.replaceChildren(listed ? list() : area ? choose() : ask()); }
    at.root.hidden = false; shown.hidden = true; if (!d || d.trouble) { at.picture(thing('dial'), 'A pressure gauge'); at.chapters([]); return d ? at.say('That couldn’t be worked out.', d.trouble, button('Try again', () => load(), 'main')) : at.say('Looking at what your company does…'); }
    const p = d.plan, start = idea(p.order[0]), open_ = p.bases.filter(b => b.used && !b.have).length, given = p.numbers.filter(n => n.said).length, guessed = given < p.numbers.length / 2, must = p.ideas.filter(i => i.must && i.does !== 'out');
    at.scene({ word: p.word, thing: FIELDS[p.field] || 'dial', alt: p.word,
      line: start ? `${p.order.length === 1 ? 'One idea could bring' : `${capital(NUMBER[p.order.length] || String(p.order.length))} ideas could bring`} ${guessed ? `${cash(Math.max(0, p.least))} to ${cash(p.most)}` : `about ${cash(p.month)}`} a month${open_ ? `, once ${open_ === 1 ? 'one more thing is' : `${NUMBER[open_] || open_} more things are`} connected.` : '. All they need is connected already.'}` : 'At this size, nothing pays for its work yet. Your own numbers could change that.',
      acts: [start ? button('Begin with the first', () => pick(start), 'main') : '', button(given < 4 ? 'Give your numbers' : 'Change your numbers', () => at.open('numbers'), start ? '' : 'main'), guessed && h('small', { class: 'scene-note' }, `This range rests on guesses: ${given ? given : 'none'} of the ${p.numbers.length} numbers ${given === 1 ? 'is' : 'are'} yours.`)] });
    const stage = at.root.querySelector('.stage3'), drawn_ = loom(), key = JSON.stringify([p.order, p.month]); if (stage.dataset.loom !== key || !stage.querySelector('.loom')) { stage.dataset.loom = key; stage.querySelector('.loom')?.remove(); if (drawn_) stage.append(drawn_); }
    at.chapters([['first', 'What comes first', start ? `${p.order.length} in ${Math.max(1, Math.round(p.months))} months` : 'Nothing yet', '', first, false, true], ['connect', 'What to connect', open_ ? many(open_, 'connection') : 'Nothing', '', connect, false, true], ['ideas', 'Everything that could help', many(p.ideas.length, 'idea'), '', every, false, true], ['lines', 'Your lines of work', String(p.lines.length), '', work, false, true], ['numbers', 'Your numbers', `${given} of ${p.numbers.length} given`, '', numbers, false, true],
      must.length && ['law', 'What the law asks', must.length === 1 ? must[0].name : many(must.length, 'rule'), '', law, false, true], ['other', 'Official industry', p.industry.code, '', () => [h('p', { class: 'word' }, `${p.industry.name}.`), h('p', {}, `Industry ${p.industry.code} in the official list.${p.industry.uses ? ` ${Math.round(p.industry.uses * 100)} of 100 firms in this sector used AI at the end of 2025, against 18 of 100 in all sectors.` : p.industry.fewer ? ' At the end of 2025, 18 of 100 firms used AI, and in this sector far fewer. Most of your competitors haven’t begun.' : ' At the end of 2025, 18 of 100 firms in all sectors used AI.'}`), h('p', {}, h('a', { href: 'https://www.census.gov/library/working-papers/2026/adrm/CES-WP-26-25.html', target: '_blank', rel: 'noreferrer' }, 'The study by the Census Bureau')),
        part('How you work', '', h('div', { class: 'works' }, d.all.map(k => h('label', {}, h('input', { type: 'checkbox', value: k.id, checked: p.kinds.some(x => x.id === k.id), onchange: e => { const now = p.kinds.map(x => x.id), next = e.target.checked ? [...now, k.id] : now.filter(x => x !== k.id); e.preventDefault(); send({ do: 'kinds', kinds: next }).then(ok => { if (!ok) paint(); }); } }), h('span', {}, h('b', {}, k.name), h('small', {}, k.line)))))), h('div', { class: 'acts next' }, button('We do something else', () => send({ do: 'forget' }), ''))]]]);
  }
  const root = h('div', { class: 'whole-window' }, shown, at.root); shown.hidden = true; paint(); load();
  return { show: root, update() { if (d?.plan) load(); }, go: k => { if (k.text) { said = k.text; load({ do: 'say', text: k.text }); } else if (k.at) at.open(k.at); } };
}
