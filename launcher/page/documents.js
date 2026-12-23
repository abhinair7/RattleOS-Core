'use strict';
/* The company's private documents */
// An answer with its sources: [12] becomes a button that opens that page with the passage marked.
function sourced(t) {
  const all = t.sources || [], number = id => all.findIndex(s => s.passage === id) + 1, open1 = s => launch('documents', { passage: s.passage });
  const text = all.length ? t.text.split(/(\s*\[\d+\])/).map(p => { const m = /\[(\d+)\]/.exec(p), s = m && all[number(+m[1]) - 1]; return s ? h('button', { class: 'cite', type: 'button', title: `${s.name}, page ${s.page}`, onclick: () => open1(s) }, String(number(s.passage))) : p; }) : [t.text];
  return [...text, all.length > 0 && h('div', { class: 'cites' }, all.map((s, i) => h('button', { type: 'button', onclick: () => open1(s) }, h('b', {}, String(i + 1)), h('span', {}, s.name), h('small', {}, `Page ${s.page}`)))),
    (t.hidden?.stays || t.hidden?.app) && h('p', { class: 'left' }, [t.hidden.stays && `${many(t.hidden.stays, 'document')} ${t.hidden.stays === 1 ? 'was' : 'were'} left out because ${t.hidden.stays === 1 ? 'it stays' : 'they stay'} on this computer.`, t.hidden.app && `${many(t.hidden.app, 'document')} ${t.hidden.app === 1 ? 'was' : 'were'} left out because this app may not read ${t.hidden.app === 1 ? 'it' : 'them'}.`].filter(Boolean).join(' '), ' ', h('button', { class: 'plain', type: 'button', onclick: () => launch('documents') }, 'Open Documents')),
    t.doubts?.length > 0 && h('div', { class: 'doubt', role: 'note' }, h('b', {}, 'Check this against the document'), t.doubts.map(d => h('p', {}, `“${d.text}” `, h('small', {}, d.why)))) ];
}
function documents(w) {
  const pickFile = h('input', { type: 'file', multiple: true, hidden: true, onchange: () => { add([...pickFile.files]); pickFile.value = ''; } }), box = h('input', { type: 'search', placeholder: 'Search every page', 'aria-label': 'Search every page', maxLength: 1000, oninput: () => { clearTimeout(wait); wait = setTimeout(look, 180); } });
  const nav = h('nav', { 'aria-label': 'Documents' }), side = h('div', { class: 'reader' }), root = h('div', { class: 'split pairs' }, nav, side); let all = { rows: [], reading: [], kinds: [] }, at, page, hits, wait, turn = 0, loaded;
  const size = b => b < 1e6 ? `${Math.max(1, Math.round(b / 1000))} KB` : `${(b / 1e6).toFixed(1)} MB`, doc = () => all.rows.find(r => r.id === at);
  async function add(files, replaces) {
    for (const f of files) { all.reading = [...all.reading, f.name]; list();
      try { const r = await fetch('/api/desk/documents', { method: 'POST', headers: { 'X-Token': token, 'X-Name': encodeURIComponent(f.name), ...(replaces ? { 'X-Replaces': String(replaces) } : {}), 'Content-Type': 'application/octet-stream' }, body: f }), d = await r.json(); if (!r.ok) throw Error(d.error); all = d; clearTimeout(wait); hits = null; box.value = ''; await go(d.added, 1); }
      catch (e) { all.reading = all.reading.filter(n => n !== f.name); toast(`${f.name}: ${e.message}`, true); } list(); }
  }
  function replaceVersion(d) {
    const file = h('input', { type: 'file', accept: all.kinds.join(), required: true });
    sheet(w, 'Replace ' + d.name + '?', [], async () => {
      if (!file.files.length) throw Error('Choose a new file.');
      await add([file.files[0]], d.id);
    }, 'Replace', { show: h('div', {}, h('p', {}, 'Search and assistants will use only the new file, under the same rules. The earlier one stays here to look at.'), file) });
  }
  async function quote() {
    const text = box.value.trim();
    if (!text) { box.focus(); return toast('Enter a question or search words first.'); }
    clearTimeout(wait);
    const mine = ++turn;
    try {
      const result = await api('/api/desk/document-answer', { text });
      if (mine !== turn || box.value.trim() !== text) return;
      hits = null; list();
      side.replaceChildren(h('div', { class: 'body' }, h('h2', {}, 'From your documents'),
        result.sources.length !== 1 && h('p', {}, result.text),
        result.sources.map(s => part(s.name, 'Page ' + s.page, h('p', {}, s.quote),
          h('p', { class: 'acts' }, button('Open source', () => show({ passage: s.passage }), result.sources.length === 1 ? 'main' : '')))),
        h('p', { class: 'acts' }, button('See search results', look))));
    } catch (e) { if (mine === turn) toast(e.message, true); }
  }
  async function go(id, number) { return show({ document: id, page: number }); }
  async function show(what) { const mine = ++turn; try { const got = await api('/api/desk/source', what); if (mine !== turn) return; page = got; at = got.document; list(); paint(); } catch (e) { toast(e.message, true); } }
  async function look() { const mine = ++turn, text = box.value.trim(); if (!text) { hits = null; list(); return paint(); } try { const got = await api('/api/desk/find', { text }); if (mine !== turn) return; hits = got; } catch (e) { return toast(e.message, true); } list(); if (hits[0]) show({ passage: hits[0].passage }); else side.replaceChildren(h('p', { class: 'body' }, 'No matching pages. Try fewer words.')); }
  const rule = async change => { const d = doc(); try { all = await api('/api/desk/document', { id: d.id, apps: d.apps, stays: !!d.stays, ...change }); list(); paint(); } catch (e) { toast(e.message, true); paint(); } };
  function list() {
    const y = nav.scrollTop; nav.replaceChildren(...all.reading.map(n => h('div', { class: 'wait' }, h('b', {}, n), mark('warn', 'Reading…', 'pulse'))),
      ...hits ? hits.length ? hits.map(p => h('button', { 'aria-current': page?.document === p.document && page.start === p.start && page.page === p.page ? 'page' : null, onclick: () => show({ passage: p.passage }) }, h('b', {}, p.heading || p.name), h('small', { class: 'two-lines' }, p.text), h('small', {}, `${p.name}, page ${p.page}`))) : [h('p', { class: 'none' }, 'No page has this. Try other words, or a code.')]
        : all.rows.map(d => h('button', { 'aria-current': d.id === at ? 'page' : null, onclick: () => go(d.id, 1) }, h('b', {}, d.name.replace(/\.[a-z]+$/i, '')), h('small', {}, `${many(d.pages, ['.docx', '.txt', '.md', '.csv'].includes(d.kind) ? 'part' : 'page')}, ${size(d.bytes)}${d.replaced ? ', earlier version' : ''}${d.scanned ? ', scanned' : ''}`)))); nav.scrollTop = y;
  }
  const contents = oops(async () => {
    const document = at, toc = await api('/api/desk/section', { document });
    if (at !== document) return;
    const body = h('div', { class: 'body report', 'data-secret': 'yes' });
    const read = oops(async passage => {
      const result = await api('/api/desk/section', { document, passage });
      if (!body.isConnected) return;
      body.replaceChildren(...result.sections.map(s => part(s.path.at(-1), s.path.slice(0, -1).join(', '),
        ...s.parts.map(p => h('div', {}, h('p', { class: 'said' }, p.text.replace(/^#+ .*\n*|^\d+(\.\d+)*[.)]? .*\n+/, '').trim()), h('p', {}, h('button', { class: 'plain', onclick: () => show({ passage: p.passage }) }, 'See page ' + p.page)))))),
        result.unresolved.length ? h('p', { class: 'bad' }, `It also points to ${result.unresolved.map(x => /^\d/.test(x) ? 'section ' + x : x).join(', ')}, which wasn’t found here.`) : '');
      body.scrollTop = 0;
    });
    const list = () => body.replaceChildren(toc.length ? grid([['Section', t => h('button', { class: 'plain', style: `margin-left:${(t.level - 1) * 18}px`, onclick: () => read(t.passage) }, t.path.at(-1)), 'main'], ['Page', t => t.page, 'num']], toc, t => read(t.passage), 'wraps') : h('p', {}, 'This document has no headings.'));
    list();
    side.replaceChildren(heading('Contents', h('button', { class: 'plain', onclick: list }, 'All sections')), body);
  });
  const heading = (title, more) => h('header', {}, h('h1', {}, title), h('span', { class: 'gap' }), more, h('button', { class: 'plain', onclick: () => paint() }, 'Back to the page'));
  const jump = r => r.table === 'products' ? launch('stock', { find: '#' + r.id }) : launch('supply', { material: r.name });
  function values() {
    side.replaceChildren(heading(`On page ${page.page}`), h('div', { class: 'body report', 'data-secret': 'yes' }, h('p', { class: 'dim' }, 'Read by fixed rules, not by a model.'),
      grid([['Value', f => f.raw, 'main'], ['What it is', f => ({ Part: 'Part number', Type: 'Kind of document' }[f.kind] || f.kind)], ['In your records', f => f.record ? h('button', { class: 'plain', onclick: () => jump(f.record) }, f.record.name) : f.kind === 'Part' ? 'Not found' : ''], ['', f => f.check && mark('warn', 'Check it on the page')]], page.fields, null, 'wraps')));
  }
  function paint() {
    const d = doc(); if (!d) return side.replaceChildren(h('div', { class: 'body' }, h('div', { class: 'empty' }, h('h1', {}, 'Ask your own documents'), h('p', { class: 'dim' }, 'Add procedures, manuals, certificates or contracts. They are read and kept on this computer. Scans work too.'), h('p', { class: 'dim' }, 'Drop files here, or choose them. PDF, Word, pictures and text.'), button('Choose files', () => pickFile.click(), 'main'))));
    const parts = page.pages, turnTo = n => go(d.id, n);
    side.replaceChildren(h('header', {}, h('div', {}, h('h1', {}, d.name), h('small', { class: 'dim' }, `Added ${new Date(d.added).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })}`)), h('span', { class: 'gap' }),
      !d.replaced && [h('button', { class: 'plain', onclick: contents }, 'Contents'), page.fields?.length > 0 && h('button', { class: 'plain', onclick: values }, many(page.fields.length, 'value') + ' on this page')], h('button', { class: 'do small', disabled: page.page <= 1, onclick: () => turnTo(page.page - 1) }, 'Back'), h('span', { class: 'dim' }, `${page.page} of ${parts}`), h('button', { class: 'do small', disabled: page.page >= parts, onclick: () => turnTo(page.page + 1) }, 'Next')),
      h('div', { class: 'leaf' }, page.image ? h('img', { src: `data:image/jpeg;base64,${page.image}`, alt: page.text }) : h('div', { class: 'typed' }, page.text.slice(0, page.start), page.end > page.start && h('mark', {}, page.text.slice(page.start, page.end)), page.text.slice(page.end || 0))),
      h('footer', {}, d.replaced ? h('span', { class: 'gap' }, 'An earlier version. No search and no assistant uses it.') : [button('New version', () => replaceVersion(d)), manual ? h('span', { class: 'dim' }, 'No model runs in this version.') : [h('label', { class: 'tick' }, h('input', { type: 'checkbox', class: 'switch', checked: !!d.stays, onchange: e => rule({ stays: e.target.checked }) }), h('span', {}, 'Stays on this computer')), h('span', { class: 'dim gap' }, d.stays ? 'Only a model that runs here can read it.' : 'A Claude model may read it when you agree to send records.'),
        button(d.apps.length ? `Read by ${d.apps.length === 1 ? APPS[d.apps[0]].name : many(d.apps.length, 'app')}` : 'Read by no app', readers, '')]], button('Remove', () => sheet(w, `Remove ${d.name}?`, [], async () => { all = await api('/api/desk/remove-document', { id: d.id }); at = page = null; hits = null; box.value = ''; list(); if (all.rows[0]) go(all.rows[0].id, 1); else paint(); }, 'Remove', { show: h('p', {}, 'The file, its text and the answers that came from it are deleted here. This can’t be undone.') }), '')));
    const leaf = side.querySelector('.leaf'), seen = leaf.querySelector('mark'); if (seen) seen.scrollIntoView({ block: 'center' });
  }
  function readers() { const d = doc(), ticks = TOLD.map(a => h('label', { class: 'tick' }, h('input', { type: 'checkbox', value: a, checked: d.apps.includes(a) }), APPS[a].name)), show1 = h('div', { class: 'ticks' }, ticks); sheet(w, `Which assistants may read ${d.name}?`, [], async () => { all = await api('/api/desk/document', { id: d.id, stays: !!d.stays, apps: [...show1.querySelectorAll('input:checked')].map(i => i.value) }); list(); paint(); }, 'Save', { show: show1 }); }
  root.addEventListener('dragover', e => { if ([...e.dataTransfer.types].includes('Files')) { e.preventDefault(); root.classList.add('drop'); } }); root.addEventListener('dragleave', e => { if (!root.contains(e.relatedTarget)) root.classList.remove('drop'); }); root.addEventListener('drop', e => { e.preventDefault(); root.classList.remove('drop'); add([...e.dataTransfer.files]); });
  async function load(then) { try { all = await api('/api/desk/documents'); pickFile.accept = all.kinds.join(); list(); if (then) await show(then); else if (all.rows[0] && !page) await go(all.rows[0].id, 1); else paint(); } catch (e) { toast(e.message, true); } }
  const first = setTimeout(() => load(), 0); return { show: [h('div', { class: 'tools' }, box, h('span', { class: 'gap' }), button('Quote the answer', quote), !manual && button('Ask the assistant', () => launch('assistant', box.value.trim()), ''), button('Add files', () => pickFile.click(), 'main'), pickFile), root], go: to => { clearTimeout(first); hits = null; box.value = to.find || ''; if (to.find) return load().then(look); load(to.passage ? { passage: to.passage } : to.document ? { document: to.document, page: to.page || 1 } : null); } };
}
