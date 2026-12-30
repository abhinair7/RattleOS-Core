'use strict';
/* A question to all tables of a database at once, the way its answer took through them, and which columns AI may see */
const CARD = { wide: 140, head: 47, line: 19, gap: 24, fall: 46 };

/* The tables as sheets that hang from one another: a sheet whose rows name something hangs above the sheet that holds it. Each thread runs
   from the column that names to the column that is named, and is the thicker the more rows it ties. */
function webOf(base, ties, open) {
  const names = base.tables.map(t => t.name), level = {}, deep = (n, seen = []) => level[n] ??= seen.includes(n) ? 0 : Math.max(0, ...ties.filter(t => t[2] === n && t[0] !== n).map(t => deep(t[0], [...seen, n]) + 1));
  names.forEach(n => deep(n)); const alone = names.filter(n => !ties.some(t => t[0] === n || t[2] === n)), last = Math.max(0, ...names.map(n => level[n])) + 1; alone.forEach(n => { level[n] = last; });
  const place = {}, rows = []; for (const n of names) (rows[level[n]] ||= []).push(n);
  const shown = n => [...new Set([...ties.filter(t => t[2] === n).map(t => t[3]), ...ties.filter(t => t[0] === n).map(t => t[1])])], tall = n => CARD.head + shown(n).length * CARD.line + (shown(n).length ? 9 : -6);
  const lines = rows.filter(Boolean).flatMap(r => r.length > 4 ? Array.from({ length: Math.ceil(r.length / 4) }, (_, i) => r.slice(i * 4, i * 4 + 4)) : [r]), most = Math.max(...lines.map(r => r.length)), width = most * CARD.wide + (most - 1) * CARD.gap + 40; let y = 2;
  for (const r of lines) {
    const above = n => { const at = ties.filter(t => t[2] === n && place[t[0]]).map(t => place[t[0]].x); return at.length ? at.reduce((a, b) => a + b, 0) / at.length : 1e6; };
    r.sort((a, b) => above(a) - above(b)); const from = (width - r.length * CARD.wide - (r.length - 1) * CARD.gap) / 2;
    r.forEach((n, i) => { place[n] = { x: from + i * (CARD.wide + CARD.gap), y, tall: tall(n) }; }); y += Math.max(...r.map(tall)) + CARD.fall;
  }
  const spot = (n, column) => place[n].y + CARD.head + 4 + shown(n).indexOf(column) * CARD.line, cut = (text, most) => text.length > most ? `${text.slice(0, most - 1)}…` : text;
  const threads = ties.filter(t => t[0] !== t[2]).map(t => {
    const [from, by, to, key] = t, a = place[from], b = place[to], away = b.x - a.x, side = away >= 0 ? 1 : -1, near = Math.abs(away) < CARD.wide;
    const x1 = side > 0 ? a.x + CARD.wide : a.x, x2 = near ? side > 0 ? b.x + CARD.wide : b.x : side > 0 ? b.x : b.x + CARD.wide, y1 = spot(from, by), y2 = spot(to, key), pull = near ? 24 : Math.min(90, Math.abs(x2 - x1) / 2 + 18), rowsOf = base.tables.find(x => x.name === from).rows;
    const line = drawn('path', { d: `M${x1} ${y1}C${x1 + side * pull} ${y1} ${x2 + (near ? side : -side) * pull} ${y2} ${x2} ${y2}`, pathLength: 1, style: `--thick:${(.8 + Math.log10(rowsOf + 1) * .45).toFixed(2)}px` });
    return { t, line, knots: [[x1, y1], [x2, y2]].map(([cx, cy]) => drawn('circle', { cx, cy, r: 2.6 })) };
  });
  const cards = names.map(n => {
    const p = place[n], t = base.tables.find(x => x.name === n), card = drawn('g', { transform: `translate(${p.x} ${p.y})`, tabindex: 0, role: 'button', 'aria-label': `Open ${n}, ${many(t.rows, 'row')}` },
      drawn('rect', { width: CARD.wide, height: p.tall, rx: 3 }), drawn('text', { x: 12, y: 20, class: 'name' }, cut(n, 18)), drawn('text', { x: 12, y: 36, class: 'less' }, many(t.rows, 'row')),
      ...shown(n).map((c, i) => drawn('text', { x: 12, y: CARD.head + 8 + i * CARD.line }, cut(c, 20))));
    card.onclick = () => open(n); card.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(n); } }; return { n, card };
  });
  const svg = drawn('svg', { viewBox: `0 0 ${width} ${y - CARD.fall + 4}`, width, height: y - CARD.fall + 4 }, ...threads.map(t => t.line), ...cards.map(c => c.card), ...threads.flatMap(t => t.knots));
  return { svg, light(path, table) {
    svg.classList.toggle('lit', !!table); const used = new Set([table, ...path.flatMap(s => [s[0], s[2]])]);
    for (const c of cards) c.card.classList.toggle('used', used.has(c.n));
    for (const { t, line, knots } of threads) { const on = path.some(s => s.every((x, i) => x === t[i])); for (const e of [line, ...knots]) e.classList.toggle('used', on); }
  } };
}

