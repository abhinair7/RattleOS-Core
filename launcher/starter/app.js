// A small app on one table of a Rattle OS database. It is yours to change: there is nothing to build and nothing to install.
// Its name, table and columns are in app.json. What it may do is set by its key, and the Rattle kernel checks every request.

const $ = id => document.getElementById(id);
const app = await (await fetch('app.json')).json();
const api = new URL('..', location.href).href + 'tables/' + encodeURIComponent(app.table);
const keep = 'key'; // Each app has an address of its own, so no other app can read this.
if (location.hash.length > 1) {
  localStorage.setItem(keep, location.hash.slice(1));
  history.replaceState(null, '', location.pathname);
}

async function ask(path = '', method = 'GET', body) {
  const answer = await fetch(api + path, { method, headers: { Authorization: `Bearer ${localStorage.getItem(keep)}` }, body: body && JSON.stringify(body) });
  const said = await answer.json();
  if (!answer.ok) throw Error(answer.status === 401 ? 'Open this app from Rattle OS once, so that it gets its key.' : said.error);
  return said;
}

function make(tag, props = {}, ...inside) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...inside.filter(x => x != null && x !== false)); // As text, so nothing in a row can run as code.
  return e;
}

const isNumber = c => c.kind === 'number' || c.kind === 'whole';
const show = (c, v) => v == null ? '' : c.kind === 'yes' ? (v ? 'Yes' : 'No') : c.kind === 'date' ? new Date(v + 'T00:00').toLocaleDateString() : isNumber(c) ? v.toLocaleString() : v;
const may = what => app.may.includes(what);
let limit = 50, turn = 0;

function say(text) {
  $('say').textContent = text;
  setTimeout(() => { $('say').textContent = ''; }, 5000);
}

async function load() {
  const mine = ++turn;
  try {
    const { rows, total } = await ask(`?limit=${limit}&sort=id&search=${encodeURIComponent($('search').value)}`);
    if (mine !== turn) return; // A newer search is on its way.
    const line = row => {
      const tr = make('tr', {}, ...app.columns.map(c => make('td', { className: isNumber(c) ? 'num' : '' }, show(c, row[c.name]))));
      if (may('edit') || may('remove')) Object.assign(tr, { className: 'open', tabIndex: 0, onclick: () => edit(row), onkeydown: e => e.key === 'Enter' && edit(row) });
      return tr;
    };
    $('rows').replaceChildren(rows.length ? make('table', {}, make('thead', {}, make('tr', {}, ...app.columns.map(c => make('th', { className: isNumber(c) ? 'num' : '' }, c.name)))), make('tbody', {}, ...rows.map(line))) : make('p', {}, $('search').value ? 'Nothing matches.' : 'Nothing here yet.'));
    $('count').textContent = total > rows.length ? `${rows.length} of ${total.toLocaleString()}` : `${total.toLocaleString()} in all`;
    $('more').hidden = total <= rows.length;
  } catch (e) {
    $('rows').replaceChildren(make('p', {}, e.message));
  }
}

function edit(row) {
  const inputs = app.columns.map(c => {
    const list = c.kind === 'yes' ? ['yes', 'no'] : c.choices;
    const value = row?.[c.name] == null ? '' : c.kind === 'yes' ? (row[c.name] ? 'yes' : 'no') : row[c.name];
    const input = list ? make('select', {}, ...['', ...list].map(x => make('option', { value: x }, x))) : make('input', { type: c.kind === 'date' ? 'date' : 'text' });
    input.value = value;
    input.disabled = Boolean(row) && !may('edit');
    return [c, input, value];
  });
  const wrong = make('small', { role: 'alert' });
  const attempt = work => async e => {
    e.preventDefault();
    try { await work(); $('form').close(); await load(); } catch (x) { wrong.textContent = x.message; }
  };
  const save = attempt(() => {
    const values = Object.fromEntries(inputs.filter(([, i, was]) => i.value !== String(was)).map(([c, i]) => [c.name, i.value || null]));
    if (row) return Object.keys(values).length ? ask(`/${row.id}`, 'PATCH', values) : null;
    return ask('', 'POST', values);
  });
  $('form').replaceChildren(make('form', { onsubmit: save },
    ...inputs.map(([c, i]) => make('label', {}, c.name, i)), wrong,
    make('div', { className: 'ends' },
      row && may('remove') && make('button', { type: 'button', onclick: attempt(async () => { await ask(`/${row.id}`, 'DELETE'); say('Removed. Undo in Rattle OS brings it back.'); }) }, 'Remove'),
      make('button', { type: 'button', onclick: () => $('form').close() }, 'Cancel'),
      (!row || may('edit')) && make('button', { className: 'main' }, row ? 'Save' : 'Add'))));
  $('form').showModal();
}

// Changes that other people and programs make appear by themselves.
async function follow() {
  try {
    const answer = await fetch(new URL('../live', location.href), { headers: { Authorization: `Bearer ${localStorage.getItem(keep)}` } });
    if (!answer.ok) return;
    const reader = answer.body.pipeThrough(new TextDecoderStream()).getReader();
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      if (value.includes('data:') && !$('form').open) load();
    }
  } catch { /* Rattle OS was stopped. Try again soon. */ }
  setTimeout(follow, 3000);
}

document.title = $('name').textContent = app.name;
$('add').hidden = !may('add');
$('add').onclick = () => edit();
$('more').onclick = () => { limit += 200; load(); };
let wait;
$('search').oninput = () => { clearTimeout(wait); wait = setTimeout(load, 150); };
await load();
follow();
