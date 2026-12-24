// Reports: what happened, beside the time before it, with every bar leading to the records behind it.
'use strict';
const hours = m => m == null ? '–' : m < 60 ? `${Math.round(m)} min` : `${Math.floor(m / 60).toLocaleString()} h ${String(Math.round(m % 60)).padStart(2, '0')}`;
const short = cents => new Intl.NumberFormat(undefined, { style: 'currency', currency: S.company.currency, notation: 'compact', maximumFractionDigits: 1 }).format(cents / 100);
const share = v => v == null ? '–' : `${(v * 100).toFixed(1)}%`;
const shown = { money: v => short(v), minutes: hours, count: v => v.toLocaleString(), percent: share, ms: v => secs(v), dollars: v => dollars(v), days: v => many(v, 'day') };

/* Pieces of a chart. They are plain elements, so they follow the window, the theme and the keyboard. */
function tip(e, lines) {
  const t = $('tip'), at = e.currentTarget.getBoundingClientRect(); t.replaceChildren(...lines.map((l, i) => h(i ? 'span' : 'b', {}, l))); t.hidden = false;
  const box = t.getBoundingClientRect(); t.style.left = Math.max(8, Math.min(at.left + at.width / 2 - box.width / 2, innerWidth - box.width - 8)) + 'px'; t.style.top = (at.top - box.height - 8 < 8 ? at.bottom + 8 : at.top - box.height - 8) + 'px';
}
const told = (lines, more = {}) => ({ type: 'button', 'aria-label': lines.join(', '), onpointerenter: e => tip(e, lines), onfocus: e => tip(e, lines), onpointerleave: () => $('tip').hidden = true, onblur: () => $('tip').hidden = true, ...more });
const nice = most => { if (!most) return 1; const p = 10 ** Math.floor(Math.log10(most)); return [1, 1.5, 2, 3, 4, 5, 6, 8, 10].map(n => n * p).find(n => n >= most * .999); };
// Bars side by side over time. `series` is [name, colour, value]. A value of null leaves a gap, since nothing was recorded then.
function columns(rows, label, series, text, lines, top) {
  const most = top || nice(Math.max(0, ...rows.flatMap(r => series.map(([, , v]) => v(r) || 0)))), every = Math.ceil(rows.length / 9);
  return h('div', { class: 'chart' }, series.length > 1 && h('p', { class: 'key' }, series.map(([name, colour]) => h('span', {}, h('i', { class: colour }), name))),
    h('div', { class: 'plot' }, [1, .5, 0].map(at => h('span', { class: 'rule', style: `bottom:${at * 100}%` }, h('small', {}, text(most * at)))), h('div', { class: 'bars' }, rows.map(r => h('button', told(lines(r), { class: 'col' + (series.every(([, , v]) => v(r) == null) ? ' unknown' : '') }), series.map(([, colour, v]) => h('i', { class: colour, style: `height:${(v(r) || 0) / most * 100}%` })))))),
    h('div', { class: 'foots' }, rows.map((r, i) => h('small', {}, i % every ? '' : label(r)))));
}
// Named bars, longest first. Picking one is up to the report.
function ranks(rows, name, value, text, lines, go, picked) {
  const most = Math.max(1, ...rows.map(value));
  return h('div', { class: 'ranks' }, rows.map(r => h('button', told(lines(r), { 'aria-pressed': picked ? String(picked === r) : null, onclick: () => go(r) }), h('span', {}, name(r)), h('b', {}, text(value(r))), h('i', { class: 'track' }, h('i', { class: 'one', style: `width:${value(r) / most * 100}%` })))));
}
const part = (title, note, ...inside) => h('section', { class: 'part' }, h('h2', {}, title, note && h('small', {}, note)), inside);
const pair = (...inside) => h('div', { class: 'halves' }, inside);
function change(f) {
  if (f.now) return ['', 'Right now']; if (f.whole) return ['', 'All jobs so far']; if (f.value == null) return ['', 'Not measured']; if (f.before == null) return ['', ''];
  const by = f.value - f.before; if (!by) return ['', `The same as before`];
  return [f.better && (by > 0) === (f.better === 'up') ? 'ok' : f.better ? 'bad' : '', `${by > 0 ? 'Up' : 'Down'} from ${shown[f.kind](f.before)}`];
}
const NAMES = { lost: 'Time lost', stops: 'Stops', scrap: 'Scrap', late: 'Late jobs', invoiced: 'Invoiced', received: 'Received', overdue: 'Overdue', waited: 'Typical wait to be paid', answers: 'Answers', half: 'Typical answer time', cost: 'Cost', right: 'Rated right' };

