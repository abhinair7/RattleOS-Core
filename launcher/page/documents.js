'use strict';
/* Everything that isn't a record: files, notes, pictures, recordings and videos. The front is a drawer of cards. What is typed lifts the
   cards that match, and a card opens the page, the picture or the second where it stands. No model takes part in a search. */
const SHELVES = [['text', 'Documents', 'document'], ['note', 'Notes', 'note'], ['captions', 'Transcripts', 'transcript'], ['sound', 'Recordings', 'recording'], ['film', 'Videos', 'video'], ['picture', 'Pictures', 'picture']];
// The time in a recording, as a player shows it.
const heardAt = s => { const t = Math.max(0, Math.floor(s)), two = n => String(n).padStart(2, '0'); return t < 3600 ? `${Math.floor(t / 60)}:${two(t % 60)}` : `${Math.floor(t / 3600)}:${two(Math.floor(t / 60) % 60)}:${two(t % 60)}`; };
const whereIn = s => s.at != null ? `${s.shown ? 'Shown at' : 'At'} ${heardAt(s.at)}` : s.what === 'note' ? 'Your note' : s.what === 'picture' ? 'Picture' : `Page ${s.page}`;
// An answer with its sources: [12] becomes a button that opens that page with the passage marked, or plays that second.
function sourced(t) {
  const all = t.sources || [], number = id => all.findIndex(s => s.passage === id) + 1, open1 = s => launch('documents', { passage: s.passage });
  const text = all.length ? t.text.split(/(\s*\[\d+\])/).map(p => { const m = /\[(\d+)\]/.exec(p), s = m && all[number(+m[1]) - 1]; return s ? h('button', { class: 'cite', type: 'button', title: `${s.name}, ${whereIn(s).toLowerCase()}`, onclick: () => open1(s) }, String(number(s.passage))) : p; }) : [t.text];
  return [...text, all.length > 0 && h('div', { class: 'cites' }, all.map((s, i) => h('button', { type: 'button', onclick: () => open1(s) }, h('b', {}, String(i + 1)), h('span', {}, s.name), h('small', {}, whereIn(s))))),
    (t.hidden?.stays || t.hidden?.app) && h('p', { class: 'left' }, [t.hidden.stays && `${many(t.hidden.stays, 'document')} ${t.hidden.stays === 1 ? 'was' : 'were'} left out because ${t.hidden.stays === 1 ? 'it stays' : 'they stay'} on this computer.`, t.hidden.app && `${many(t.hidden.app, 'document')} ${t.hidden.app === 1 ? 'was' : 'were'} left out because this app may not read ${t.hidden.app === 1 ? 'it' : 'them'}.`].filter(Boolean).join(' '), ' ', h('button', { class: 'plain', type: 'button', onclick: () => launch('documents') }, 'Open Documents')),
    t.doubts?.length > 0 && h('div', { class: 'doubt', role: 'note' }, h('b', {}, 'Check this against the document'), t.doubts.map(d => h('p', {}, `“${d.text}” `, h('small', {}, d.why)))) ];
}
// The words that were looked for stand out in what was found. A longer word that begins with one of them counts too.
function stressed(text, words) {
  const plain1 = /^(the|and|for|are|was|were|has|have|had|with|from|that|this|what|when|where|which|who|how|why|does|did|can|our|you|your|its|not|but|all|any)$/, roots = [...new Set((words.toLowerCase().match(/[\p{L}\p{N}][\p{L}\p{N}.\-/]*/gu) || []).filter(x => (x.length > 2 || /\d/.test(x)) && !plain1.test(x)).map(x => /\d/.test(x) ? x : x.length > 5 ? x.slice(0, -2) : x).map(x => x.replace(/[.*+?^${}()|[\]\\/-]/g, '\\$&') + (/\d$/.test(x) ? '(?![\\p{L}\\p{N}])' : '')))]; if (!roots.length) return [text];
  return text.split(new RegExp(`((?<![\\p{L}\\p{N}])(?:${roots.join('|')})[\\p{L}\\p{N}]*)`, 'giu')).map((p, i) => i % 2 ? h('b', {}, p) : p);
}
// What was said, sentence by sentence, each with the second it begins at.
function sentencesOf(parts) {
  const out = []; for (const { text, places } of parts) { let k = 0; for (const m of text.matchAll(/\S[\s\S]*?(?:[.!?…]["”’)]*(?=\s|$)|$)/g)) { while (k < places.length - 1 && places[k][1] <= m.index) k++; const from = places[k]?.[2] ?? 0; let j = k; while (j < places.length - 1 && places[j + 1][0] < m.index + m[0].length) j++; out.push({ text: m[0], from, to: places[j]?.[3] ?? from }); } } return out;
}

function documents(w) {
  const pickFile = h('input', { type: 'file', multiple: true, hidden: true, onchange: () => { add([...pickFile.files]); pickFile.value = ''; } });
  const box = h('input', { type: 'search', placeholder: 'Search everything', 'aria-label': 'Search everything', maxLength: 1000, autocomplete: 'off', spellcheck: false, oninput: () => { clearTimeout(wait); wait = setTimeout(look, 140); }, onkeydown: e => { const first = list.querySelector('.find'); if (e.key === 'Enter' && first) { e.preventDefault(); clearTimeout(wait); look().then(() => list.querySelector('.find')?.click()); } else if (e.key === 'ArrowDown' && first) { e.preventDefault(); first.focus(); } else if (e.key === 'Escape' && listing) { e.stopPropagation(); e.preventDefault(); front(); } } });
  const list = h('div', { class: 'found-list', onkeydown: e => { const step = { ArrowDown: 1, ArrowUp: -1 }[e.key], all = [...list.querySelectorAll('.find')], i = all.indexOf(document.activeElement); if (step && i >= 0) { e.preventDefault(); (all[i + step] || (step < 0 ? box : all[i])).focus(); } } }), folio = h('section', { class: 'folio', hidden: true, 'aria-label': 'Reading', onkeydown: e => { if (e.key === 'Escape' && !e.defaultPrevented) { e.stopPropagation(); shutFolio(); } } });
  let all = { rows: [], reading: [], kinds: [], folders: [] }, ready = false, hits = null, quoted = null, kind = '', listing = false, now = null, wait, turn = 0, poll, bench, held, order = [], leaving; const wide1 = new Set(), sent = new Map(), pictures = new Map();
  const row = id => all.rows.find(r => r.id === id), size = b => b < 1e6 ? `${Math.max(1, Math.round(b / 1000))} KB` : b < 1e9 ? `${(b / 1e6).toFixed(1)} MB` : `${(b / 1e9).toFixed(1)} GB`, short1 = n => n.replace(/\.[a-z0-9]{2,5}$/i, ''), date1 = d => new Date(d.length === 10 ? d + 'T00:00' : d).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
  const at = standing(w, { label: 'A drawer of index cards, one for each document', view: [[0, 4, -2], [-19, 30, 44], { floor: 0, reach: 34, near: 18, far: 110, fov: 26, lamps: [2.3, .5, .6, .55], room: .9 }], aside: [[0, 4, -2], [-19, 30, 44]], span: [-17.5, 16, -12, 12.5], build: async show => {
    const { drawer } = await import('/three/drawer.js'); bench = drawer(show); bench.names(slot => { const [r, more] = under(slot); return r ? short1(r.name) + (more ? ` and ${many(more, 'more', 'more')}` : '') : ''; });
    show.onpick = ({ id }) => { if (id === 'cards' || id === 'hit') { const [r] = under(bench.under); if (r) { const hit = hits?.find(p => p.document === r.id); if (!listing) browse(''); hit ? show1({ passage: hit.passage }, hit.at) : go(r.id); } } else if (id.startsWith('kind ')) browse(id.slice(5)); }; stack(); return bench; } });
  at.root.classList.add('filed'); const field = h('label', { class: 'seek' }, box); at.root.prepend(field); at.root.append(list, folio, pickFile);
  // Which document stands behind a card. With more documents than cards, a card stands for a few of them.
  const under = slot => { if (slot == null || slot < 0 || !order.length) return [null, 0]; const from = Math.ceil(slot / bench.slots * order.length), to = Math.max(from + 1, Math.ceil((slot + 1) / bench.slots * order.length)), known = order.slice(from, to), hit = hits && known.find(r => hits.some(p => p.document === r.id)); return [hit || known[0], known.length - 1]; };
  const current = () => all.rows.filter(r => !r.replaced);
  function stack() {
    if (!bench || !ready) return; const now1 = current(); order = SHELVES.flatMap(([id]) => now1.filter(r => r.what === id)); bench.fill(SHELVES.map(([id, name, one]) => ({ id, name, one, count: now1.filter(r => r.what === id).length }))); bench.print(S.company?.name || 'Documents', now1.length ? many(now1.length, 'card') : 'Empty'); lift();
  }
  async function lift() {
    if (!bench) return; const best = []; for (const p of hits || []) if (!best.some(b => b.document === p.document) && best.length < 5) best.push(p);
    const lacking = best.filter(p => row(p.document)?.small && !pictures.has(p.document)).map(p => p.document); if (lacking.length) { for (const id of lacking) pictures.set(id, null); try { const got = await api('/api/desk/smalls', { ids: lacking }); await Promise.all(Object.entries(got).map(async ([id, data]) => { const i = new Image(); i.src = `data:image/jpeg;base64,${data}`; await i.decode().catch(() => {}); pictures.set(+id, i); })); } catch { /* The card then has no picture. */ } }
    bench.raise(best.map(p => ({ at: order.findIndex(r => r.id === p.document), title: short1(p.name), note: p.heading && p.what === 'text' ? `${whereIn(p)}, ${p.heading.replace(/^#+\s*/, '')}` : whereIn(p), picture: pictures.get(p.document) })).filter(p => p.at >= 0));
  }

  // The front
  function front() { listing = false; hits = quoted = null; kind = ''; box.value = ''; shutFolio(true); at.root.classList.remove('listing'); draw(); stack(); box.focus(); }
  function draw() {
    const docs = current(), of = k => docs.filter(r => r.what === k), pages = of('text').reduce((n, r) => n + r.pages, 0), talk = docs.reduce((n, r) => n + (r.seconds || 0), 0), seen = docs.filter(r => r.what === 'picture').length;
    const told1 = [pages && many(pages, 'page'), of('note').length && many(of('note').length, 'note'), seen && many(seen, 'picture'), talk && `${talk < 5400 ? many(Math.max(1, Math.round(talk / 60)), 'minute') : `${(talk / 3600).toFixed(1)} hours`} of recordings`].filter(Boolean);
    const acts = [button('Add files', () => pickFile.click(), 'main'), all.kinds.includes('.png') && button('Read a folder', choose, ''), button('Write a note', () => write(), '')].filter(Boolean);
    if (!ready) return; field.hidden = !docs.length;
    if (!docs.length) at.say('Nothing is filed yet.', 'Drop in manuals, contracts, photos, recordings or videos. They are read on this computer and stay here.', ...acts);
    else at.say(list3(told1, told1.length) + '.', 'All of it was read on this computer. A search looks through every page, every picture and every word that was said.', ...acts);
    const readers = docs.filter(r => r.apps.length).length; at.root.querySelector('header .arrivals')?.remove(); const news = arrivals(); if (news) at.root.querySelector('header').append(news);
    at.choices(docs.length ? [['', 'Everything', docs.length.toLocaleString()], ...SHELVES.filter(([k]) => of(k).length).map(([k, name]) => [k, name, of(k).length.toLocaleString()]), all.folders.length > 0 && ['folders', 'Folders', all.folders.length.toLocaleString()], ['may', 'What assistants may read', `${readers} of ${docs.length}`]].filter(Boolean) : [], null, id => id === 'may' ? may() : id === 'folders' ? along() : browse(id));
  }
  // Files that are being read, with how far each one is.
  function arrivals() { const files = [...sent.values(), ...all.reading.filter(r => ![...sent.values()].some(s => s.name === r.name && s.share < 1))].filter(r => !(r.share >= 1 && all.reading.some(x => x.name === r.name) && sent.size && [...sent.values()].includes(r))); return files.length > 0 && h('div', { class: 'arrivals', role: 'status' }, files.map(f => h('div', {}, h('b', {}, f.name), h('span', {}, f.what), h('i', { style: `width:${Math.round(100 * (f.share || 0))}%` })))); }
  const news = () => { if (listing) drawList(); else draw(); };
  async function pulse() { clearTimeout(poll); if (open.get('documents') !== w || !sent.size && !all.reading.length) return; try { const got = await api('/api/desk/documents'); const done = got.rows.length !== all.rows.length; all = got; news(); if (done) stack(); } catch { /* The next look tells. */ } poll = setTimeout(pulse, 700); }

  // Adding. The file goes to this computer's own store, and how far it is can be seen at once.
  function send(f, replaces) {
    return new Promise((done, fail) => {
      const r = new XMLHttpRequest(), mine = { name: f.name, what: 'Copying', share: 0 }; sent.set(r, mine); r.open('POST', '/api/desk/documents');
      for (const [k, v] of Object.entries({ 'X-Token': token, 'X-Name': encodeURIComponent(f.name), 'X-Language': navigator.language || '', 'X-Made': String(f.lastModified || ''), 'Content-Type': 'application/octet-stream', ...(replaces ? { 'X-Replaces': String(replaces) } : {}) })) if (v) r.setRequestHeader(k, v);
      r.upload.onprogress = e => { mine.share = e.total ? e.loaded / e.total : 0; if (mine.share >= 1) sent.delete(r); news(); }; r.onloadend = () => { sent.delete(r); let d; try { d = JSON.parse(r.responseText); } catch { d = null; } r.status === 200 && d ? done(d) : fail(Error(d?.error || 'Mellobell doesn’t answer. Start it again.')); }; r.send(f); setTimeout(pulse, 300);
    });
  }
  async function add(files, replaces) {
    let last1; for (const f of files) { try { const d = await send(f, replaces); all = d; last1 = d.added; stack(); } catch (e) { toast(`${f.name}: ${e.message}`, true); } news(); }
    if (last1 && files.length === 1) { if (!listing) browse(''); go(last1); } else if (last1) toast(`${many(files.length, 'file')} can be searched now.`);
  }
  function replaceVersion(d) {
    const file = h('input', { type: 'file', accept: all.kinds.join(), required: true });
    sheet(w, 'Replace ' + d.name + '?', [], async () => { if (!file.files.length) throw Error('Choose a new file.'); await add([file.files[0]], d.id); }, 'Replace', { show: h('div', {}, h('p', {}, 'Search and assistants will use only the new file, under the same rules. The earlier one stays here to look at.'), file) });
  }

  // The list beside what is being read: what was found, or everything by name
  function browse(k) { kind = k; if (!listing) { listing = true; at.root.classList.add('listing'); } drawList(); }
  async function look() {
    const mine = ++turn, text = box.value.trim(); wide1.clear(); if (!text) { hits = quoted = null; if (listing && !now) return front(); drawList(); lift(); return; }
    try { const asks = text.split(/\s+/).length > 2, [found, said] = await Promise.all([api('/api/desk/find', { text, many: 40 }), asks ? api('/api/desk/document-answer', { text }).catch(() => null) : null]); if (mine !== turn) return; hits = found; quoted = said?.sources.length === 1 ? said.sources[0] : null; } catch (e) { if (mine === turn) toast(e.message, true); return; }
    browse(kind); lift();
  }
  const inFolder = r => r.folder && all.folders.find(f => f.id === r.folder), facts1 = r => [inFolder(r)?.name, r.seconds != null ? heardAt(r.seconds) : r.what === 'text' ? many(r.pages, ['.docx', '.txt', '.md', '.csv'].includes(r.kind) ? 'part' : 'page') : '', r.made ? date1(r.made) : '', r.replaced ? 'earlier version' : '', r.what === 'picture' ? r.caption || r.looks.slice(0, 3).join(', ') : ''].filter(Boolean).join(', ');
  function drawList() {
    if (!listing) return; const y = list.scrollTop, had = document.activeElement?.closest?.('.found-list') === list && document.activeElement.dataset.key, rows = hits ? hits.filter(p => !kind || p.what === kind) : all.rows.filter(r => !kind || r.what === kind), kinds = SHELVES.filter(([k]) => (hits ? hits : all.rows).some(r => r.what === k));
    const pick = (k, name) => h('button', { type: 'button', class: 'do', 'aria-pressed': String(kind === k), onclick: () => { kind = k; drawList(); } }, name), quote = quoted && (!kind || quoted.what === kind) && quoted;
    const swaps = hits?.[0]?.instead;
    list.replaceChildren(...[arrivals(), swaps && h('p', { class: 'none' }, `Nobody wrote ${anyOf(swaps.map(([typed]) => `“${typed}”`))} here. This is for ${list3(swaps.map(([, found]) => `“${found}”`))}.`), kinds.length > 1 && h('p', { class: 'acts' }, pick('', 'All'), kinds.map(([k, name]) => pick(k, name))), quote && h('button', { type: 'button', class: 'find quote', 'data-key': 'quote', onclick: () => show1({ passage: quote.passage }) }, h('q', {}, quote.quote), h('small', {}, `${short1(quote.name)}, ${whereIn(quote).toLowerCase()}`)),
      ...hits ? [...Map.groupBy(rows, p => p.document).values()].map(of => { const few = of.length > 4 && !wide1.has(of[0].document); return h('section', { class: 'hits' }, h('h3', {}, short1(of[0].name)), (few ? of.slice(0, 3) : of).map(p => h('button', { type: 'button', class: 'find', 'data-key': `p${p.passage}`, 'aria-current': now?.passage === p.passage ? 'true' : null, onclick: () => show1({ passage: p.passage }, p.at) }, h('small', {}, p.heading && p.what === 'text' ? `${whereIn(p)}, ${p.heading.replace(/^#+\s*/, '')}` : whereIn(p)), h('span', { class: 'two-lines' }, stressed(p.lead, [box.value, ...(swaps || []).map(([, found]) => found)].join(' '))))), few && h('button', { type: 'button', class: 'plain', onclick: () => { wide1.add(of[0].document); drawList(); } }, `${of.length - 3} more places in it`)); })
        : rows.map(r => h('button', { type: 'button', class: 'find', 'data-key': `d${r.id}`, 'aria-current': now?.id === r.id ? 'true' : null, onclick: () => go(r.id) }, h('strong', {}, short1(r.name)), h('small', {}, facts1(r) || size(r.bytes)))),
      hits && !rows.length && h('p', { class: 'none' }, hits.length ? 'Nothing of this kind has these words.' : 'Nothing here has these words. Try others, or a part number.'), hits && h('p', { class: 'acts last' }, button('Ask the assistant', () => launch('assistant', box.value.trim()), ''))].flat().filter(Boolean));
    list.scrollTop = y; if (had) list.querySelector(`[data-key="${had}"]`)?.focus({ preventScroll: true });
  }

  // What is being read
  function shutFolio(quiet1) { stopPlaying(); if (leaving) leaving(); now = null; folio.hidden = true; at.root.classList.remove('reading'); if (quiet1 !== true) { drawList(); if (!hits && !box.value) front(); else box.focus(); } }
  const stopPlaying = () => { held?.pause(); held = null; };
  function put(title, note, body, foot, ...tools) { folio.replaceChildren(h('header', {}, h('div', {}, h('h2', {}, title), note && h('small', {}, note)), h('span', { class: 'gap' }), tools, h('button', { class: 'plain', type: 'button', onclick: () => shutFolio() }, 'Close')), body, foot ? h('footer', {}, foot) : ''); if (folio.hidden) { folio.hidden = false; } at.root.classList.add('reading'); }
  const go = (id, number) => show1({ document: id, page: number || 1 });
  // Opens a passage, a page or a whole recording. What was asked for last wins.
  async function show1(what, second) {
    const mine = ++turn; try {
      const got = await api('/api/desk/source', what); if (mine !== turn) return; if (leaving) leaving(); const r = row(got.document); if (!r) return; if (second != null) got.at = second; if (kind && r.what !== kind) kind = ''; const same = now?.id === r.id && held; now = { ...got, id: r.id, passage: what.passage }; if (!listing) browse(''); else drawList();
      if (r.seconds != null) { if (same) return folio.seek?.(got.at || 0, true); return await listen(r, got, mine); }
      stopPlaying(); if (r.what === 'note') return write(r, got); if (r.what === 'picture') return picture(r, got); page(r, got);
    } catch (e) { if (mine === turn) toast(e.message, true); }
  }
  const rule = async (r, change, then) => { try { all = await api(r.files == null ? '/api/desk/document' : '/api/desk/folder', { do: 'rule', id: r.id, apps: r.apps, stays: !!r.stays, ...change }); drawList(); then(r.files == null ? row(r.id) : all.folders.find(f => f.id === r.id)); } catch (e) { toast(e.message, true); then(r); } };
  // Who may read it, a newer file in its place, and the way out
  function rules(r, again) {
    if (r.replaced) return ['An earlier version. No search and no assistant uses it.', h('span', { class: 'gap' }), away(r)];
    if (inFolder(r)) return [h('span', {}, 'In the folder ', h('button', { class: 'plain', type: 'button', onclick: along }, inFolder(r).name), ', whose rules hold for everything in it.')];
    return [h('label', { class: 'tick', title: r.stays ? 'Only a model that runs here can read it.' : 'A Claude model may read it when you agree to send records.' }, h('input', { type: 'checkbox', class: 'switch', checked: !!r.stays, onchange: e => rule(r, { stays: e.target.checked }, again) }), h('span', {}, 'Stays on this computer')), h('button', { class: 'plain', type: 'button', onclick: () => readers(r, again) }, r.apps.length ? `Read by ${r.apps.length === 1 ? APPS[r.apps[0]].name : many(r.apps.length, 'app')}` : 'Read by no app'), h('span', { class: 'gap' }),
      r.what !== 'note' && h('button', { class: 'plain', type: 'button', onclick: () => replaceVersion(r) }, 'New version'), away(r)];
  }
  const away = r => h('button', { class: 'plain', type: 'button', onclick: () => sheet(w, `Remove ${r.name}?`, [], async () => { leaving = null; all = await api('/api/desk/remove-document', { id: r.id }); hits = hits?.filter(p => p.document !== r.id) || null; shutFolio(true); drawList(); draw(); stack(); }, 'Remove', { show: h('p', {}, 'What you added, its text and the answers that came from it are deleted here. This can’t be undone.') }) }, 'Remove');
  function readers(r, again) { const ticks = TOLD.map(a => h('label', { class: 'tick' }, h('input', { type: 'checkbox', value: a, checked: r.apps.includes(a) }), APPS[a].name)), show2 = h('div', { class: 'ticks' }, ticks); sheet(w, `Which assistants may read ${r.name}?`, [], () => rule(r, { apps: [...show2.querySelectorAll('input:checked')].map(i => i.value) }, again || (() => {})), 'Save', { show: show2 }); }
  function may() {
    if (!listing) browse(''); now = null; stopPlaying(); const paint = () => put('What assistants may read', 'A search of your own always looks everywhere', h('div', { class: 'body report' }, grid([['Name', r => r.files == null ? short1(r.name) : `The folder ${r.name}, ${many(r.files, 'file')}`, 'main'], ['Read by', r => h('button', { class: 'plain', type: 'button', onclick: () => readers(r, paint) }, r.apps.length ? list3(r.apps.map(a => APPS[a].name), 2) : 'No app')], ['Stays on this computer', r => h('input', { type: 'checkbox', class: 'switch', 'aria-label': `${r.name} stays on this computer`, checked: !!r.stays, onchange: e => rule(r, { stays: e.target.checked }, paint) })]], [...all.folders, ...current().filter(r => !inFolder(r))], null, 'wraps'))); paint();
  }

  // Folders that are read along. A person picks one in the computer's own dialog, and nothing in it is copied or changed.
  const choose = oops(async () => { toast('Pick the folder in the window that opens.'); const had = all.folders.length; all = await api('/api/desk/folder', { do: 'choose' }); stack(); if (all.folders.length > had) along(); else if (!listing) draw(); pulse(); });
  function along() {
    if (!listing) browse(''); now = null; stopPlaying(); const read1 = f => f.passed.length ? `${f.files.toLocaleString()} of ${many(f.files + f.passed.length, 'file')} read` : `${many(f.files, 'file')} read`;
    put('Folders', 'Read where they are, and looked through again before every search', h('div', { class: 'body report along' }, all.folders.map(f => part(f.name, f.path, f.trouble && h('p', { class: 'bad' }, f.trouble), h('p', {}, `${read1(f)}. ${f.stays ? 'They stay on this computer.' : 'A model outside may read them when you agree.'}`),
      f.passed.length > 0 && h('details', {}, h('summary', {}, `${many(f.passed.length, 'file')} can’t be read`), grid([['File', p => p.name, 'main'], ['Why', p => p.why]], f.passed, null, 'wraps')),
      h('p', { class: 'acts' }, h('label', { class: 'tick' }, h('input', { type: 'checkbox', class: 'switch', checked: f.stays, onchange: e => rule(f, { stays: e.target.checked }, along) }), h('span', {}, 'Stays on this computer')), button(f.apps.length ? `Read by ${f.apps.length === 1 ? APPS[f.apps[0]].name : many(f.apps.length, 'app')}` : 'Read by no app', () => readers(f, along), ''),
        button('Stop reading it', () => sheet(w, `Stop reading ${f.name}?`, [], async () => { all = await api('/api/desk/folder', { do: 'leave', id: f.id }); hits = hits?.filter(p => row(p.document)) || null; stack(); all.folders.length ? along() : shutFolio(); drawList(); }, 'Stop reading it', { show: h('p', {}, 'Its files stay as they are. Searches and assistants won’t find them any more.') }), ''))))), [button('Read another folder', choose, '')]);
  }

  // A page as it looks in the document, with the passage marked
  function page(r, got) {
    const turnTo = n => go(r.id, n), paged = got.pages > 1 && [h('button', { class: 'do small', type: 'button', disabled: got.page <= 1, onclick: () => turnTo(got.page - 1) }, 'Back'), h('span', { class: 'dim' }, `${got.page} of ${got.pages}`), h('button', { class: 'do small', type: 'button', disabled: got.page >= got.pages, onclick: () => turnTo(got.page + 1) }, 'Next')];
    const leaf = h('div', { class: 'leaf', 'data-secret': 'yes' }, got.image ? h('img', { src: `data:image/jpeg;base64,${got.image}`, alt: got.text }) : h('div', { class: 'typed' }, got.text.slice(0, got.start), got.end > got.start && h('mark', {}, got.text.slice(got.start, got.end)), got.text.slice(got.end || 0)));
    put(short1(r.name), `Added ${date1(r.added)}, ${size(r.bytes)}${r.scanned ? ', scanned' : ''}`, leaf, rules(r, x => page(x, got)), !r.replaced && [h('button', { class: 'plain', type: 'button', onclick: () => contents(r, got) }, 'Contents'), h('button', { class: 'plain', type: 'button', onclick: () => summary(r, got) }, 'Summary'), got.fields?.length > 0 && h('button', { class: 'plain', type: 'button', onclick: () => values(r, got) }, many(got.fields.length, 'value'))], paged); leaf.querySelector('mark')?.scrollIntoView({ block: 'center' });
  }
  const back = (r, got) => h('button', { class: 'plain', type: 'button', onclick: () => page(r, got) }, 'Back to the page');
  const contents = oops(async (r, got) => {
    const toc = await api('/api/desk/section', { document: r.id }), body = h('div', { class: 'body report', 'data-secret': 'yes' });
    const read = oops(async passage => {
      const found = await api('/api/desk/section', { document: r.id, passage }); if (!body.isConnected) return;
      body.replaceChildren(...found.sections.map(s => part(s.path.at(-1), s.path.slice(0, -1).join(', '), ...s.parts.map(p => h('div', {}, h('p', { class: 'told' }, p.text.replace(/^#+ .*\n*|^\d+(\.\d+)*[.)]? .*\n+/, '').trim()), h('p', {}, h('button', { class: 'plain', onclick: () => show1({ passage: p.passage }) }, 'See page ' + p.page)))))), found.unresolved.length ? h('p', { class: 'bad' }, `It also points to ${found.unresolved.map(x => /^\d/.test(x) ? 'section ' + x : x).join(', ')}, which wasn’t found here.`) : ''); body.scrollTop = 0;
    });
    const all1 = () => body.replaceChildren(toc.length ? grid([['Section', t => h('button', { class: 'plain', style: `margin-left:${(t.level - 1) * 18}px`, onclick: () => read(t.passage) }, t.path.at(-1)), 'main'], ['Page', t => t.page, 'num']], toc, t => read(t.passage), 'wraps') : h('p', {}, 'This document has no headings.')); all1();
    put(short1(r.name), 'Contents', body, null, h('button', { class: 'plain', type: 'button', onclick: all1 }, 'All sections'), back(r, got));
  });
  const jump = r => r.table === 'products' ? launch('stock', { find: '#' + r.id }) : launch('supply', { material: r.name });
  function values(r, got) {
    put(short1(r.name), `Values on page ${got.page}, read by fixed rules and not by a model`, h('div', { class: 'body report', 'data-secret': 'yes' }, grid([['Value', f => f.raw, 'main'], ['What it is', f => ({ Part: 'Part number', Type: 'Kind of document' }[f.kind] || f.kind)], ['In your records', f => f.record ? h('button', { class: 'plain', onclick: () => jump(f.record) }, f.record.name) : f.kind === 'Part' ? 'Not found' : ''], ['', f => f.check && mark('warn', 'Check it on the page')]], got.fields, null, 'wraps')), null, back(r, got));
  }

  /* A summary. A model on this computer writes it, and RattleOS holds each point against the text: what isn't said there gives way to the
     text's own words. So each point leads to its place. `jump1` goes there. */
  function points(r, jump1, changed) {
    const place = h('div', { class: 'gist' }); let timer, state, gone = false;
    const load = async () => { clearTimeout(timer); if (gone || !folio.contains(place) && state) return; try { state = await api('/api/desk/summary', { id: r.id }); } catch (e) { place.replaceChildren(h('p', { class: 'dim' }, e.message)); return; } paint(); if (state.running && !state.running.error) timer = setTimeout(load, 900); };
    const start = model => async () => { try { await api('/api/desk/sum-up', { id: r.id, model }); load(); } catch (e) { toast(e.message, true); } };
    const which = h('select', { 'aria-label': 'Which model', onchange: () => { mine1 = which.value; } }); let mine1;
    function paint() {
      if (document.activeElement === which) return; which.replaceChildren(...state.models.map(m => h('option', { value: m.id, selected: m.id === (mine1 || state.models[0].id) }, m.label)));
      const { points: said, running, models, stopped } = state, busy = running && !running.error; changed?.(said);
      place.replaceChildren(...[said.length > 0 && h('ul', {}, said.map(p => h('li', {}, h('button', { type: 'button', onclick: () => p.places[0] && jump1(p.places[0]) }, p.own ? h('q', {}, p.text) : p.text, ' ', h('small', {}, p.places[0]?.at != null ? heardAt(p.places[0].at) : p.places[0] ? `Page ${p.places[0].part + 1}` : ''))))),
        said.length > 0 && h('p', { class: 'dim' }, `Written by ${state.model} on this computer. ${stopped ? `${many(stopped, 'point')} didn’t hold against what was said, so the words themselves stand there instead.` : 'Every point was held against the words themselves.'}`),
        running?.error && h('p', { class: 'bad' }, running.error), busy ? h('div', { class: 'arrivals' }, h('div', {}, h('b', {}, running.model), h('span', {}, heardAt(Date.now() / 1000 - running.began)), h('i', { style: `width:${Math.round(100 * (running.share || 0))}%` })), h('p', { class: 'acts' }, button('Stop', async () => { await api('/api/desk/sum-stop', { id: r.id }); load(); }, '')))
          : models.length ? h('p', { class: 'acts' }, button(said.length ? 'Write it anew' : 'Sum it up', () => start(which.value || models[0].id)(), said.length ? '' : 'main'), models.length > 1 && which) : !said.length && h('p', { class: 'dim' }, 'A summary needs a model on this computer. ', h('button', { class: 'plain', type: 'button', onclick: () => launch('compute') }, 'Get one'))].filter(Boolean));
    }
    load(); place.shut = () => { gone = true; clearTimeout(timer); }; return place;
  }
  function summary(r, got) { put(short1(r.name), 'Summary', h('div', { class: 'body report', 'data-secret': 'yes' }, points(r, p => go(r.id, p.part + 1))), null, back(r, got)); }

  // A picture, with what it shows
  function picture(r, got) {
    const words = got.text.split('\n\n')[0], shown = r.looks.join(', '), text = h('textarea', { rows: 2, maxLength: 2000, value: r.caption || '', placeholder: 'What does it show?', 'aria-label': 'Description' });
    const state = h('span', { class: 'dim', role: 'status' }), save1 = async () => { if (text.value.trim() === (row(r.id)?.caption || '')) return; try { all = await api('/api/desk/caption', { id: r.id, text: text.value }); state.textContent = 'Saved. It is found by these words now.'; drawList(); } catch (e) { toast(e.message, true); } }; text.addEventListener('change', save1);
    const see = oops(async () => { await api('/api/desk/sum-up', { id: r.id }); const wait1 = async () => { if (now?.id !== r.id) return; const s = await api('/api/desk/summary', { id: r.id }); if (s.running?.error) { state.textContent = s.running.error; return; } if (s.running) { state.textContent = `${s.running.what || 'Looking at it'}…`; return setTimeout(wait1, 1200); } all = await api('/api/desk/documents'); text.value = row(r.id).caption || ''; state.textContent = 'Written by a model on this computer. Change what isn’t right.'; drawList(); }; wait1(); });
    put(short1(r.name), [r.made ? `Taken ${date1(r.made)}` : `Added ${date1(r.added)}`, size(r.bytes)].join(', '), h('div', { class: 'leaf photo-leaf', 'data-secret': 'yes' }, got.image ? h('img', { src: `data:image/jpeg;base64,${got.image}`, alt: r.caption || shown }) : ''), rules(r, x => picture(x, got)));
    folio.querySelector('.leaf').after(h('div', { class: 'body about', 'data-secret': 'yes' }, text, h('p', { class: 'acts' }, button('Describe it for me', see, ''), state), shown && h('p', { class: 'dim' }, `Recognised without a model: ${shown}.`), words && r.words > 0 && h('p', { class: 'told' }, words)));
  }

  // A note, written or pasted. It is kept as it is typed.
  function write(r, got) {
    if (!got) { stopPlaying(); if (leaving) leaving(); turn++; now = r ? now : null; if (!listing) browse(''); }
    let id = r?.id, timer, busy; const name = h('input', { value: r?.name || '', placeholder: 'Title', 'aria-label': 'Title', maxLength: 200 }), text = h('textarea', { value: '', placeholder: 'Write something down, or paste what was said in a video. A transcript with its times keeps them.', 'aria-label': 'Note' }), link = h('input', { type: 'url', value: '', placeholder: 'Where it is from, if it has an address', 'aria-label': 'Address' }), state = h('small', { role: 'status' }, r ? `Added ${date1(r.added)}` : 'Kept on this computer as you type');
    const keep = async () => {
      clearTimeout(timer); if (busy || !text.value.trim()) return; busy = true; const was = [name.value, text.value, link.value].join('\0');
      try { all = await api('/api/desk/note', { id, name: name.value, text: text.value, link: link.value.trim() }); const fresh = id == null; id = all.added; if (folio.contains(text)) { now = { ...now, id }; state.textContent = 'Saved'; if (fresh) folio.append(h('footer', {}, rules(row(id), x => { r = x; }))); } drawList(); if (fresh) stack(); } catch (e) { if (folio.contains(text)) state.textContent = e.message; else toast(e.message, true); }
      busy = false; if ([name.value, text.value, link.value].join('\0') !== was) timer = setTimeout(keep, 700);
    };
    for (const e of [name, text, link]) e.addEventListener('input', () => { state.textContent = 'Writing'; clearTimeout(timer); timer = setTimeout(keep, 900); });
    leaving = () => { leaving = null; if (timer) keep(); clearTimeout(timer); };
    put(name, state, h('div', { class: 'jotted', 'data-secret': 'yes' }, text, link), r && rules(r, x => { r = x; folio.querySelector('footer').replaceChildren(...rules(x, y => write(y, got)).flat().filter(Boolean)); }));
    if (r) api('/api/desk/note-text', { id: r.id }).then(n => { text.value = n.text; link.value = n.link; if (got?.end > got.start) { const spot = n.text.indexOf(got.text.slice(got.start, got.end).slice(0, 60)); if (spot >= 0) { text.focus(); text.setSelectionRange(spot, spot); } } }).catch(e => toast(e.message, true)); else name.focus();
  }

  /* A recording or a video. Its curve is how loud it was, the words light up as they are said, and a click on either goes there. */
  async function listen(r, got, mine) {
    const d = await api('/api/desk/recording', { id: r.id }); if (mine !== turn) return; stopPlaying();
    const said = sentencesOf(d.spoken), media = d.play ? h(d.film ? 'video' : 'audio', { src: d.play, preload: 'metadata', playsInline: true }) : null; held = media; let free = 0, lit = -1;
    // One paragraph for about a minute, or up to a longer pause.
    const paragraphs = []; for (const [i, s] of said.entries()) { const p = paragraphs.at(-1), before = said[i - 1]; if (!p || s.from - before.to > 1.6 && p.words > 25 || p.words > 90) paragraphs.push({ from: s.from, words: 0, all: [] }); const q = paragraphs.at(-1); q.words += s.text.split(' ').length; q.all.push(i); }
    const spans = said.map(s => h('span', { onclick: () => { if (!getSelection().toString()) seek(s.from, true); } }, s.text + ' ')), script = h('div', { class: 'script', 'data-secret': 'yes', onwheel: () => { free = Date.now(); } }, paragraphs.map(p => h('p', {}, h('button', { type: 'button', class: 'plain', onclick: () => seek(p.from, true) }, heardAt(p.from)), h('span', {}, p.all.map(i => spans[i])))), !said.length && h('p', { class: 'dim' }, d.missing || 'Nothing is said in it.'));
    const long = Math.max(1, d.seconds), loud = d.loud.length ? d.loud : [], most = Math.max(.02, ...loud), shape = () => drawn('path', { d: loud.map((v, i) => { const y = Math.max(.6, 46 * v / most / 2); return `M${i + .5} ${24 - y}V${24 + y}`; }).join('') }), wave = more => { const s = drawn('svg', { viewBox: `0 0 ${Math.max(1, loud.length)} 48`, preserveAspectRatio: 'none', 'aria-hidden': 'true', ...more }); s.append(shape()); return s; };
    const flags = h('div', { class: 'flags' }), hand = h('i', {}), played = wave({ class: 'played' }), strip = h('div', { class: 'wave', role: 'slider', tabIndex: 0, 'aria-label': 'Place in the recording', 'aria-valuemin': 0, 'aria-valuemax': Math.round(long), 'aria-valuenow': 0, onpointerdown: e => { strip.setPointerCapture(e.pointerId); seek(spot(e)); }, onpointermove: e => { if (e.buttons) seek(spot(e)); }, onkeydown: e => { const step = { ArrowRight: 5, ArrowLeft: -5, PageUp: 30, PageDown: -30 }[e.key]; if (step) { e.preventDefault(); seek(time() + step); } else if (e.key === ' ') { e.preventDefault(); play(); } } }, loud.length ? [wave(), played] : '', hand), spot = e => { const b = strip.getBoundingClientRect(); return Math.max(0, Math.min(1, (e.clientX - b.left) / b.width)) * long; };
    const key = h('button', { type: 'button', class: 'key-play', 'aria-label': 'Play', onclick: () => play() }), clock1 = h('span', { class: 'at' }), pace = h('button', { class: 'plain', type: 'button', title: 'How fast it plays', onclick: () => { const all1 = [1, 1.25, 1.5, 2], n = all1[(all1.indexOf(media.playbackRate) + 1) % 4]; media.playbackRate = n; pace.textContent = `${n}×`; } }, '1×'), time = () => media ? media.currentTime : lit >= 0 ? said[lit].from : 0;
    const play = () => { if (media) media.paused ? media.play().catch(e => { if (e.name === 'NotSupportedError') toast('This file can’t be played here. Its words are still searchable.', true); }) : media.pause(); };
    function seek(t, start) { free = 0; if (media) { media.currentTime = Math.max(0, Math.min(long, t)); if (start && media.paused && start !== 'still') play(); } follow(t); }
    function follow(t = time()) {
      const share1 = Math.min(1, t / long); hand.style.left = `${share1 * 100}%`; played.style.clipPath = `inset(0 ${(1 - share1) * 100}% 0 0)`; clock1.textContent = `${heardAt(t)} of ${heardAt(long)}`; strip.setAttribute('aria-valuenow', Math.round(t)); strip.setAttribute('aria-valuetext', heardAt(t));
      let i = said.findLastIndex(s => s.from <= t + .05); if (i === lit) return; spans[lit]?.classList.remove('now'); lit = i; const e = spans[i]; if (!e) return; e.classList.add('now'); if (Date.now() - free > 5000) { const a = e.getBoundingClientRect(), b = script.getBoundingClientRect(); if (a.top < b.top + 30 || a.bottom > b.bottom - 60) script.scrollBy({ top: a.top - b.top - b.height * .3, behavior: calm ? 'auto' : 'smooth' }); }
    }
    if (media) { media.addEventListener('play', () => { key.classList.add('on'); key.setAttribute('aria-label', 'Pause'); step1(); }); media.addEventListener('pause', () => { key.classList.remove('on'); key.setAttribute('aria-label', 'Play'); }); media.addEventListener('timeupdate', () => follow()); media.addEventListener('error', () => { if (held === media) toast('This file can’t be played here. Its words are still searchable.', true); }); }
    const step1 = () => { if (!media.paused && folio.contains(strip)) { follow(); requestAnimationFrame(step1); } };
    const flag = (t, text) => { const lines = [heardAt(t), text]; return h('button', { ...told(lines), style: `left:${t / long * 100}%`, onclick: () => seek(t, true) }); }, sum = points(r, p => p.at != null && seek(p.at, true), list1 => flags.replaceChildren(...list1.filter(p => p.places[0]?.at != null).map(p => flag(p.places[0].at, p.text))));
    const todo = d.todo.length > 0 && part('Agreed', 'Found by rules', h('ul', { class: 'agreed' }, d.todo.map(t => h('li', {}, h('button', { type: 'button', onclick: () => seek(t.at ?? 0, true) }, t.text, h('small', {}, [t.who, t.day && day(t.day), t.at != null && heardAt(t.at)].filter(Boolean).join(', ')))))));
    put(short1(r.name), [d.made && date1(d.made), size(r.bytes), d.link && ''].filter(Boolean).join(', '), h('div', { class: `tape${d.film ? ' film' : ''}` }, media && h('div', { class: 'deck' }, d.film && h('div', { class: 'screen' }, media), flags, strip, h('div', { class: 'deck-keys' }, key, clock1, h('span', { class: 'gap' }), button('Back 10 s', () => seek(time() - 10), ''), pace)),
      h('div', { class: 'two-ways' }, script, h('div', { class: 'gists report', 'data-secret': 'yes' }, part('In short', '', sum), todo, d.shown.length > 0 && part('Shown', '', h('ul', { class: 'agreed' }, d.shown.map(s => h('li', {}, h('button', { type: 'button', onclick: () => seek(s.at, true) }, s.text.slice(0, 140), h('small', {}, heardAt(s.at))))))))) ), rules(r, x => { r = x; folio.querySelector('footer').replaceChildren(...rules(x, () => {}).flat().filter(Boolean)); }), r.what === 'note' && h('button', { class: 'plain', type: 'button', onclick: () => write(r) }, 'Change it'), d.link && h('a', { class: 'plain', href: d.link, target: '_blank', rel: 'noreferrer' }, 'Open where it is from'));
    folio.seek = seek; const from = got.start || got.end ? got.at || 0 : 0; requestAnimationFrame(() => seek(from, 'still'));
  }

  // Files can be dropped anywhere in the window.
  const root = at.root; root.addEventListener('dragover', e => { if ([...e.dataTransfer.types].includes('Files')) { e.preventDefault(); root.classList.add('drop'); } }); root.addEventListener('dragleave', e => { if (!root.contains(e.relatedTarget)) root.classList.remove('drop'); }); root.addEventListener('drop', e => { e.preventDefault(); root.classList.remove('drop'); add([...e.dataTransfer.files]); });
  const end = w.closed; w.closed = () => { clearTimeout(poll); clearTimeout(wait); stopPlaying(); leaving?.(); end?.(); };
  async function load() { try { all = await api('/api/desk/documents'); ready = true; pickFile.accept = all.kinds.join(); draw(); stack(); if (all.reading.length) pulse(); } catch (e) { at.say('The documents can’t be read.', e.message, button('Try again', load, 'main')); } }
  const first = load(); first.then(() => { if (!listing && all.rows.length) box.focus({ preventScroll: true }); });
  return { show: [root], go: async to => { await first; if (to.files) return add(to.files); if (to.find) { box.value = to.find; browse(''); return look(); } if (to.note) return write(); if (to.passage || to.document) return show1(to.passage ? { passage: to.passage } : { document: to.document, page: to.page || 1 }); } };
}
