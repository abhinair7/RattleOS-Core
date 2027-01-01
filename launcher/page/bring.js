'use strict';
/* A file from the program that a company uses now. What it holds, and what would come of it, is shown before anything is added. */
const LISTS = { orders: 'Orders', products: 'Products and parts', customers: 'Customers', machines: 'Machines', steps: 'Work steps', purchases: 'Purchase orders', suppliers: 'Suppliers', invoices: 'Invoices' };
const SAYS = { invoice: 'Invoice number', billed: 'Invoiced on', paid: 'Paid on', payment: 'Paid or not', amount: 'Amount', tax: 'Tax', order: 'Order number', customer: 'Customer', supplier: 'Supplier', code: 'Part number', product: 'Product', quantity: 'Quantity', due: 'Wanted by', day: 'Ordered on', state: 'Open, shipped or cancelled', left: 'Shipped on', price: 'Price each', cost: 'Cost', stock: 'In stock', reorder: 'Warn at', machine: 'Machine', kind: 'Kind of machine', rate: 'Cost of an hour', place: 'Step number', step: 'Step', setup: 'Time to set up', each: 'Time for one piece', came: 'Arrived on', good: 'How many arrived', bad: 'How many were rejected', batch: 'Batch', contact: 'Person', email: 'Email', phone: 'Phone' };
// What Excel on Windows writes isn't always UTF-8, and letters such as ü have to survive that.
async function sheetOf(f) {
  if (f.size > 2.8e6) throw Error('This file is too large. Take the rows that are still open, or split it.'); const raw = new Uint8Array(await f.arrayBuffer());
  if (/\.xls\w?$/i.test(f.name) || raw[0] === 80 && raw[1] === 75) { let out = ''; for (let i = 0; i < raw.length; i += 32768) out += String.fromCharCode(...raw.subarray(i, i + 32768)); return api('/api/desk/bring', { do: 'open', file: btoa(out) }); }
  for (const code of raw[0] === 255 && raw[1] === 254 ? ['utf-16le'] : ['utf-8', 'windows-1252']) try { const text = new TextDecoder(code, { fatal: true }).decode(raw); return /^\s*(?:ISA|MSH)[^\w\s]|^\s*\{[^]{0,400}\"resourceType\"\s*:/.test(text) ? { ...await api('/api/desk/bring', { do: 'edi', text }), edi: true } : { text }; } catch (e) { if (!(e instanceof TypeError)) throw e; /* Otherwise the next one. */ }
  throw Error('This isn’t a table. Mello reads Excel and CSV files.');
}
// "open_orders_export.csv" is a file, and "Open orders export" is what a person would call the table.
const titleOf = file => { const t = file.replace(/\.\w+$/, '').replace(/[_-]+/g, ' ').trim(); return capital(t) || 'Table'; };
const pickSheet = go => { const pick = h('input', { type: 'file', accept: '.csv,.tsv,.txt,.xlsx,.xlsm,.edi,.x12,.hl7,.json,text/csv', onchange: () => pick.files[0] && go(pick.files[0]) }); pick.click(); };

function bring(w) {
  const at = standing(w, { label: 'The file' }), root = at.root; root.classList.add('intake'); let file = '', text = '', how = {}, said, wish = '', turn = 0;
  const window_ = () => APPS[said.window].name.toLowerCase(), used = () => said.columns.filter(c => c.means).length;
  const take = f => work(async () => { const got = await sheetOf(f); file = got.edi ? `${got.name}.csv` : f.name; text = got.text; how = wish ? { kind: wish } : {}; wish = ''; return got; });
  async function look(what = 'look', more) { return api('/api/desk/bring', { do: what, text, ...how, ...more }); }
  // One thing at a time: a file that is read slowly never overwrites what came after it.
  async function work(first, what, more) {
    const mine = ++turn; at.say('One moment', 'Reading the file…'); at.chapters([]);
    try { const got = await first?.(), next = await look(what, more); if (mine !== turn) return; said = { ...next, sheet: got?.name ?? said?.sheet, others: got?.others ?? said?.others }; if (said.added) await refresh(); } catch (e) { if (mine !== turn) return; said = null; text = ''; toast(e.message, true); }
    paint();
  }
  const again = more => { how = { ...how, ...more }; return work(); };
  const table = () => launch('bases', { file: { text, name: titleOf(file) } }), other = (words = 'Choose a file', kind = 'main') => button(words, () => pickSheet(take), kind);

  function columns() {
    const can = said.can.length ? said.can : Object.keys(SAYS), is = c => h('select', { 'aria-label': `What ${c.name} is`, onchange: e => again({ means: { ...how.means, [c.name]: e.target.value } }) }, h('option', { value: '' }, 'Not used'), can.filter(k => SAYS[k]).map(k => h('option', { value: k, selected: c.means === k }, SAYS[k])));
    return [h('p', { class: 'word' }, said.lacks.length ? `Which column has the ${anyOf(said.lacks[0].split('|').map(k => SAYS[k].toLowerCase()))}?` : 'A column that isn’t used stays in your file. Nothing here is lost by it.'),
      h('label', { class: 'file-kind' }, 'This file holds', h('select', { onchange: e => again({ kind: e.target.value, means: undefined }) }, !said.kind && h('option', { value: '' }, 'Choose'), Object.entries(LISTS).map(([k, name]) => h('option', { value: k, selected: said.kind === k }, name)))),
      grid([['Column', c => c.name, 'main'], ['It says, for example', c => h('span', { class: 'dim' }, c.first.join(', ') || 'Nothing')], ['What it is', is]], said.columns)];
  }
  const left = () => [h('p', { class: 'word' }, 'These rows aren’t added. Put them right in your file and bring it in again: what is here already isn’t added twice.'), h('p', { class: 'acts next' }, button('Save these rows', async () => { try { save(`${file.replace(/\.\w+$/, '')}, to put right.csv`, (await look('faults')).csv); } catch (e) { toast(e.message, true); } }, 'main')),
    grid([['Row', r => r.row, 'id'], ['What is wrong', r => r.why, 'main']], said.wrong), said.out > said.wrong.length && h('p', { class: 'dim' }, `The first ${said.wrong.length} of ${said.out.toLocaleString()}.`)];

  function paint() {
    const show = (word, line, ...acts) => at.say(word, line, ...acts.filter(Boolean));
    if (!said) { show('Hand it over', `${wish ? LISTS[wish] : 'Orders, customers, appointments or any other list'} from the program you use now, as an Excel or CSV file. You see what comes of it before anything is added.`, other()); return at.chapters([]); }
    const open_ = said.columns.find(c => c.open), odd = open_ && dates(open_), rows = many(said.total, 'row'), from = `${rows} from ${file}${said.others?.length ? `, sheet “${said.sheet}”` : ''}.`;
    const came = said.change || /^Added [1-9]/.test(said.done);
    // What another program no longer lists has left or was called off. Rattle OS doesn't guess which.
    const lost = said.missing > 0 && ` ${many(said.missing, 'order')} ${said.missing === 1 ? 'is' : 'are'} open here and not in the file: ${said.gone.slice(0, 3).join(', ')}${said.missing > 3 ? ' and others' : ''}.`;
    if (said.added) { show(came ? 'It’s in' : 'All here', [said.done, said.out ? ` ${many(said.out, 'row')} stayed out.` : '', lost, said.unpriced ? ` ${many(said.unpriced, 'product')} ${said.unpriced === 1 ? 'has' : 'have'} no price yet, so ${said.unpriced === 1 ? 'it counts' : 'they count'} as 0. A list of your products with prices puts that right.` : ''], button(`Open ${window_()}`, () => launch(said.window), 'main'), said.change && button('Take it back', async () => { await takeBack([said.change]); said = null; paint(); }, ''), other('Another file', '')); }
    else if (!said.kind) show('Your list', `${from} Kept as a table, you can search it, ask it questions and build on it.`, button('Keep it as a table', table, 'main'), other('Another file', ''));
    else if (said.lacks.length) show(LISTS[said.kind], `${from} One thing is missing: which column has the ${anyOf(said.lacks[0].split('|').map(k => SAYS[k].toLowerCase()))}?`, button('Choose the column', () => at.open('columns'), 'main'), button('Keep it as a table', table, ''), other('Another file', ''));
    else if (said.trouble) show(LISTS[said.kind], `${from} ${said.trouble}`, button('What each column is', () => at.open('columns'), 'main'), other('Another file', ''));
    else {
      const none = !said.new && !said.changed && !/^Added [1-9]/.test(said.done), does = said.new || said.changed ? [said.new && `This adds ${said.new}.`, said.changed && `${said.new ? 'It changes' : 'This changes'} ${said.changed} that ${said.changed.startsWith('1 ') && !/,| and /.test(said.changed) ? 'is' : 'are'} here.`].filter(Boolean).join(' ') : none ? 'All of it is here already.' : said.done.replace(/^Added/, 'This adds');
      show(LISTS[said.kind], [said.again ? 'The records changed in the meantime, so look once more. ' : '', from, ` ${does}`, lost, odd && ` ${odd[0]}`, said.untold && !none && (said.kind === 'invoices' ? ' No column says which are paid, so all of them count as unpaid.' : ' No column says which orders have left, so all of them count as open.')], !none && button(said.out ? 'Add the others' : 'Add them', () => work(null, 'add', { seen: said.done }), 'main'), odd && button(odd[1], () => again({ dates: open_.open === 'day' ? 'month' : 'day' }), ''), other('Another file', none ? 'main' : ''));
    }
    const skipped = said.columns.length - used();
    at.chapters([['columns', said.kind ? 'What each column is' : 'It holds orders, parts, customers…', said.lacks?.length ? 'Needs you' : !said.kind ? 'Say so, and it goes where they are' : skipped ? `${list3(said.columns.filter(c => !c.means).map(c => c.name))} not used` : 'All are used', said.lacks?.length && 'bad', columns], said.out > 0 && ['out', 'Rows that stay out', `${said.out.toLocaleString()} of ${said.total.toLocaleString()}`, 'bad', left]]);
    if (!said.added && (said.lacks?.length) && at.at !== 'columns') at.open('columns');
  }
  // 3/4 is March 4 to some and 3 April to others. If nothing in the column settles it, a person does.
  function dates(c) { const v = c.first.find(x => /^\d{1,2}\D\d{1,2}\D/.test(x)); if (!v) return null; const [a, b] = v.split(/\D/).map(Number), name = (m, d) => new Date(2027, m - 1, d).toLocaleDateString(undefined, { month: 'long', day: 'numeric' }); return c.open === 'day' ? [`${v} was read as ${name(b, a)}.`, `No, ${name(a, b)}`] : [`${v} was read as ${name(a, b)}.`, `No, ${name(b, a)}`]; }

  root.addEventListener('dragover', e => { if ([...e.dataTransfer.types].includes('Files')) e.preventDefault(); }); root.addEventListener('drop', e => { e.preventDefault(); e.stopPropagation(); if (e.dataTransfer.files[0]) take(e.dataTransfer.files[0]); });
  paint(); return { show: root, update() {}, go: k => { const kind = k.kind || k.find; if (k.file) take(k.file); else if (LISTS[kind]) { wish = kind; said = null; text = ''; paint(); } } };
}
// A file that is dropped anywhere is taken by the window that reads its kind, and never opened in place of Rattle OS.
let dropped = 0; addEventListener('dragover', e => { if ([...e.dataTransfer?.types || []].includes('Files')) { e.preventDefault(); document.body.classList.add('dropping'); clearTimeout(dropped); dropped = setTimeout(() => document.body.classList.remove('dropping'), 200); } });
addEventListener('drop', e => { if (e.defaultPrevented || !e.dataTransfer?.files.length) return; e.preventDefault(); const f = e.dataTransfer.files[0]; if (/\.(csv|tsv|txt|xls\w?)$/i.test(f.name)) handed(f); else if (!S.company) toast('Take an Excel or CSV file first.', true); else if (/\.(edi|x12)$/i.test(f.name)) launch('bring', { file: f }); else launch('documents', { files: [...e.dataTransfer.files] }); });