function timeline(d, pick) {
  const from = new Date(d.from + 'T00:00').getTime(), to = Math.max(Date.now(), from + 1), wide = to - from, at = t => (t - from) / wide * 100, known = d.reaches && new Date(d.reaches + 'T00:00').getTime() > from ? at(new Date(d.reaches + 'T00:00').getTime()) : 0;
  const ticks = d.days_lost.filter((_, i) => i % Math.ceil(d.days / 8) === 0);
  return h('div', { class: 'line-up' }, h('div', { class: 'lanes' }, d.machines.flatMap(m => [h('span', {}, h('img', { src: photo('machines', `${m.machine} ${S.machines.find(x => x.name === m.machine)?.kind || ''}`) || '/art/objects/gear.webp', alt: '' }), m.machine), h('div', { class: 'lane' }, known > 0 && h('i', { class: 'blank', style: `width:${known}%` }), d.timeline.filter(t => t.machine === m.machine).map(t => h('button', told([`${m.machine}: ${t.reason}`, new Date(t.from).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }), t.open ? `Still stopped, ${hours((t.to - t.from) / 6e4)} so far` : hours((t.to - t.from) / 6e4)], { class: pick && t.reason.trim().toLowerCase() !== pick.reason.toLowerCase() ? 'off' : t.open ? 'open' : '', style: `left:${at(t.from)}%;width:${Math.max(.15, at(t.to) - at(t.from))}%`, onclick: () => launch('production') }))))]),
    h('span'), h('div', { class: 'when' }, ticks.map(t => h('small', { style: `left:${at(new Date(t.day + 'T00:00').getTime())}%` }, day(t.day))))));
}
// A route is a model and place in the traces. Only a person can tell which share a vendor.
function priceExposure(models, selected, percent) {
  if (!Number.isFinite(percent) || percent < -100 || percent > 1000) return null;
  let total = 0, affected = 0, known = 0, missing = 0, charged = 0;
  models.forEach((m, i) => {
    total += m.answers;
    if (!selected.has(i)) return;
    affected += m.answers;
    missing += m.cost == null ? m.answers : m.uncosted;
    if (m.cost != null) { known += m.cost; charged += m.answers - m.uncosted; }
  });
  return { total, affected, missing, before: charged ? known : null, after: charged ? known * (1 + percent / 100) : null };
}

function routeScenario(models) {
  if (!models.length) return '';
  const selected = new Set(), result = h('p', { 'aria-live': 'polite' });
  const change = h('input', { type: 'number', min: -100, max: 1000, step: 'any', value: '25', oninput: update });
  function update() {
    const e = priceExposure(models, selected, change.valueAsNumber);
    if (!e) { result.textContent = 'Enter a change between −100% and 1,000%.'; return; }
    if (!e.affected) { result.textContent = 'Tick the models that one company provides.'; return; }
    const cost = e.before == null ? 'They reported no cost.' : 'The same work would cost ' + dollars(e.after) + ' instead of ' + dollars(e.before) + '.';
    result.textContent = `${e.affected} of ${many(e.total, 'answer')} came from them and would need another model if they stop. ` + cost + (e.missing && e.before != null ? ` ${many(e.missing, 'answer')} without a cost aren’t counted.` : '');
  }
  const choices = models.map((m, i) => h('label', { class: 'tick' }, h('input', { type: 'checkbox', onchange: e => {
    if (e.target.checked) selected.add(i); else selected.delete(i);
    update();
  } }), h('span', {}, m.model, ' ', h('small', { class: 'dim' }, { here: 'On this computer', server: 'Your server', cloud: 'Cloud' }[m.place] || m.place))));
  update();
  return h('details', { class: 'planner', 'data-secret': 'yes' }, h('summary', {}, 'If a provider changes its price or stops'),
    h('p', { class: 'dim' }, 'Counted from the answers of this period. Nothing changes.'),
    h('div', { class: 'ticks' }, choices), h('label', {}, 'Price change (%) ', change), result);
}

