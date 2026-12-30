'use strict';
/* Databases that people make themselves: rows to edit, exports, an API and backups. The Rust engine in engine/ does the work. */
const HOLDS = { text: 'Text', number: 'Number', whole: 'Whole number', date: 'Date', yes: 'Yes or no', choice: 'One of a list' };
const EXPORTS = [
  ['csv', 'CSV', 'Opens in Excel, Numbers and Google Sheets'], ['parquet', 'Parquet', 'Small, typed files for pandas, Spark, DuckDB and BigQuery'],
  ['iceberg', 'Iceberg', 'Open tables for Spark, Trino, Snowflake and Databricks'],
  ['postgres', 'SQL for PostgreSQL', 'Tables and rows, ready for psql. Also for Supabase and Neon'], ['mysql', 'SQL for MySQL', 'Tables and rows, ready for MySQL and MariaDB'],
  ['json', 'JSON', 'One list of objects for each table, for web pages and scripts'], ['sqlite', 'SQLite', 'The whole database as one file that any language can open'],
];
const askBase = (what, body = {}) => api('/api/desk/bases', { do: what, ...body });
const textFile = go => pickSheet(async f => { try { await go((await sheetOf(f)).text, titleOf(f.name)); } catch (e) { toast(e.message, true); } });
// A value of a table as people read it. A date there can be of any year, so it always says which.
const fullDay = v => { const d = new Date(`${v}T12:00`); return isNaN(d) ? v : d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' }); };
const shownAs = (kind, v) => v == null ? '' : kind === 'yes' ? v === true || v === 1 || v === 'Yes' ? 'Yes' : 'No' : kind === 'date' ? fullDay(v) : typeof v === 'number' ? v.toLocaleString(undefined, { maximumFractionDigits: 6 }) : v;
const figured = v => (v ?? 0).toLocaleString(undefined, v && Math.abs(v) < 1 ? { maximumSignificantDigits: 2 } : { maximumFractionDigits: 2 });
// What couldn't be read as the rest of its column was. It is kept as it was written, and nothing is lost quietly.
const keptApart = notes => (notes || []).map(n => n.open ? `${n.value} in ${n.column} was read as ${day(n.date)}.` : `${n.count === 1 ? `“${n.odd[0].value}” isn’t` : `${n.count.toLocaleString()} values, such as “${n.odd[0].value}”, aren’t`} a ${n.kind === 'date' ? 'date' : 'number'}, so ${n.count === 1 ? 'it is' : 'they are'} kept in “${n.beside}”.`);

function bases(w) {
  let purpose = 'keep', wish = {}, data, at = JSON.parse(localStorage.getItem('base') || 'null'), tab = 'rows', making = false;
  const nav = h('nav', { class: 'side', 'aria-label': 'Databases' }), page = h('div', { class: 'page' });
  const base = () => data?.bases.find(b => b.id === at?.id), table = () => base()?.tables.find(t => t.name === at.table);
  const ask = (what, more) => askBase(what, { id: at.id, table: at.table, ...more });
  const pick = (id, name) => { at = { id, table: name }; making = false; localStorage.setItem('base', JSON.stringify(at)); paint(); };
  async function look() {
    data = await api('/api/desk/bases'); const b = base() || data.bases[0];
    at = b ? { id: b.id, table: b.tables.some(t => t.name === at?.table) ? at.table : b.tables[0]?.name, ...at?.id === b.id && at.all && { all: true } } : null; side();
  }
  const show = async () => { await look(); paint(); };
  function side() {
    nav.replaceChildren(...(data.bases.length ? data.bases.flatMap(b => [h('h3', {}, b.name), b.tables.length > 1 && !b.error && h('button', { class: 'under', 'aria-current': !making && b.id === at?.id && at.all ? 'true' : null, onclick: () => whole(b.id) }, 'Ask all tables'), ...b.tables.map(t => h('button', { class: 'under', 'aria-current': !making && b.id === at?.id && !at.all && t.name === at.table ? 'true' : null, onclick: () => pick(b.id, t.name) }, t.name, h('span', { class: 'dim' }, t.rows.toLocaleString())))].filter(Boolean)) : [h('h3', {}, 'No databases yet')]),
      h('span', { class: 'gap' }), h('button', { onclick: () => { making = true; paint(); } }, 'New database'), ...(data.removed.length ? [h('button', { onclick: gone }, 'Bring one back')] : []));
  }
  const whole = (id, said = {}) => { at = { id, table: at?.id === id ? at.table : null, all: true }; wish = said; making = false; localStorage.setItem('base', JSON.stringify(at)); paint(); };
  const gone = () => sheet(w, 'Bring back a removed database', [['name', 'Database', { choices: data.removed }]], async v => { at = { id: (await askBase('back', v)).id }; making = false; await show(); }, 'Bring back');
  function paint() {
    w.asking?.(); w.asking = null; side(); if (making || !base()) return page.replaceChildren(begin());
    if (base().error || !table()) return page.replaceChildren(h('div', { class: 'body' }, h('div', { class: 'lean' }, h('h1', {}, base().name), h('p', { class: 'bad' }, base().error || 'It has no tables.'), base().server && h('div', {}, button('Sign in again', () => serverSheet(w, `Sign in to ${base().server.host}`, 'Sign in', base().server, show), 'main'))), !base().server && copies()));
    if (at.all) return page.replaceChildren(...inquiry(w, base(), wish, (name, question) => { pick(at.id, name); if (question) { Object.assign(how, afresh, { of: at.id + at.table, wish: question }); tab = 'rows'; paint(); } }));
    if (base().kept && !LOOKS.includes(tab)) tab = 'rows'; const inside = { rows, predict: () => trained(w, { base: base(), table: table(), look: show }), connect, app: maker, copies, columns: () => columnRules(w, base(), table(), more => api('/api/desk/apart', { id: at.id, table: at.table, ...more }).then(async r => { await look(); return r; })), home: () => whereabouts(w, at.id, ask, show) }[tab]();
    page.replaceChildren(h('div', { class: 'tabs', role: 'tablist' }, [['rows', 'Rows'], ['columns', 'Columns'], ['predict', 'Predict'], ['app', 'App'], ['connect', 'API and code'], ['copies', 'Backups'], ['home', 'Where it lives']].filter(([id]) => !base().kept || LOOKS.includes(id)).map(([id, name]) => h('button', { role: 'tab', 'aria-selected': String(tab === id), onclick: () => { tab = id; paint(); } }, name))), ...[inside].flat());
  }

  /* A new one: say it, open a file, or design it */
  function begin() {
    const words = h('textarea', { rows: 3, 'aria-label': 'What to keep track of', placeholder: 'For example: tools we lend to the workshop, who has each one, and when it is due back' });
    const draft = button('Suggest tables', oops(async () => { draft.textContent = 'Thinking…'; try { design((await askBase('draft', { words: words.value })).draft); } finally { draft.textContent = 'Suggest tables'; } }), 'main');
    return h('div', { class: 'body' }, h('div', { class: 'start' }, h('h1', {}, { keep: 'What do you want to keep track of?', predict: 'What should the model learn from?', app: 'What is your app about?' }[purpose]), h('p', {}, { keep: 'Say it in your own words. A model on this computer suggests the tables, and you change what you like before anything is made.', predict: 'It learns from past rows with a known outcome. Open a file that has some, or try it with an example.', app: 'An app needs a place for its data. Say what that is, and a model on this computer suggests the tables.' }[purpose]), words, h('div', { class: 'ends', style: 'justify-content:start' }, draft),
      h('div', { class: 'or' }, [
        ['Open a file', 'Make a table from an Excel or CSV file, with its rows', () => textFile(opened)],
        ['Design it yourself', 'Name the columns and say what each one holds', () => design({ name: '', tables: [{ name: 'Items', columns: [{ name: 'Name', kind: 'text' }] }] })],
        ['Open one from a server', 'Use a database that a colleague moved to PostgreSQL', () => fromServer(w, async id => { at = { id }; making = false; await show(); })],
        ['Try it with an example', '2,000 made-up machine readings, good for training a first model', oops(async () => { at = { id: (await askBase('create', { sample: 'machines' })).id }; making = false; tab = purpose === 'keep' ? 'rows' : purpose; purpose = 'keep'; await show(); })],
        ['Try it with castings', 'Made-up castings from 60 heats, to predict strength. Parts of one heat stay together in the test', oops(async () => { at = { id: (await askBase('create', { sample: 'castings' })).id }; making = false; tab = purpose === 'keep' ? 'rows' : purpose; purpose = 'keep'; await show(); })],
      ].map(([name, about, go]) => h('button', { onclick: go }, h('b', {}, name), h('span', {}, about))))));
  }
  async function opened(csv, name) { const seen = await askBase('look', { csv }); design({ name, tables: [{ name, columns: seen.columns }] }, csv, seen.rows, seen.notes); }
  function design(draft, csv, count, notes) {
    const name = h('input', { value: draft.name, required: true, maxLength: 60, placeholder: 'Name of the database' }), tables = h('div', { class: 'design' });
    const line = (c, box) => { const kind = h('select', { 'aria-label': 'Holds', onchange: () => list.style.visibility = kind.value === 'choice' ? '' : 'hidden' }, Object.entries(HOLDS).map(([k, t]) => h('option', { value: k }, t))), list = h('input', { 'aria-label': 'Its choices, with commas between them', placeholder: 'Choices, with commas between', value: (c.choices || []).join(', ') }), row = h('div', { class: 'line' }, h('input', { value: c.name, 'aria-label': 'Column', placeholder: 'Column', disabled: !!csv }), kind, list, csv ? h('span') : h('button', { class: 'do small', type: 'button', 'aria-label': 'Remove this column', onclick: () => box.children.length > 1 && row.remove() }, '×')); row.held = [list.value, c.choices]; kind.value = c.kind in HOLDS ? c.kind : 'text'; kind.onchange?.(); list.style.visibility = kind.value === 'choice' ? '' : 'hidden'; return row; };
    const add = t => { const box = h('div', { class: 'design' }); box.append(...t.columns.map(c => line(c, box))); tables.append(h('fieldset', {}, h('input', { value: t.name, 'aria-label': 'Table', placeholder: 'Table', required: true }), box, !csv && h('div', {}, h('button', { class: 'plain', type: 'button', onclick: () => { box.append(line({ name: '', kind: 'text' }, box)); box.lastChild.firstChild.focus(); } }, 'Add a column')))); };
    draft.tables.forEach(add); const error = h('p', { class: 'error', role: 'alert' });
    const read = () => [...tables.children].map(f => ({ name: f.children[0].value.trim(), columns: [...f.children[1].children].map(r => ({ name: r.children[0].value.trim(), kind: r.children[1].value, ...r.children[1].value === 'choice' && { choices: r.held[1] && r.children[2].value === r.held[0] ? r.held[1] : r.children[2].value.split(',').map(x => x.trim()).filter(Boolean) } })).filter(c => c.name) }));
    page.replaceChildren(h('div', { class: 'body' }, h('form', { class: 'lean', onsubmit: async e => { e.preventDefault(); error.textContent = ''; try { at = { id: (await askBase('create', { name: name.value, tables: read(), csv })).id }; making = false; tab = purpose === 'keep' ? 'rows' : purpose; purpose = 'keep'; await show(); toast('Your database is ready.'); } catch (x) { error.textContent = x.message; } } },
      h('h1', {}, csv ? `${many(count, 'row')} to bring in` : 'Is this what you want to keep?'), keptApart(notes).map(t => h('p', { class: 'note' }, t)), h('p', {}, csv ? 'Check what each column holds. Nothing is made until you say so.' : 'Rename, add or remove anything. Nothing is made until you say so.'), h('label', { style: 'max-width:320px' }, 'Name of the database', name), tables,
      !csv && h('div', {}, h('button', { class: 'plain', type: 'button', onclick: () => add({ name: '', columns: [{ name: 'Name', kind: 'text' }] }) }, 'Add a table')), error, h('div', { class: 'ends' }, h('button', { class: 'do', type: 'button', onclick: paint }, 'Back'), h('button', { class: 'do main' }, 'Create database')))));
  }

  const LOOKS = ['rows', 'connect']; // What is there to do with a list that RattleOS writes itself.

  /* Rows: a table that is edited where it stands */
  const how = { search: '', sort: null, down: false, from: 0, where: [] }, STEP = 200, afresh = { search: '', sort: null, down: false, from: 0, where: [], said: null };
  function rows() {
    const t = table(), box = h('div', { class: 'body' }), told = h('div', { class: 'found-in', hidden: true, 'aria-live': 'polite' }), foot = h('div', { class: 'tools', style: 'border:0;border-top:1px solid var(--line)' }), chosen = new Set(); let found = { rows: [], total: 0 }, wait;
    if (how.of !== at.id + at.table) Object.assign(how, afresh, { of: at.id + at.table });
    const load = oops(async focus => {
      found = await ask('rows', { search: how.search, sort: how.sort, down: how.down, from: how.from, where: how.where, limit: STEP }); if (!found.rows.length && how.from) { how.from = 0; return load(); }
      await look(); undo.disabled = !base().undo; undo.title = base().undo ? `Undo: ${base().undo}` : 'Nothing to undo'; draw(); if (focus) cell(...focus)?.focus();
    });
    const cell = (r, c) => box.querySelector(`[data-at="${r}:${c}"]`);
    const set = (id, c, value, focus) => oops(async () => { if (id === null) { if (value === '') return; await ask('add', { values: { [c.name]: value } }); how.search = search.value = ''; if (!how.sort) how.from = Math.floor(found.total / STEP) * STEP; await load(); const last = found.rows.length - 1; cell(how.sort ? 0 : last, focus[1])?.focus(); } else { await ask('edit', { row: id, values: { [c.name]: value === '' ? null : value } }); await load(focus); } })();
    function edit(td, r, i, start) {
      if (base().kept) return;
      const c = t.columns[i], row = found.rows[r], old = row?.[i + 1]; let over = false;
      const input = c.kind === 'yes' || c.kind === 'choice' ? h('select', {}, h('option', { value: '' }, ''), (c.kind === 'yes' ? ['Yes', 'No'] : c.choices).map(x => h('option', { value: x }, x))) : h('input', { type: 'text', inputMode: ['number', 'whole'].includes(c.kind) ? 'decimal' : null, placeholder: c.kind === 'date' ? fullDay(nowDay()) : null });
      input.value = start ?? (old == null ? '' : c.kind === 'yes' ? old ? 'Yes' : 'No' : c.kind === 'date' ? fullDay(old) : old); const was = start == null ? input.value : null; input.setAttribute('aria-label', c.name);
      const end = (keep, to) => { if (over) return; over = true; if (keep && input.value !== was) set(row ? row[0] : null, c, input.value.trim(), to || [r, i]); else { draw(); cell(...to || [r, i])?.focus(); } };
      input.onkeydown = e => { e.stopPropagation(); if (e.key === 'Enter') { e.preventDefault(); end(true, row ? [r + 1, i] : [r, i]); } else if (e.key === 'Tab') { e.preventDefault(); end(true, [r, Math.max(0, Math.min(t.columns.length - 1, i + (e.shiftKey ? -1 : 1)))]); } else if (e.key === 'Escape') end(false); };
      input.onblur = () => end(true); td.replaceChildren(input); input.focus(); if (start == null) input.select?.();
    }
    const keys = (e, td, r, i) => {
      if (e.target !== td) return; const to = { ArrowDown: [r + 1, i], ArrowUp: [r - 1, i], ArrowLeft: [r, i - 1], ArrowRight: [r, i + 1] }[e.key];
      if (to) { e.preventDefault(); cell(...to)?.focus(); } else if (e.key === 'Enter' || e.key === 'F2') { e.preventDefault(); edit(td, r, i); } else if (!base().kept && ['Backspace', 'Delete'].includes(e.key) && found.rows[r] && found.rows[r][i + 1] != null) { e.preventDefault(); set(found.rows[r][0], t.columns[i], '', [r, i]); } else if (e.key.length === 1 && !e.metaKey && !e.ctrlKey && !e.altKey) { e.preventDefault(); edit(td, r, i, ['text', 'number', 'whole', 'date'].includes(t.columns[i].kind) ? e.key : null); }
    };
    const line = (row, r) => h('tr', { class: row ? '' : 'fresh' }, h('td', { class: 'pickup' }, base().kept ? row[0] : row ? h('label', { class: 'tick', style: 'gap:0;font-size:var(--small);color:var(--dim)' }, h('input', { type: 'checkbox', checked: chosen.has(row[0]), 'aria-label': `Row ${row[0]}`, onchange: e => { e.target.checked ? chosen.add(row[0]) : chosen.delete(row[0]); bottom(); } }), row[0]) : 'New'),
      t.columns.map((c, i) => { const v = row ? shownAs(c.kind, row[i + 1]) : '', td = h('td', { tabIndex: 0, 'data-secret': c.apart ? 'apart' : null, 'data-at': `${r}:${i}`, class: ['number', 'whole'].includes(c.kind) ? 'num' : '', title: v.length > 40 ? v : null, onkeydown: e => keys(e, td, r, i), ondblclick: () => edit(td, r, i), onclick: () => !row && edit(td, r, i) }, h('span', {}, v)); return td; }));
    function draw() {
      const y = box.scrollTop, x = box.scrollLeft;
      box.replaceChildren(h('table', { class: 'cells' }, h('thead', {}, h('tr', {}, h('th', { class: 'pickup' }), t.columns.map(c => h('th', { scope: 'col', 'data-secret': c.apart ? 'apart' : null, class: ['number', 'whole'].includes(c.kind) ? 'num' : '', 'aria-sort': how.sort === c.name ? how.down ? 'descending' : 'ascending' : null }, h('button', { type: 'button', title: `${HOLDS[c.kind]}. Click to sort`, onclick: () => { how.down = how.sort === c.name && !how.down; how.sort = c.name; how.led = false; how.from = 0; load(); } }, c.name))))), h('tbody', {}, found.rows.map(line), !base().kept && line(null, found.rows.length))));
      box.scrollTop = y; box.scrollLeft = x; search.placeholder = `Search or ask: ${example()}`; bottom();
    }
    const bottom = () => foot.replaceChildren(...(chosen.size ? [h('span', {}, `${many(chosen.size, 'row')} chosen`), button('Remove', oops(async () => { const n = chosen.size; await ask('remove', { ids: [...chosen] }); chosen.clear(); await load(); toast(`Removed ${many(n, 'row')}. Undo brings ${n === 1 ? 'it' : 'them'} back.`); }), '')] : [h('span', { class: 'dim' }, found.total > STEP ? `${(how.from + 1).toLocaleString()} to ${(how.from + found.rows.length).toLocaleString()} of ${many(found.total, 'row')}` : many(found.total, 'row')), found.total > STEP && h('span', {}, h('button', { class: 'do small', disabled: !how.from, onclick: () => { how.from -= STEP; load(); } }, 'Previous'), ' ', h('button', { class: 'do small', disabled: how.from + STEP >= found.total, onclick: () => { how.from += STEP; load(); } }, 'Next'))]).filter(Boolean));
    /* The field searches while somebody types. Words that the table understands, such as "ends in the next 60 days" or "over 3000 per
       site", become conditions that can be taken off one by one. */
    let turn = 0;
    const look2 = oops(async () => {
      const mine = ++turn, text = search.value.trim(); let a = null;
      if (text) { [a] = (await ask('asked', { question: text })).answers; if (mine !== turn) return; if (a.unknown.length || !(a.where.length || a.groups || a.sort || a.what !== 'rows')) a = { ...a, lost: a.unknown }; }
      const knows = a && !a.lost; Object.assign(how, { search: knows ? '' : text, where: knows ? a.where : [], from: 0, said: a, asked: text }, knows && a.sort ? { sort: a.sort, down: a.down, led: true } : how.led ? { sort: null, down: false, led: false } : {}); await load(); tellIt();
    });
    function tellIt() {
      const a = how.said, without = i => { const where = how.where.filter((_, k) => k !== i); how.said = !where.length ? null : { ...a, where, said: a.said.filter((_, k) => k !== i), cut: true, groups: null, blind: [] }; how.where = where; how.from = 0; search.value = ''; load().then(tellIt); };
      if (a?.apart) told.setAttribute('data-secret', 'apart'); else told.removeAttribute('data-secret');
      if (!a) { told.hidden = true; return told.replaceChildren(); } told.hidden = false; const sum = !a.cut && a.sum?.value != null && a.sum;
      const each = v => (a.step ? v : shownAs(t.columns.find(c => c.name === a.by)?.kind, v)) || 'Empty', place = ['highest', 'lowest'].includes(a.rank) ? 2 : 1, best = a.rank && a.groups?.[0]?.[place] != null && a.groups[0], does = { sum: 'comes to', avg: 'is on average', max: 'is at most', min: 'is at least' };
      if (a.lost) { told.hidden = !(a.lost.length && !found.total); return told.replaceChildren(h('p', {}, `This table doesn’t know ${anyOf(a.lost.map(x => `“${x}”`))}. You can ask by ${list3(t.columns.filter(c => !/, as written$/.test(c.name)).slice(0, 5).map(c => c.name))}, for example “${example()}”.`)); }
      told.replaceChildren(...[h('p', { class: 'headline' }, h('b', {}, a.where.length ? `${found.total.toLocaleString()} of ${table().rows.toLocaleString()}` : many(found.total, 'row')), sum && [sum, ...a.also].map(s => h('span', {}, `${s.column} ${does[s.is]} `, h('b', {}, figured(s.value)))), best && h('span', {}, h('b', {}, each(best[0])), ` ${a.groups[1]?.[place] === best[place] ? 'and others have' : 'has'} the ${a.rank}${place === 2 ? ` ${a.sum.column}, ${figured(best[2])}` : ''}`), !a.cut && h('button', { class: 'plain', type: 'button', onclick: oops(async () => { await api('/api/desk/pins', { question: how.asked, base: at.id, table: at.table }); toast('It is on the start screen, worked out anew each time.'); }) }, 'Show it when I open Mellobell'), a.path?.length > 0 && h('button', { class: 'plain', type: 'button', onclick: () => whole(at.id, { question: how.asked }) }, 'See how the tables lead there')),
        a.said.length > 0 && h('div', { class: 'terms' }, a.said.map((words, i) => h('span', {}, words, h('button', { type: 'button', 'aria-label': `Without: ${words}`, title: 'Take this off', onclick: () => without(i) }, '×')))),
        a.notes.map(n => h('p', { class: 'dim' }, n)), a.blind.map(b => h('p', {}, `${b.count.toLocaleString()} more ${b.count === 1 ? 'has' : 'have'} no ${b.column}, so ${b.count === 1 ? 'it isn’t' : 'they aren’t'} counted. `, h('button', { class: 'plain', type: 'button', onclick: () => { how.where = b.where; how.said = { ...a, where: b.where, said: b.where.map(c => c.is === 'empty' ? `${c.column} is empty` : a.said[a.where.findIndex(x => x.column === c.column && x.is === c.is)] || c.column), cut: true, groups: null, blind: [] }; load().then(tellIt); } }, b.count === 1 ? 'Show it' : 'Show them'))),
        a.groups && grid([[a.step ? capital(a.step) : a.by, g => each(g[0]), 'main'], ['Rows', g => g[1].toLocaleString(), 'num'], ...(sum ? [[({ avg: 'Average ', max: 'Highest ', min: 'Lowest ' }[sum.is] || '') + sum.column, g => figured(g[2]), 'num']] : [])], a.rank && a.few ? a.groups.slice(0, a.few) : a.groups)].flat(2).filter(Boolean));
    }
    const example = () => { if (base().kept) return 'what did it cost this week, and what was slow?'; const when = t.columns.find(c => c.kind === 'date'), much = t.columns.find(c => ['number', 'whole'].includes(c.kind)), kind = t.columns.find(c => c.kind === 'choice') || t.columns.find(c => c.kind === 'text'); return when ? `${when.name.toLowerCase()} in the ${found.rows.length && found.rows.every(r => !(r[t.columns.indexOf(when) + 1] > nowDay())) ? 'last' : 'next'} 30 days` : much ? `${much.name.toLowerCase()} over 100` : `how many per ${kind.name.toLowerCase()}`; };
    const search = h('input', { type: 'search', class: 'asks-here', placeholder: `Search or ask: ${example()}`, 'aria-label': 'Search or ask this table', value: how.asked || '', oninput: () => { clearTimeout(wait); wait = setTimeout(look2, 200); }, onkeydown: e => { if (e.key === 'Enter') { clearTimeout(wait); look2(); } } });
    if (how.wish) { search.value = how.wish; how.wish = ''; setTimeout(look2, 0); } else setTimeout(tellIt, 0);
    const undo = button('Undo', oops(async () => { toast(`Undid: ${(await ask('undo')).undid}`); await show(); }), '');
    w.undo = () => undo.disabled || undo.click(); load();
    if (base().kept) return [h('div', { class: 'tools' }, search, h('span', { class: 'gap' }), h('span', { class: 'dim' }, 'Mellobell writes this list'), button('Export', exports, 'main')), told, box, foot];
    return [h('div', { class: 'tools' }, search, h('span', { class: 'gap' }), undo, button('Add column', column, ''), button('Import', () => textFile(async csv => { const r = await ask('import', { csv }); await load(); toast(`Added ${many(r.added, 'row')}.${r.unused?.length ? ` Left out: ${r.unused.join(', ')}.` : ''} ${keptApart(r.notes).join(' ')}`); }), ''), button('Export', exports, 'main')), told, box, foot];
  }
  const column = () => { const list = h('input', { placeholder: 'For One of a list: its choices, with commas between' }); sheet(w, `Add a column to ${at.table}`, [['name', 'Name', { required: true, maxLength: 60 }], ['kind', 'What it holds', { choices: Object.values(HOLDS) }]], async v => { const kind = Object.keys(HOLDS).find(k => HOLDS[k] === v.kind); await ask('column', { column: { name: v.name, kind, ...kind === 'choice' && { choices: list.value.split(',').map(x => x.trim()).filter(Boolean) } } }); await show(); }, 'Add column', { show: [h('label', {}, 'Choices', list)] }); };
  const exports = () => { const kept = localStorage.getItem('export') || 'csv', where = h('input', { placeholder: 's3://bucket/folder, if the tables will be copied there' }), place = h('label', { hidden: kept !== 'iceberg' }, 'Iceberg keeps full addresses. Where will the tables be?', where); sheet(w, `Export ${base().name}`, [], async () => { const format = page.parentNode.parentNode.querySelector('.forms input:checked').value; localStorage.setItem('export', format); const r = await ask('export', { format, location: where.value }); toast(`Saved ${r.files.map(f => f.split('/').pop()).join(', ')} in ${data.exports}.`); await askBase('show'); }, 'Export', { show: [h('div', { class: 'forms' }, EXPORTS.map(([id, name, about]) => h('label', {}, h('input', { type: 'radio', name: 'format', value: id, checked: id === kept, onchange: () => { place.hidden = id !== 'iceberg'; } }), h('b', {}, name), h('span', {}, about)))), place] }); };

  /* An app on this table, as files that people can change */
  function maker() {
    const box = h('div', { class: 'body' }), RIGHTS = [['add', 'Add rows'], ['edit', 'Change rows'], ['remove', 'Remove rows']];
    const visitApp = oops(async (what, more) => { const tabTo = window.open('', '_blank'); try { const r = await ask(what, more); if (tabTo) { tabTo.opener = null; tabTo.location = r.address; } else visit(r.address); await look(); draw(); } catch (e) { tabTo?.close(); throw e; } });
    const setUp = () => { const boxes = RIGHTS.map(([id, name]) => [id, h('input', { type: 'checkbox', checked: id !== 'remove' }), name]), name = h('input', { value: base().app?.name || base().name.replace(/ \(made up\)$/, ''), maxLength: 60, required: true });
      return h('form', { class: 'lean', onsubmit: e => { e.preventDefault(); visitApp('make app', { name: name.value, may: boxes.filter(b => b[1].checked).map(b => b[0]) }); } }, h('h1', {}, `Make an app for ${at.table}`), h('p', {}, 'A web page with your rows, a search and a form. It works at once, updates by itself, and every file of it is yours to change.'), h('label', { style: 'max-width:320px' }, 'Name', name),
        h('div', {}, h('b', {}, 'People who use it may'), h('div', { class: 'ticks', style: 'margin-top:8px' }, h('label', { class: 'tick' }, h('input', { type: 'checkbox', checked: true, disabled: true }), 'See rows'), boxes.map(([, i, text]) => h('label', { class: 'tick' }, i, text)))), h('div', { class: 'ends', style: 'justify-content:start' }, h('button', { class: 'do main' }, 'Make the app'))); };
    async function draw() {
      const a = base().app; if (!a || a.again) return box.replaceChildren(setUp());
      const coders = h('div', { class: 'ends', style: 'justify-content:start' }), change = t => oops(async () => { await ask('keep app'); await api('/api/desk/toolbox', { id: t.id, do: 'run', what: t.run[0], folder: a.folder }); await look(); draw(); toast(`${t.name} opens in the app’s folder. This version is kept.`); })();
      box.replaceChildren(h('div', { class: 'lean' }, h('h1', {}, a.name), h('p', {}, `Shows ${a.table}. People may ${['see', ...a.may.filter(m => m !== 'find').map(m => m === 'edit' ? 'change' : m)].join(', ')} rows, and the Rattle kernel checks each request.`), h('div', { class: 'ends', style: 'justify-content:start' }, button('Open', () => visitApp('open app'), 'main'), button('Start over', () => { base().app.again = true; draw(); }, '')),
        h('h2', {}, 'Change it'), h('p', {}, 'Plain HTML, CSS and JavaScript, with nothing to install or build. Open its folder in the tool you like. Mellobell keeps this version first.'), coders, h('code', {}, a.folder),
        a.earlier.length > 0 && [h('h2', {}, 'Earlier versions'), grid([['Kept', v => new Date(v.replace(/^(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)/, '$1-$2-$3T$4:$5:$6')).toLocaleString(), 'main'], ['', v => button('Go back to this', oops(async () => { await ask('earlier app', { version: v }); await look(); draw(); toast('Done. The version from before is in this list too.'); })), 'acts stay']], a.earlier)]));
      const found = (await api('/api/desk/toolbox')).tools.filter(t => t.installed && ['claude', 'codex', 'cursor', 'vscode', 'code', 'gemini', 'opencode', 'aider', 'zed'].includes(t.id)); coders.replaceChildren(...found.length ? found.map(t => button(t.name, () => change(t), '')) : [button('See coding tools', () => launch('tools'), '')]);
    }
    draw(); return box;
  }

  /* API and code */
  function connect() {
    const box = h('div', { class: 'body' }), code = h('pre', { class: 'code' }); let language = localStorage.getItem('language') || 'typescript', made;
    const LANGUAGES = { typescript: 'TypeScript', python: 'Python', curl: 'curl', openapi: 'OpenAPI' }, address = () => `${data.api || 'http://127.0.0.1:4180'}/${at.id}`, key = () => made || 'YOUR_KEY';
    const EXAMPLE = { typescript: () => `import { connect } from './database.ts';\n\nconst db = connect('${address()}', '${key()}');\nconst { rows } = await db(${JSON.stringify(at.table)}).find({ limit: 20 });`, python: () => `from database import Database\n\ndb = Database("${address()}", "${key()}")\nrows = db.find(${JSON.stringify(at.table)}, limit=20)["rows"]`, curl: () => `curl '${address()}/tables/${encodeURIComponent(at.table)}?limit=20' \\\n  -H 'Authorization: Bearer ${key()}'` };
    const speak = oops(async () => { code.textContent = language === 'curl' ? EXAMPLE.curl() : (EXAMPLE[language] ? EXAMPLE[language]() : (await ask('code', { language })).text); });
    const draw = oops(async () => {
      const held = await ask('keys');
      box.replaceChildren(h('div', { class: 'lean' }, h('h1', {}, data.api ? 'The API is on' : 'Use this database from your own app'), h('p', {}, data.api ? 'Programs on this computer can reach it. The Rattle kernel decides every request, from what its key may do.' : 'Switch the API on, make a key, and copy the code. Every table gets one: find, add, edit, remove, and live changes.'),
        h('div', { class: 'ends', style: 'justify-content:start;align-items:center' }, button(data.api ? 'Switch off' : 'Switch on', oops(async () => { await askBase('api', { on: !data.api }); await look(); draw(); }), data.api ? '' : 'main'), data.api && h('code', {}, address())),
        h('h2', {}, 'Keys'), h('p', {}, 'Each key says what it may do with which table. Nothing else gets in.'),
        held.keys.length > 0 && grid([['For', k => k.name, 'main'], ['May', k => Object.entries(k.allow).map(([t, a]) => `${t}: ${a.map(x => x === 'find' ? 'read' : x).join(', ')}`).join('; ')], ['', k => button('Remove', oops(async () => { await ask('keys', { remove: k.id }); draw(); })), 'acts stay']], held.keys),
        made && h('div', { class: 'note', 'data-secret': '' }, h('span', {}, 'Copy this key now. It is never shown again. ', h('code', {}, made)), button('Copy', () => copy(made))), h('div', {}, button('Make a key', makeKey, '')),
        h('h2', {}, 'Code'), h('div', { class: 'tabs', style: 'padding:0' }, Object.entries(LANGUAGES).map(([id, name]) => h('button', { 'aria-selected': String(id === language), onclick: () => { language = id; localStorage.setItem('language', id); draw(); } }, name))), code,
        h('div', { class: 'ends', style: 'justify-content:start' }, button('Copy', () => copy(code.textContent), ''), language !== 'curl' && button({ typescript: 'Save database.ts', python: 'Save database.py', openapi: 'Save openapi.json' }[language], oops(async () => { const r = await ask('code', { language }); save(r.name, r.text); }), '')),
        language !== 'curl' && language !== 'openapi' && h('p', {}, 'That file has no dependencies. It knows your tables and columns, so your editor completes them. Save it again after you change a table.')));
      speak();
    });
    const makeKey = () => { const boxes = []; sheet(w, 'Make a key', [['name', 'What is it for?', { required: true, maxLength: 40, placeholder: 'For example: the dashboard' }]], async v => { const allow = {}; for (const [t, a, i] of boxes) if (i.checked) (allow[t] ||= []).push(a); made = (await ask('keys', { make: { name: v.name, allow } })).made; draw(); }, 'Make key', { show: [base().tables.map(t => h('div', {}, h('b', {}, t.name), h('div', { class: 'ticks', style: 'margin-top:6px' }, [['find', 'Read'], ['add', 'Add'], ['edit', 'Edit'], ['remove', 'Remove']].map(([a, name]) => { const i = h('input', { type: 'checkbox', checked: a === 'find' }); boxes.push([t.name, a, i]); return h('label', { class: 'tick' }, i, name); }))))] }); };
    draw(); return box;
  }

  function copies() {
    const box = h('div', { class: 'body' });
    const draw = oops(async (more = {}) => { const r = await ask('backups', more); const list = r.copies;
      box.replaceChildren(suspect(w, r, async body => { await ask('backups', body); await show(); }), h('div', { class: 'lean' }, h('h1', {}, list.length ? 'Any of these can come back' : 'No copies yet'), h('p', {}, 'Mellobell makes a checked copy every hour in which something changed, and one before each change to the columns. Each is compared with the last clean one, which always stays. Restoring keeps today’s version as a copy too.'), h('div', { class: 'ends', style: 'justify-content:start' }, button('Back up now', async () => { await draw({ make: true }); toast('Backed up and checked.'); }, 'main'), button('Remove this database', () => sheet(w, `Remove ${base().name}?`, [], async () => { await askBase('delete', { id: at.id }); at = null; await show(); toast('Removed. Bring one back, on the left, returns it.'); }, 'Remove'), '')),
        list.length > 0 && grid([['Copy', c => typeof c === 'string' ? c : new Date(c.at || c.when || c.made).toLocaleString(), 'main'], ['Size', c => c.size ? `${Math.max(1, Math.round(c.size / 1024)).toLocaleString()} KB` : '', 'num'], ['', c => c.odd ? mark('bad', 'Not clean') : c.clean ? mark('ok', 'The last clean one') : '', 'state'], ['', c => button('Restore', () => sheet(w, 'Go back to this copy?', [], async () => { const said = await ask('backups', { restore: c.name || c }); await show(); toast(said.closed ? 'Restored. The damaged tables couldn’t say what was kept from AI, so every column is kept from it now.' : 'Restored.'); }, 'Restore')), 'acts stay']], list))); });
    draw(); return box;
  }

  w.el.addEventListener('keydown', e => { if ((e.metaKey || e.ctrlKey) && !e.shiftKey && e.key === 'z' && tab === 'rows' && !e.target.closest('input,textarea')) { e.preventDefault(); w.undo?.(); } });
  const tick = setInterval(() => { if (data?.api && tab === 'rows' && !document.hidden && base() && !w.el.querySelector('.sheet,.cells input:not([type=checkbox]),.cells select,.cells input:checked') && !w.el.classList.contains('away')) look().then(() => paintQuiet()); }, 4000);
  let shown = ''; const paintQuiet = () => { const now = JSON.stringify([at, table()?.rows, base()?.undo]); if (shown && now !== shown && !at?.all && !page.contains(document.activeElement)) paint(); shown = now; };
  w.closed = () => { clearInterval(tick); w.asking?.(); };
  page.append(h('p', { class: 'none' }, 'Opening…')); show().catch(e => page.replaceChildren(h('p', { class: 'none bad' }, e.message)));
  return { show: h('div', { class: 'split wide' }, nav, page), go: to => { if (to.file) return show().then(() => { making = true; side(); return opened(to.file.text, to.file.name); }).catch(e => toast(e.message, true)); if (['new', 'train', 'app'].includes(to.at)) { purpose = { new: 'keep', train: 'predict', app: 'app' }[to.at]; making = to.at === 'new'; if (to.at !== 'new') tab = purpose; if (data) paint(); } else if (to.id) { at = to.all ? { id: to.id, all: true } : to; if (to.all) { wish = { question: to.question, sql: to.sql, was: to.was }; making = false; return show(); } tab = to.tab || 'rows'; making = false; if (to.question) Object.assign(how, afresh, { of: at.id + at.table, wish: to.question }); show(); } } };
}