/* One field for the whole database */
function inquiry(w, base, wish, open) {
  const box = h('input', { type: 'search', maxLength: 1000, 'aria-label': `Ask ${base.name}`, placeholder: 'Ask in your own words', autocomplete: 'off' }), reply = h('div', { class: 'report', 'aria-live': 'polite' }), web = h('figure', { class: 'web', 'aria-label': 'The tables, and which column leads to which' });
  const send = body => api('/api/desk/ask-tables', { id: base.id, question: box.value.trim(), ...body }), put = (...x) => reply.replaceChildren(...x.flat(4).filter(Boolean)); let turn = 0, map, info, clock, reading = false;
  const halt = () => { clearInterval(clock); if (reading) { reading = false; api('/api/desk/ask-stop', { id: base.id }).catch(() => {}); } };
  const go = async (more = {}) => {
    if (!box.value.trim()) return; halt(); const mine = ++turn; map?.light([], null); reply.removeAttribute('data-secret');
    if (more.model) { reading = true; const name = info.models.find(m => m.id === more.model).label, began = Date.now(), line = h('p', { class: 'dim' }, 'It reads the names of the tables first.'); put(heading(`${name} is reading your question.`), line, h('p', { class: 'acts next' }, button('Stop', () => { halt(); turn++; unread(asked); }, ''))); clock = setInterval(() => { line.textContent = `${Math.round((Date.now() - began) / 1000)} seconds so far. Longer questions take a minute.`; }, 1000); }
    else put(h('p', { class: 'dim' }, 'Looking…'));
    try { const a = await send(more); if (mine !== turn) return; asked = a.unknown || asked; a.answer ? answer(a) : a.missing ? none(a) : unread(a.unknown); }
    catch (e) { if (mine === turn) put(heading(more.sql ? 'That query can’t be run.' : 'That didn’t work out.'), h('p', {}, e.message), more.sql ? byHand(more.sql) : h('p', { class: 'acts next' }, inSql())); }
    finally { if (mine === turn) { reading = false; clearInterval(clock); } }
  };
  let asked = [];
  const names = () => info.models.slice(0, 1).map(m => button(`Let ${m.label} read it`, () => go({ model: m.id }), 'main'));
  function unread(words) {
    put(heading(words.length ? `These tables don’t know ${anyOf(words.slice(0, 4).map(x => `“${x}”`))}.` : 'That question isn’t clear enough to answer.'),
      h('p', {}, info.models.length ? 'Say it with the names that stand on the map. Or let a model on this computer read it: it sees the names of the tables and columns and some of their values, and writes a query. Mellobell checks every part of it before it runs.' : 'Say it with the names that stand on the map. A model on this computer could read it too, but there is none yet.'),
      h('p', { class: 'acts next' }, info.models.length ? names() : button('Get a model', () => launch('compute'), 'main'), inSql()));
  }
  const none = a => put(heading(`No column holds ${a.missing.replace(/[.\s]+$/, '')}.`), h('p', {}, `${a.model} looked through the names of all columns. If one of them does hold it, ask with that name.`), h('p', { class: 'acts next' }, inSql()));
  /* The query can be written and changed by hand, so an answer never depends on a model. */
  const inSql = () => button('Write the SQL', () => put(heading('Write one SELECT.'), byHand('')), '');
  function byHand(text) {
    const t = base.tables[0], area = h('textarea', { class: 'by-line', rows: Math.max(4, laid(text).split('\n').reduce((n, l) => n + Math.ceil((l.length + 1) / 38), 1)), 'aria-label': 'The query', spellcheck: false, placeholder: `SELECT "${t.columns[0].name}" FROM "${t.name}"` }); area.value = laid(text);
    return [area, h('p', { class: 'acts next' }, button('Run it', () => { if (!box.value.trim()) box.value = 'My own query'; go({ sql: area.value }); }, 'main'))];
  }
  function answer(a) {
    const x = { ...a.answer, text: a.answer.text.replace(/^0 of ([\d,]+) in /, 'None of the $1 in ') }, first = x.text.indexOf(': '), all = a.said.length > 0 && first > 0 ? `${x.text.slice(0, first)}.` : x.text, few = a.list && x.of > 0 && x.of < 4 && x.rows.map(r => r[Math.max(0, x.columns.findIndex((c, i) => x.kinds[i] === 'text' && !/\b(id|no|number)$|#/i.test(c)))]), short = few && few.every(v => typeof v === 'string') ? `${list3([...new Set(few)])}, ${all}` : all; map.light(a.path, a.table); if (a.apart) reply.setAttribute('data-secret', 'apart');
    const pin = oops(async () => { pins.all = (await api('/api/desk/pins', { question: box.value.trim(), base: base.id, table: a.table, ...a.written && { sql: a.answer.go.sql, was: a.answer.go.was } })).pins; under(); toast('It is on the start screen, worked out anew each time.'); });
    put(heading(short), h('p', { class: 'acts next' }, button('Show it when I open Mellobell', pin, ''), !a.path.length && !x.columns[0]?.startsWith('Rows') && button(`Open ${a.table}`, () => open(a.table, box.value.trim()), '')),
      a.left.length > 0 && h('p', { class: 'bad unsaid' }, `Nothing below accounts for ${list3(a.left.slice(0, 5).map(l => `“${l}”`))}. Check that this is still what you asked.`), rowsOf(x), x.of > x.rows.length && x.rows.length > 0 && h('p', { class: 'dim' }, `The first ${x.rows.length} of ${x.of.toLocaleString()}.`),
      part('How it was worked out', a.model ? `${a.model} wrote the query in ${a.took < 1 ? 'under a second' : `${Math.round(a.took)} seconds`}. Mellobell checked every part of it. This is what it does` : a.written ? 'This is what the query does' : 'Mellobell read the question by itself. No AI was asked', a.said.length > 0 && h('div', { class: 'terms' }, a.said.map(s => h('span', { style: 'padding-right:11px' }, s))),
        a.notes.map(n => h('p', { class: 'dim' }, n)), a.blind.map(b => h('p', { class: 'dim' }, `${b.count.toLocaleString()} more ${b.count === 1 ? 'has' : 'have'} no ${b.column}, so ${b.count === 1 ? 'it isn’t' : 'they aren’t'} counted.`))),
      query(a.sql));
  }
  // Each part of a query on a line of its own. What stands in brackets stays together.
  const laid = sql => sql.replace(/\s+(FROM|(?:LEFT |CROSS )?JOIN|WHERE|GROUP BY|HAVING|ORDER BY|LIMIT|UNION)(?= )(?![^(]*\))/g, '\n$1');
  const query = sql => { const box = part('The query', 'It only reads', h('pre', { class: 'code' }, laid(sql)), h('p', { class: 'acts' }, button('Change it', () => { box.replaceChildren(...byHand(sql)); box.querySelector('textarea').focus(); }, ''), button('Copy', () => copy(sql), ''))); return box; };
  const start = () => put(heading(`Ask ${base.name}`), h('p', {}, ties().length ? 'Mellobell found which column leads to which, and follows those threads by itself.' : 'No column of one table names the rows of another yet. Each table still answers for itself.'), info.examples.length > 0 && h('div', { class: 'openers' }, info.examples.map(q => h('button', { type: 'button', onclick: () => { box.value = q; go(); } }, q))));
  const ties = () => info.ties;
  api('/api/desk/tables', { id: base.id }).then(d => { info = d; map = webOf(base, d.ties, open); web.replaceChildren(map.svg); if (wish.question) { box.value = wish.question; go(wish.sql ? { sql: wish.sql, was: wish.was } : {}); } else start(); }).catch(e => put(heading('This database can’t be asked right now.'), h('p', {}, e.message)));
  w.asking = halt;
  return [h('form', { class: 'inquire', onsubmit: e => { e.preventDefault(); go(); } }, box, h('button', { class: 'do main' }, 'Ask')), h('div', { class: 'body woven' }, reply, web)];
}

/* What each column holds, where it leads, and whether AI gets to know of it */
function columnRules(w, base, table, change) {
  const box = h('div', { class: 'body report' });
  const paint = ties => box.replaceChildren(h('header', {}, h('h1', {}, `What AI sees of ${table.name}`), h('p', {}, 'Switch a column off, and no assistant, agent or workflow learns that it exists. You still see it, search it and ask about it.')),
    grid([['Column', c => c.name, 'main'], ['Holds', c => HOLDS[c.kind]], ['Leads to', c => { const t = ties.find(x => x[0] === table.name && x[1] === c.name); return t ? `${t[2]}, by ${t[3]}` : ''; }],
      ['AI may see it', c => h('input', { type: 'checkbox', class: 'switch', checked: !c.apart, 'aria-label': `AI may see ${c.name}`, onchange: async e => { const yes = !e.target.checked; try { await change({ column: c.name, yes }); c.apart = yes; toast(yes ? `No AI sees ${c.name} from now on.` : `AI may see ${c.name} again.`); } catch (x) { e.target.checked = !!c.apart; toast(x.message, true); } } }), 'state']], table.columns));
  paint([]); api('/api/desk/tables', { id: base.id }).then(d => paint(d.ties)).catch(() => {}); return box;
}