const REPORTS = {
  factory: { name: 'Factory', days: 7, line: d => {
    const top = d.reasons[0], [lost] = d.figures; if (!d.reaches) return ['No stops have been recorded yet.', 'Record one in Production when a machine stops, and this report starts by itself.'];
    return [top ? `${top.reason} cost ${hours(top.minutes)} of the ${hours(lost.value)} lost.` : `No machine stood still in these ${d.days} days.`, lost.before == null ? `Stops have been recorded since ${day(d.reaches)}, so there is no earlier period to compare with yet.` : `The ${d.days} days before lost ${hours(lost.before)}.`];
  }, show: (d, state, again) => { const pick = d.reasons.find(r => r.reason === state.pick); return [
    part('When each machine stood still', pick ? `Only “${pick.reason}” is lit` : 'Longest total at the top', timeline(d, pick), pick && h('p', { class: 'next' }, button('Find the cause', () => solveFor(`${pick.reason} stopped ${pick.machines.join(' and ')} ${many(pick.stops, 'time')} in ${d.days} days and cost ${hours(pick.minutes)}. Find out why.`)), ' ', button('Show all', () => { state.pick = null; again(); }))),
    pair(part('Why', 'Pick one to see it above', d.reasons.length ? ranks(d.reasons, r => r.reason, r => r.minutes, hours, r => [r.reason, `${hours(r.minutes)}, ${share(r.share)} of all lost time`, `${many(r.stops, 'stop')} on ${r.machines.join(', ')}`], r => { state.pick = state.pick === r.reason ? null : r.reason; again(); }, pick) : h('p', { class: 'dim' }, 'No stops in this period.')),
      part('Late jobs', d.late.length ? '' : 'None', d.late.length > 0 && grid([['Job', j => j.id, 'id'], ['Making', j => j.product, 'main'], ['Machine', j => j.machine], ['Made', j => `${j.good} of ${j.quantity}`, 'num'], ['Needed by', j => mark('bad', day(j.due)), 'date']], d.late, () => launch('production')), d.days_lost.length > 1 && h('h2', { class: 'next' }, 'Hours lost each day'), d.days_lost.length > 1 && columns(d.days_lost, r => day(r.day), [['Lost', 'one', r => r.minutes == null ? null : r.minutes / 60]], v => `${+v.toFixed(1)} h`, r => [day(r.day), r.minutes == null ? 'No records yet' : hours(r.minutes)])))]; },
    rows: d => [['reason', 'minutes', 'stops', 'machines'], ...d.reasons.map(r => [r.reason, r.minutes, r.stops, r.machines.join(' / ')])] },
  money: { name: 'Money', days: 30, line: d => {
    const late = d.customers.filter(c => c.overdue).sort((a, b) => b.overdue - a.overdue), [bill, , over] = d.figures; if (!d.reaches) return ['No invoices yet.', 'The first one you make in Orders shows up here.'];
    const by = bill.before ? bill.value / bill.before - 1 : null;
    return [late.length ? `${late[0].customer} owes ${short(late[0].overdue)} of the ${short(over.value)} overdue.` : 'Nothing is overdue.', by == null ? `Invoices go back to ${day(d.reaches)}, so there is no earlier period to compare with yet.` : `You invoiced ${short(bill.value)}, ${Math.abs(by * 100).toFixed(0)}% ${by < 0 ? 'less' : 'more'} than in the ${d.days} days before.`];
  }, show: d => [
    part('Invoiced and received', `Each ${d.by}`, columns(d.buckets, r => d.by === 'week' ? day(r.from) : new Date(r.from + 'T00:00').toLocaleDateString(undefined, { month: 'short' }), [['Invoiced', 'one', r => r.invoiced], ['Received', 'two', r => r.received]], short, r => [`${day(r.from)} to ${day(r.to)}`, `Invoiced ${money(r.invoiced)}`, `Received ${money(r.received)}`, r.partial && `Not a whole ${d.by}`].filter(Boolean))),
    pair(part('What is unpaid', short(d.unpaid), ranks(d.aging, r => r.label, r => r.amount, short, r => [r.label, money(r.amount), many(r.count, 'invoice')], r => launch('invoices', r.label.startsWith('Not') ? 'Unpaid' : 'Overdue'))),
      part('What sold', 'Before tax', ranks(d.products.slice(0, 6), r => r.product, r => r.revenue, short, r => [r.product, money(r.revenue), `${r.quantity.toLocaleString()} sold`], r => launch('orders', { find: r.product })))),
    part('Customers', 'Most invoiced first', grid([['Customer', r => see('customers', r.customer), 'main'], ['Invoiced', r => money(r.invoiced), 'num'], ['Unpaid', r => r.unpaid ? see('invoices', money(r.unpaid), r.customer) : '–', 'num'], ['Overdue', r => r.overdue ? mark('bad', money(r.overdue)) : '–', 'num']], d.customers))],
    rows: d => [['customer', 'invoiced_cents', 'unpaid_cents', 'overdue_cents'], ...d.customers.map(c => [c.customer, c.invoiced, c.unpaid, c.overdue])] },
  ai: { name: 'AI', days: 7, line: d => {
    const [all, half, cost] = d.figures; if (!all.value) return ['The assistant hasn’t answered anything in this period.', 'Each answer is measured here from the first one on.'];
    return [all.failed ? `${all.failed} of ${many(all.value, 'answer')} failed.` : half.value == null ? `${many(all.value, 'answer')}.` : `Half of the ${many(all.value, 'answer')} came within ${secs(half.value)}.`, cost.value == null ? 'No costs were reported for this period.' : `${dollars(cost.value)} in all${cost.uncosted ? `, without ${many(cost.uncosted, 'answer')} from models that report no cost` : ''}.`];
  }, show: d => [
    part('Answers each day', '', columns(d.answers, r => day(r.day), [['Answered', 'one', r => r.answers == null ? null : r.answers - r.failed], ['Failed', 'two', r => r.answers == null ? null : r.failed]], v => v % 1 ? '' : v.toLocaleString(), r => [day(r.day), r.answers == null ? 'No records yet' : `${r.answers - r.failed} answered, ${r.failed} failed`, r.cost != null && dollars(r.cost)].filter(Boolean))),
    routeScenario(d.models),
    part('Models', 'The slowest 5% shows from 20 finished answers on', grid([['Model', r => [r.model, h('small', {}, { here: 'On this computer', cloud: 'Cloud', server: 'Your server' }[r.place] || r.place)], 'main'], ['Answers', r => r.answers, 'num'], ['Failed', r => r.failed ? mark('bad', r.failed) : 0, 'num'], ['Typical', r => secs(r.half), 'num'], ['Slowest 5%', r => secs(r.most), 'num'], ['Read', r => r.input?.toLocaleString() ?? '–', 'num hide'], ['Written', r => r.output?.toLocaleString() ?? '–', 'num hide'], ['Cost', r => r.cost == null ? '–' : dollars(r.cost), 'num'], ['Rated right', r => r.rated ? `${r.right} of ${r.rated}` : '–', 'num']], d.models, () => launch('traces'))),
    h('p', {}, h('button', { class: 'plain', onclick: () => launch('traces', { at: 'answers' }) }, 'Open every answer in AI cost and speed'))],
    rows: d => [['model', 'place', 'answers', 'failed', 'median_ms', 'p95_ms', 'input_tokens', 'output_tokens', 'cost_usd', 'right', 'rated'], ...d.models.map(m => [m.model, m.place, m.answers, m.failed, m.half, m.most, m.input, m.output, m.cost, m.right, m.rated])] },
};
function reports(w) {
  const state = { at: 'factory', days: {} }, tabs = h('div', { class: 'tabs', role: 'tablist' }), body = h('div', { class: 'body report' }); let data, asked = 0;
  // Decisions have no period of their own, so they stand beside the reports as they are.
  async function decided(d) {
    state.at = 'decisions'; head(); const mine = ++asked; data = null; try { const got = await api('/api/desk/decisions'); if (mine !== asked) return; body.replaceChildren(...decisionsPage(w, got.sureness)); } catch (e) { if (mine === asked) body.replaceChildren(h('p', { class: 'none bad' }, e.message)); }
    const one = d && S.decisions.find(x => x.id === d); if (one) (one.state === 'due' ? checkForm : decisionSheet)(w, one);
  }
  function head() {
    const only = state.at === 'decisions', days = only ? 0 : state.days[state.at] || REPORTS[state.at].days, more = h('button', { role: 'tab', 'aria-selected': String(only), onclick: () => decided() }, 'Decisions'); if (only) return tabs.replaceChildren(...Object.entries(REPORTS).map(([k, r]) => h('button', { role: 'tab', 'aria-selected': 'false', onclick: () => show(k) }, r.name)), more);
    tabs.replaceChildren(...Object.entries(REPORTS).map(([k, r]) => h('button', { role: 'tab', 'aria-selected': String(k === state.at), onclick: () => show(k) }, r.name)), more, h('span', { class: 'gap' }), h('div', { class: 'pick', role: 'group', 'aria-label': 'Period' }, [[7, '7 days'], [30, '30 days'], [90, '90 days'], [365, '1 year']].map(([n, t]) => h('button', { 'aria-pressed': String(n === days), onclick: () => { state.days[state.at] = n; show(state.at); } }, t))), h('button', { onclick: () => data && save(`${state.at}-${data.from}-to-${data.to}.csv`, comma(REPORTS[state.at].rows(data))) }, 'CSV'), h('button', { onclick: print }, 'Print'));
  }
  function paint() {
    const r = REPORTS[state.at], [say, more] = r.line(data), y = body.scrollTop, focus = [...body.querySelectorAll('button')].indexOf(document.activeElement);
    body.replaceChildren(h('header', {}, h('h1', {}, say), h('p', {}, more)), h('dl', { class: 'figures' }, data.figures.map(f => { const [kind, text] = change(f); return h('div', {}, h('dt', {}, NAMES[f.id]), h('dd', { title: f.kind === 'money' && f.value != null ? money(f.value) : null }, f.value == null ? '–' : shown[f.kind](f.value)), h('small', { class: kind }, text)); })), ...r.show(data, state, paint));
    body.scrollTop = y; if (focus >= 0) body.querySelectorAll('button')[focus]?.focus({ preventScroll: true }); $('tip').hidden = true;
  }
  async function show(id) {
    if (id !== state.at) body.scrollTop = 0; state.at = id; head(); const mine = ++asked;
    try { const d = await api('/api/desk/report', { report: id, days: state.days[id] || REPORTS[id].days }); if (mine === asked) { data = d; paint(); } } catch (e) { if (mine === asked) body.replaceChildren(h('p', { class: 'none bad' }, e.message)); }
  }
  function print() {
    if (!data) return; const r = REPORTS[state.at], [say, more] = r.line(data), [names, ...rows] = r.rows(data);
    const nicely = (n, v) => v == null ? '–' : n.endsWith('_cents') ? money(v) : n === 'minutes' ? hours(v) : n.endsWith('_ms') ? secs(v) : n === 'cost_usd' ? dollars(v) : v.toLocaleString();
    $('paper').replaceChildren(h('header', {}, h('h1', {}, S.company.name), h('div', { style: 'text-align:right' }, h('b', {}, `${r.name} report`), h('br'), `${day(data.from)} to ${day(data.to)}`)), h('h2', {}, say), h('p', {}, more), h('table', {}, h('tbody', {}, data.figures.map(f => h('tr', {}, h('td', {}, NAMES[f.id]), h('td', { class: 'num' }, f.value == null ? '–' : f.kind === 'money' ? money(f.value) : shown[f.kind](f.value)), h('td', {}, change(f)[1]))))), h('br'), h('table', {}, h('thead', {}, h('tr', {}, names.map((n, i) => h('th', { class: typeof rows[0]?.[i] === 'number' ? 'num' : '' }, n.replace(/_(cents|usd|ms)$/, '').replaceAll('_', ' '))))), h('tbody', {}, rows.map(x => h('tr', {}, x.map((v, i) => h('td', { class: typeof v === 'number' ? 'num' : '' }, nicely(names[i], v))))))));
    window.print();
  }
  return { show: [tabs, body], update: () => state.at === 'decisions' ? decided() : show(state.at), go: k => k === 'decisions' || k.decision || k.find ? decided(k.decision) : REPORTS[k] && show(k) };
}
