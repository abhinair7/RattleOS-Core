'use strict';
/* The start: one field that everything can be said to, typed or spoken. What comes of it happens right here. An answer from the records
   stands there at once, a change waits for a yes, and an agent reads what the job needs while you watch. */
const talk = { turns: null, crew: null, door: null, with: null, room: null, before: null, options: null, into: null, pending: null, run: null, timer: 0, last: '', at: -1 };
// The whole conversation goes along with a question, and not only its last sentence. What HR said is never in it.
talk.story = []; { let now = null; Object.defineProperty(talk, 'before', { get: () => now, set: said => { now = said; if (said) talk.story = [...talk.story, said].slice(-20); } }); }
// What fits a company that has only just begun, and one that has records.
const tries = () => { const r = here(); if (!r && talk.with) return ['What do most people get wrong here?', 'Where would you start?']; if (r) return [...new Set(r.drawers.map(d => ASKS[d.id]).filter(Boolean))].slice(0, 3); return S.machines.length || S.orders.length ? ['Who owes us money?', 'What should we order next?', S.machines.some(m => m.stopped) ? `Why does ${S.machines.find(m => m.stopped).name} keep stopping?` : 'Which orders can ship?'] : ['Where does AI pay for us?', 'Remember: we close at noon']; };
const need = h('input', { id: 'need', placeholder: 'What do you need?', 'aria-label': 'What do you need?', autocomplete: 'off', spellcheck: false, maxLength: 30000, onpaste: e => { const all = e.clipboardData?.getData('text') || ''; if (!/\n/.test(all)) return; /* One line would swallow the ends of the others. */ e.preventDefault(); const typed = need.value.trim(); if (tableIn(all)) return handed({ text: typed ? `${typed}\n${all}` : all }); need.setRangeText(all.trim().replace(/\s+/g, ' ').slice(0, 30000), need.selectionStart, need.selectionEnd, 'end'); need.whole = { line: need.value.trim(), all: `${typed}\n${all}`.trim().slice(0, 30000) }; need.dispatchEvent(new Event('input')); }, oninput: () => { talk.at = -1; under(); meanwhile(need, under); }, onkeydown: e => {
  const n = $('under').querySelectorAll('[role=option]').length;
  if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && n) { e.preventDefault(); const step = e.key === 'ArrowDown' ? 1 : -1; talk.at = talk.at < 0 ? step > 0 ? 0 : n - 1 : talk.at + step >= n || talk.at + step < 0 ? -1 : talk.at + step; under(); }
  else if (e.key === 'ArrowUp' && !need.value && talk.last) { e.preventDefault(); need.value = talk.last; }
  else if (e.key === 'Escape') { e.stopPropagation(); if (need.value) { need.value = ''; under(); } else if (talk.turns?.children.length) settle(); }
} });
// What this person wants to know each time, answered now.
const pins = { all: [], async load() { try { this.all = (await api('/api/desk/pins')).pins; under(); index(); } catch { /* The rest of the start works without them. */ } }, async drop(p) { this.all = (await api('/api/desk/pins', { remove: p.id })).pins; under(); } };
const near4 = () => { const text = need.value.trim(); if (!text || isWork(text)) return []; const known = instantly(text); return [known, ...find(text).filter(r => !/^(Solve|Ask): /.test(r.name))].filter(Boolean).slice(0, 4); };
function under() {
  const near = near4(), line = (label, all) => h('p', {}, h('span', {}, label), all.map(([name, go]) => h('button', { type: 'button', onclick: go }, name)));
  $('under').replaceChildren(...need.value.trim() ? near.map((r, i) => h('button', { type: 'button', role: 'option', 'aria-selected': String(i === talk.at), onclick: () => { need.value = ''; under(); r.go(); } }, h('b', {}, r.name), h('small', {}, r.note)))
    : [!here() && pins.all.length > 0 && h('div', { class: 'pins' }, pins.all.filter(p => !document.body.classList.contains('told') || S.summary?.needs?.length || p !== pins.all.find(x => x.list && !x.gone)).map(p => h('div', {}, h('button', { type: 'button', class: p.gone ? 'gone' : '', onclick: () => p.go ? launch('bases', p.go) : tell(p.question) }, h('b', {}, p.question), h('small', {}, p.text)), h('button', { type: 'button', class: 'off', 'aria-label': `Stop showing: ${p.question}`, title: 'Stop showing this', onclick: oops(() => pins.drop(p)) }, '×')))),
      here() && line('Ask', tries().map(t => [t, () => tell(t)]))].filter(Boolean));
}
const FIRST = 'What is your work?';
function home() {
  pins.load(); if ($('front').children.length) { under(); return index(); }
  talk.turns = h('div', { class: 'turns', 'aria-live': 'polite' });
  const speak_ = talk.dot = h('button', { type: 'button', id: 'dot', 'aria-label': 'Speak', title: 'Speak, or hold the space bar', onpointerdown: e => e.preventDefault(), onclick: () => { need.focus(); if (hear.why) return toast(hear.why, true); hear.on ? finish() : listen(); } }, lit(Object.assign(document.createElement('canvas'), { className: 'small' })));
  // The day comes first, as a person would say it. The field to ask in stands below it.
  talk.today = h('section', { id: 'today', hidden: true });
  talk.who = h('header', { id: 'who' }); talk.rest = h('nav', { id: 'index', 'aria-label': 'What Mello tested' }); talk.ahead = h('section', { id: 'ahead', hidden: true });
  talk.door = h('button', { type: 'button', class: 'plain', id: 'door', onclick: () => { if (here()) return walk(null); office.open = !office.open; paintOffice(); index(); } });
  talk.around = h('nav', { class: 'around', 'aria-label': 'What else needs somebody' }); deep($('office'));
  $('front').replaceChildren(lit(Object.assign(document.createElement('canvas'), { id: 'sky' })), speak_, talk.around, talk.who, talk.today, talk.ahead, talk.rest, talk.turns, h('form', { onsubmit: e => { e.preventDefault(); const near = near4(), text = need.value.trim(), one = near[talk.at] || !roomNamed(text) && near.find(r => r.name.toLowerCase() === text.toLowerCase()); if (!text) return; if (one) { need.value = ''; under(); return one.go(); } tell(need.whole?.line === text ? need.whole.all : text); } }, need, h('button', { type: 'button', class: 'hand', 'aria-label': 'Choose a file', title: 'Choose a file, or drop it here', onclick: chooseList }, '+')), h('div', { id: 'under', role: 'listbox', 'aria-label': 'What fits' }), talk.door); ahead();
  under(); index(); if (document.body.classList.contains('bare') && document.activeElement === document.body) need.focus({ preventScroll: true }); arrive(); setInterval(() => { arrive(); if (!document.hidden && document.body.classList.contains('bare')) { index(); if (pins.all.length) pins.load(); } }, 30000);
}
// What was tested when Rattle OS started, and is tested again while it runs. Only what needs a person has a colour.
// The first time on a day it says good morning.
let hailed = null; const hail = () => { if (hailed === null) { const day_ = new Date().toDateString(), hour = new Date().getHours(); hailed = localStorage.getItem('met') === day_ ? '' : `Good ${hour < 12 ? 'morning' : hour < 18 ? 'afternoon' : 'evening'}. `; localStorage.setItem('met', day_); } return hailed; };
async function index() {
  let d, post; try { [d, post] = await Promise.all([api('/api/desk/front'), api('/api/desk/mail', {}).then(p => p.letters.length, () => 0)]); } catch { return; }
  const open_ = d.parts.filter(p => p.state !== 'ok'), grave = open_.find(p => p.state === 'bad'), first = S.summary?.needs?.[0], odd = !grave && d.first, list = !first && pins.all.find(p => p.list && !p.gone), news = grave ? { head: grave.said.replace(/[.]?$/, '. Shall I show it?'), go: () => launch(grave.app, grave.go || undefined) } : odd ? { head: `${odd.head} ${odd.so}`, go: () => tell(odd.ask) } : first ? problem(null, first) : list && { head: list.text, go: () => tell(list.question) };
  // The day in a sentence, before anything else.
  const blank = document.body.dataset.blank = !news && !['machines', 'products', 'customers', 'orders'].some(k => S[k]?.length) && !pins.all.length; talk.today.hidden = office.open; talk.offer = grave ? news.go : odd ? odd.ask : null; document.body.classList.toggle('told', !!news || blank); if (blank && !here()) need.placeholder = 'Such as supply chain'; else if (need.placeholder === 'Such as supply chain') need.placeholder = 'Ask anything';
  // One sentence is enough. Something wrong with the system itself comes before everything else.
  const head = blank ? FIRST : news ? `${hail()}${news.head}${odd ? ` ${odd.offer}` : ''}` : hail().trim() || 'Nothing needs you.';
  if (talk.today.dataset.said !== head) { talk.today.dataset.said = head; talk.today.replaceChildren(h('h1', {}, news ? h('button', { type: 'button', onclick: news.go || (() => launch('overview')) }, head) : head)); under(); }
  if (!blank) welcome(head);
  // Whatever else needs somebody is a point of gold around the light. Its words come when somebody looks closer.
  talk.around.replaceChildren(...post ? [h('button', { type: 'button', onclick: () => tell('Which emails need me?') }, h('b', {}, many(post, 'email')), h('span', {}, 'Each with an answer, where I have one'))] : [], ...(S.summary?.needs || []).slice(1, post ? 6 : 7).map(n => { const p = problem(null, n); return h('button', { type: 'button', onclick: () => launch('overview', { need: n }) }, h('b', {}, p.title), h('span', {}, p.sum)); }));
  $('index').hidden = (!!news || blank) && !office.open; $('index').replaceChildren(...open_.filter(p => !news || p.app !== 'overview').slice(0, office.open ? 9 : 1).map(p => h('button', { class: 'bad', onclick: () => launch(p.app, p.go || undefined) }, h('span', {}, p.name), h('span', {}, p.said))), ...(!open_.length || !office.open ? [] : [h('button', { title: d.parts.filter(p => p.state === 'ok').map(p => `${p.name}: ${p.said}`).join('\n'), onclick: () => launch('health') }, h('span', {}, 'Everything else'), h('span', {}, 'Tested, and it works'))]));
}
function settle() { talk.crew = talk.with = talk.job = talk.lean = null; clearInterval(talk.timer); if (talk.run?.busy) api('/api/desk/agents', { do: 'stop' }).catch(() => {}); if (talk.pending) api('/api/desk/confirm', { id: talk.pending, yes: false }).catch(() => {}); Object.assign(talk, { before: null, options: null, into: null, pending: null, run: null }); talk.turns.replaceChildren(); document.body.classList.remove('talking'); paintOffice(); need.focus(); }

/* A list that was handed over: chosen, dropped or pasted. What in it needs somebody stands there at once, and it is kept only after a yes. */
const TABS = ['\t', ';', ',', '|'], tableIn = text => { const lines = text.split(/\r?\n/).filter(l => l.trim()).slice(0, 5); return [0, 1].some(from => { const [head, ...rest] = lines.slice(from); return rest.length > 0 && TABS.some(m => { const n = head.split(m).length; return n > (m === ',' ? 2 : 1) && rest.every(l => l.split(m).length >= n); }); }); };
const chooseList = () => pickSheet(handed);
// Somebody who asks how a list gets in is given the way in.
const wantsIn = text => /^(?:(?:how|where) (?:do|can|should|could) (?:i|we) (?:get|bring|put|import|upload|add|load|open|send|give)|can (?:i|we) (?:bring|import|upload|add|load|open|give)|(?:i|we) (?:have|got|want to (?:import|upload|load|bring in))|(?:import|upload|load|open|read|bring in)) (?:you )?(?:(?:my|our|a|an|some|the|this) )?(?:\w+ )?(?:data|excel|csv|spreadsheet|list|file|table)s?(?: (?:file|sheet|list)s?)?(?: (?:in|into|to|here|mello|mellobell|this|it))*[ .?!]*$/i.test(text.trim());
// A company to put it into, and an empty stage to say it on.
async function cleared(name) {
  try { if (!S.company) { S = await api('/api/desk/start', { name: 'My company', currency: money5(), tax: '0', sample: false }); $('hello').hidden = true; await ready(); } } catch (e) { toast(e.message, true); return null; }
  while (trail.length) shut(trail.at(-1)); if (here()) await walk(null); talk.crew = talk.with = null; return turn(name);
}
const wordy = rows => rows.some(r => r.slice(1).some(x => String(x).length > 40)) ? 'sentences' : '';  // Sentences wrap. Figures stay on one line.
const lines3 = rows => rows.length > 0 && h('table', { class: wordy(rows) }, h('tbody', {}, rows.map(([k, ...v]) => h('tr', {}, h('td', {}, k), v.map(x => h('td', { class: 'num' }, x))))));
async function handed(from, dates, due) {
  let list = from; if (from instanceof File) try { const got = await sheetOf(from); list = { text: got.text, name: titleOf(got.edi ? got.name : from.name), others: got.others }; } catch (e) { return toast(e.message, true); }
  const place = await cleared(list.name || 'What you pasted'); if (!place) return; const { root, show, told } = place;
  try {
    const usual = new Date(2027, 0, 31).toLocaleDateString().startsWith('31') ? 'day' : 'month', a = await api('/api/desk/office', { do: 'given', name: list.name || 'what you pasted', text: list.text, dates, due, usual }); if (a.text) list = { ...list, text: a.text }; if (a.room) credit(root, [a.room]);
    const keepIt = async () => {
      try {
        if (S.company.sample) { show(h('p', { class: 'dim' }, 'Making room for your own company…')); await ownNow(); }
        const r = await api('/api/desk/office', { do: 'keep', name: list.name || a.called, text: list.text, dates, due }); await refresh(); await laidOut(); await pins.load(); index();
        const asks = r.ask ? [r.ask] : [{ orders: 'Which orders can ship?', products: 'What is running low?', customers: 'Who are our best customers?', purchases: 'Which supplier is late?', machines: 'Which machine stops most?' }[r.kind], 'What needs me today?'].filter(Boolean);
        show(h('h1', {}, r.say), r.out > 0 && h('p', {}, `${many(r.out, 'row')} stayed out. `, h('button', { type: 'button', class: 'plain', onclick: () => launch('bring', { file: new File([list.text], `${list.name || 'List'}.csv`) }) }, 'See why')), h('div', { class: 'ends' }, S.company.name === 'My company' && button('Name your company', nameIt, 'main'), asks.map(t => button(t, () => tell(t), '')), button('Another list', chooseList, '')));
      } catch (e) { show(h('p', { class: 'bad' }, e.message), h('div', { class: 'ends' }, button('Another list', chooseList, ''))); }
    };
    talk.before = { ask: list.name || 'A list', answer: a.say };
    show(h('h1', {}, a.say), a.more && h('p', {}, a.more), a.odd && h('p', {}, `I read ${a.odd.text} as ${a.odd.is}. `, h('button', { type: 'button', class: 'plain', onclick: () => { root.remove(); handed(list, a.odd.first, due); } }, `No, ${a.odd.or}`)),
      lines3(a.rows),
      h('div', { class: 'ends' }, a.days?.map(c => button(c, () => { root.remove(); handed(list, dates, c); }, '')), a.keep && !a.days?.length && button(S.company.sample ? 'Start my own company with it' : 'Keep it, and look each day', keepIt, 'main'), a.asks.map(t => button(t, () => tell(t), '')), button('Another list', chooseList, '')), h('p', { class: 'dim' }, `${list.others?.length ? `Only the first sheet. ` : ''}${a.how}`)); told(a.say);
  } catch (e) { show(h('p', { class: 'bad' }, e.message), h('div', { class: 'ends' }, button('Another list', chooseList, 'main'))); }
}
/* The company's own database. It is asked where it is, only for reading, and what comes here is counts and the few rows that need somebody. */
const addressIn = text => text.match(/\b(?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|rediss?|mssql|sqlserver):\/\/\S+/i)?.[0].replace(/[.,;!?)"'’”]+$/, '');
const wantsBase = text => /^(?:(?:(?:please|can you|could you|would you|(?:i|we) (?:want|need|would like) to|(?:i|we)[’']?d like to|let[’']?s|help (?:me|us)(?: to)?),? )*(?:(?:connect|ask|query|use|read|open|link|hook up|plug in|sign in(?: to)?|look (?:in|into|at))(?: to| with)? (?:(?:my|our|the|a) )?|set up (?:my|our) )(?:own )?(?:company(?:[’']s)? )?(?:own )?(?:(?:data ?base|postgres(?:ql)?|sqlite|mysql|mariadb|sql server|oracle)(?: (?:database|file|server))?)(?: (?:to|with) (?:mello|you))?(?: please)?|(?:our|my) (?:data|records) (?:is|are|lives?|sits?) (?:in|on) (?:a |an )?(?:postgres(?:ql)?|sqlite|mysql|mariadb|sql server|oracle)(?: database| server)?(?:[,.]? (?:can you )?(?:connect|read|use)(?: to)?(?: it)?)?)[ .?!]*$/i.test(text.trim());
async function theirs(from = {}) {
  const stage = await cleared('Your database'); if (!stage) return; const { show, told } = stage;
  const form = (was, wrong) => {
    const address = h('input', { required: true, value: was.address || '', placeholder: 'postgresql://name@server/database', 'aria-label': 'Address of the database', autocomplete: 'off', spellcheck: false, oninput: () => { password.hidden = /^[~/]/.test(address.value); } }), password = h('input', { type: 'password', placeholder: 'Password', 'aria-label': 'Password', autocomplete: 'off' });
    show(h('h1', {}, 'Where is your database?'), h('p', { class: wrong ? 'bad' : '' }, wrong || 'I only read. Your rows stay there, and I ask it to count.'), h('form', { class: 'theirs', onsubmit: e => { e.preventDefault(); look({ address: address.value, password: password.value }); } }, address, password, h('button', { class: 'do main' }, 'Look')),
      h('p', { class: 'dim' }, 'Whoever runs it can give you this line. Ask for a sign-in that can only read. The path of an SQLite file works too.')); (was.address ? password : address).focus();
  };
  const look = async given => {
    const [, start, secret, rest] = (given.address || '').match(/^(\w+:\/\/[^:@/]+):([^@]*)(@.*)$/) || []; if (start) given = { ...given, address: start + rest, password: given.password || decodeURIComponent(secret) };
    show(h('p', { class: 'dim' }, 'Asking your database…'));
    try {
      const a = await api('/api/desk/office', { do: 'theirs', ...given }), spot = { place: a.place, table: a.table, schema: a.schema };
      const keepIt = async () => {
        try {
          if (S.company.sample) { show(h('p', { class: 'dim' }, 'Making room for your own company…')); await ownNow(); await api('/api/desk/office', { do: 'theirs', ...given, table: a.table, schema: a.schema }); }
          const r = await api('/api/desk/office', { do: 'pin theirs', ...spot }); await refresh(); await laidOut(); await pins.load(); index(); show(h('h1', {}, r.say), h('div', { class: 'ends' }, S.company.name === 'My company' && button('Name your company', nameIt, 'main'), button(r.ask, () => tell(r.ask), '')));
        } catch (e) { toast(e.message, true); look(given); }
      };
      talk.before = { ask: 'Your database', answer: a.say };
      show(h('h1', {}, a.say), a.more && h('p', {}, a.more), lines3(a.rows), h('div', { class: 'ends' }, !a.lost && button(S.company.sample ? 'Start my own company with it' : 'Keep looking for me', keepIt, 'main'), a.others.slice(0, 4).map(o => button(`Look at ${o.table}`, () => look({ ...given, ...o }), ''))), h('p', { class: 'dim' }, a.how)); told(a.say);
    } catch (e) { form(given, e.message); }
  };
  if (/:\/\/[^:@/]+:[^@]+@/.test(from.address || '')) look(from); else form(from, from.note);
}
// From the example to a company of one's own. Mello starts anew for it, so the page waits until it answers.
async function ownNow() {
  await api('/api/desk/own', {}); let gone = false; for (let n = 0; n < 80 && !gone; n++) { await new Promise(r => setTimeout(r, 250)); try { const now = await api('/api/desk'); gone = !now.company; } catch { /* It is starting. */ } }
  if (!gone) throw Error('I couldn’t make room for your own company. The example is as it was. Try it again.');
  born = null; changes = undefined; S = await api('/api/desk/start', { name: 'My company', currency: money5(), tax: '0', sample: false }); office.key = '';
}
const nameIt = () => sheet({ el: $('world') }, 'What is your company called?', [['name', 'Name', { required: true, maxLength: 80, autocomplete: 'organization' }]], async v => { S = await api('/api/desk/start', { rename: true, name: v.name }); paintOffice(); index(); }, 'Save');

/* One thing that was said, and what came of it */
function turn(title, aloud_) {
  need.value = ''; need.placeholder = 'Ask anything'; talk.at = -1; under(); document.body.classList.add('talking');
  const text = title, out = h('div', { class: 'out' }), say = h('div', { class: 'say' }), root = h('article', {}, h('h2', {}, text.length > 300 ? `${text.trim().slice(0, 120).trim()}…` : text), say, out), show = (...x) => { out.replaceChildren(...x.flat(3).filter(x => x != null && x !== false)); inSight(root); }, told = words => {
    if (!aloud_) return; if (!alone()) return speak(words);  // What is on the screen is what is said, and then it listens, so that a yes needs no hand.
    speak(gist(out, text) || words).then(() => { if (aloud_ === 'say' || !alone() || !spoken.on || hear.on || hear.why || document.hidden || talk.turns.lastElementChild !== root) return; need.placeholder = LISTENS; mood('listen'); listen({ answer: true, more: true }); });
  };
  if (alone()) mood('think'); new MutationObserver(() => { say.dataset.with = out.querySelector('[data-with]')?.dataset.with || ''; reply(say, gist(out, text), alone() && !hear.on); }).observe(out, { childList: true, subtree: true, characterData: true });
  talk.turns.append(root); show(h('p', { class: 'dim' }, 'Looking…')); need.focus(); return { root, show, told };
}
/* At the front there is the light, one message and the field. Nobody has to choose: Mello says what it would do, and a word is enough. The tables, the
   reasons and everything that can be set lie behind it, in Rattle OS, which is for whoever looks after it. "Show me" brings those of one answer. */
const alone = () => !office.open && !here(); const LISTENS = 'I’m listening';
const OFFERS = { 'Name your company': 'Do you want to give your company its name?', 'Start my own company with it': 'Shall I start your own company with it?', 'Keep looking for me': 'Shall I keep looking?', 'Choose a file': '', 'Another list': '', 'Enter them': 'Do you have them at hand?' };
const offered = out => [...out.querySelectorAll('.ends .main')].find(b => !b.closest('form')), wouldDo = b => b ? OFFERS[b.textContent] ?? `Shall I ${b.textContent[0].toLowerCase()}${b.textContent.slice(1)}?` : '';
function gist(out, asked_) {
  const text = x => { const c = x.cloneNode(true); c.querySelectorAll('button').forEach(b => b.remove()); return c.textContent.trim(); }, only = [...out.querySelectorAll('.said-only')], all = only.length ? only : [...out.children].filter(x => x.matches('h1,p:not(.dim),.verdict'));
  const parts = all.map(text).filter(Boolean), names = /\b(?:which|who|whom|list|what are|all)\b/i.test(asked_) ? [...out.querySelectorAll(':scope>table tr')].map(r => r.cells[0]?.textContent.trim()).filter(Boolean) : [];
  let words = parts.reduce((so, p, i) => !so || only.length || i === 1 || so.length + p.length < 400 ? `${so} ${p}`.trim() : so, ''); if (!words) return '';
  if (names.length && !names.some(n => words.includes(n))) words += ` ${list3(names.length > 5 ? [...names.slice(0, 4), `${names.length - 4} more`] : names)}.`;
  const next = /\?$/.test(words) ? '' : wouldDo(offered(out)); return next ? `${words} ${next}` : words;
}
// A word stands for what Mello offered. What is asked for a change of the records goes its own way, with the change that was shown.
function pressed(text) {
  const root = talk.turns.lastElementChild, out = root?.querySelector('.out'), t = plainly(text); if (root && YES.test(t)) nod(); if (!root && (SHOW.test(t) || NO.test(t) || YES.test(t) && !talk.offer)) { const { show } = turn(text); show(h('p', {}, SHOW.test(t) ? 'What would you like to see?' : 'There is nothing to decide right now.')); return true; } if (!out || !t || talk.pending || talk.options || talk.into || talk.crew) return false;
  if (SHOW.test(t)) { root.classList.add('whole'); if (/how|why/.test(t)) out.querySelectorAll('details').forEach(d => { d.open = true; }); need.value = ''; inSight(root); return true; }
  const all = [...out.querySelectorAll('button')].filter(b => !b.disabled && b.type === 'button'), main = offered(out), one = all.find(b => plainly(b.textContent) === t) || YES.test(t) && wouldDo(main) && main || NO.test(t) && all.find(b => /^No\b/.test(b.textContent));
  if (one) { need.value = ''; under(); root.querySelector('h2').textContent = text; one.click(); return true; }
  if (NO.test(t) && wouldDo(main)) { const { show } = turn(text); show(h('p', {}, 'All right.')); return true; } return false;
}
// The end of an answer is shown, unless that would cut off its beginning.
const inSight = root => root.scrollIntoView({ block: root.offsetHeight > root.parentNode.clientHeight ? 'start' : 'end' });
async function tell(text, aloud_) {
  const address = addressIn(text); if (address || wantsBase(text)) { const other = !address && text.match(/\b(?:mysql|mariadb|sql server|oracle)\b/i)?.[0]; return theirs(address ? { address } : other ? { note: `I can ask PostgreSQL and SQLite so far, not ${other}. Save the list you care about as a file and drop it here.` } : {}); } // Before it is written down anywhere, because a password can be in it.
  const hushed = voiced(text); if (hushed) { const { show } = turn(text); return show(h('p', {}, hushed)); }
  if (alone() && pressed(text)) return; if (alone() && talk.offer && !talk.turns.children.length && YES.test(plainly(text))) { if (typeof talk.offer === 'function') { need.value = ''; return talk.offer(); } text = talk.offer; }
  if (isWork(text)) try { return await firstDay(text, aloud_); } catch { talk.turns.lastChild?.remove(); /* It was something else. */ }
  talk.last = text; const { root, show, told } = turn(text, aloud_);
  // Somebody argues back while a change waits. The change keeps waiting, and they get an answer.
  if (talk.pending && talk.argued && /\b(?:they (?:always|usually|do|will) pay|they[’']?ll pay|good for it|trust them|(?:big|important|good|old|loyal) (?:customer|client))\b/i.test(text)) {
    const r = await api('/api/desk/office', { do: 'ask', text, room: at_() }).catch(() => null), decide = talk.decide, tap = yes => () => decide(yes, show, told).catch(e => show(h('p', { class: 'bad' }, e.message)));
    if (r?.say) { const words = `${r.say} ${r.more || ''}`; show(h('p', { class: 'said-only' }, `${words} Do it anyway, yes or no?`), h('h1', {}, r.say), h('p', {}, r.more), h('div', { class: 'ends' }, button('Do it anyway', tap(true), ''), button('No', tap(false), 'main'))); return told(words); }
  }
  if (wantsIn(text)) return show(h('h1', {}, 'Choose the file, and I’ll read it.'), h('p', {}, 'Excel or CSV. You can also drop it anywhere here, or paste the rows. Nothing is kept before you say so.'), h('div', { class: 'ends' }, button('Choose a file', chooseList, 'main')));
  try {
    if (/^(undo|take (it|that) back)( that| it| please)*[.!]?$/i.test(text)) { const last = undoable; undoable = []; if (!last.length) return show(h('p', {}, 'There is nothing to take back.')); await takeBack(last); return show(h('p', {}, 'Taken back.')); }
    const to = !talk.pending && !talk.into && roomNamed(text); if (to) { await walk(to.id); return show(h('p', {}, to.id ? `This is ${to.name}.` : 'Back at the front desk.')); }
    if (talk.crew) { const t = plainly(text); if (REST.test(t)) return await crewed({ text: talk.crew.text, given: talk.crew.given, rest: true }, show, told); if (YES.test(t)) text = talk.crew.ask.usual; if (!/^(stop|cancel|never ?mind|forget it)[.!]?$/i.test(text)) return await crewed({ text: talk.crew.text, given: { ...talk.crew.given, [talk.crew.ask.id]: text } }, show, told); talk.crew = null; return show(h('p', {}, 'All right. Nothing was started.')); }
    const t = plainly(text), chosen = talk.options && (YES.test(t) || NO.test(t) || /^(?:the )?(?:\d|first|second|third|last)(?: one)?$/.test(t) || talk.options.some(o => plainly(o.label) === t));  // A word that answers the question on the screen isn't a new one.
    const free = !talk.pending && !talk.into && !chosen, me = here(), own = me && free && small(text, me); if (own) { show(h('h1', {}, own)); return told(own); }
    // What HR says about people is never passed on to another colleague.
    const staff = free && await api('/api/desk/office', { do: 'ask', text, room: at_(), job: talk.job, before: talk.before?.answer }).catch(() => null);
    if (staff?.crew) { return crewShown(staff.crew, show, told); }
    if (staff?.enter) { talk.with = staff.room; paintOffice(); show(h('h1', { class: 'long' }, staff.say)); credit(root, [staff.room]); return told(staff.say); }
    if (staff?.say) { talk.options = null; return spoke(staff, text, show, told, root); }
    // First comes how it would be built, before anything is.
    const built = free && !staff?.say && (me?.drawers.some(d => d.id === 'pages:agents') || /\b(agents?|assistant|(chat)?bot|copilot|automation|worker)\b/i.test(text)) && await api('/api/desk/office', { do: 'plan', text, room: at_() }).catch(() => null);
    if (built?.plan) { if (built.plan.steps) talk.job = text; credit(root, [built.room]); show(planned(built.plan)); return told(built.plan.say || `I would start with ${built.plan.name}. ${built.plan.why}`); }
    const { before, options, into, pending } = talk; Object.assign(talk, { options: null, into: null });
    const say = (words, more) => api('/api/desk/say', { text: words, context: { waiting: !!pending, options, before, lean: talk.lean }, ...more });
    let a = into ? await say(text, { into }) : null; if (a?.kind !== 'do') a = await say(text);
    if (pending && ['yes', 'no'].includes(a.kind)) return await talk.decide(a.kind === 'yes', show, told);
    if (pending) { talk.pending = null; api('/api/desk/confirm', { id: pending, yes: false }).catch(() => {}); }
    await answerTo(a, text, show, told);
  } catch (e) { show(h('p', { class: 'bad' }, e.message)); }
}
// A plan for something to build: how the problem looks, the steps it takes and who does each, what has to be there, and what can go wrong.
function planned(p) {
  if (!p.hurts) return [h('h1', {}, p.say), h('div', { class: 'ends' }, p.ways.map(w => button(w, () => tell(`Build an agent for ${w[0].toLowerCase()}${w.slice(1)}`), '')))];
  const go = () => p.build.task ? launch('agents', { task: `${p.build.task.ask}. ${p.build.task.rules}` }) : p.build.say ? solveFor(p.build.say) : launch(p.build.app), missing = p.needs.filter(n => !n.here);
  return [h('h1', {}, p.for ? `${p.for}: I’d start with “${p.name}”.` : `${p.name}.`), h('p', {}, p.hurts), h('p', {}, h('b', {}, p.why)),
    h('ol', { class: 'plan' }, p.steps.map(s => h('li', { 'data-who': s.who }, h('b', {}, s.name), h('span', {}, s.say)))),
    h('dl', { class: 'links' }, h('dt', {}, 'Where it fails'), h('dd', {}, p.fails), h('dt', {}, 'AI model'), h('dd', {}, p.model.say), h('dt', {}, 'To connect'), h('dd', {}, missing.length ? missing.map(n => n.app ? h('button', { type: 'button', class: 'plain', onclick: () => launch(n.app) }, n.name) : n.name) : 'Everything it needs is here.'),
      p.time && [h('dt', {}, 'Work'), h('dd', {}, `About ${p.time} hours, with what has to be connected`)], p.worth && [h('dt', {}, 'Could be worth'), h('dd', {}, `${bare(p.worth.low * 100)} to ${bare(p.worth.high * 100)} a month at a usual size of company. `, h('button', { type: 'button', class: 'plain', onclick: () => launch('industry', { text: p.for }) }, 'Work it out for yours'))]),
    h('div', { class: 'ends' }, button('Build it', go, 'main'), p.model.get && button('Get the model first', () => launch('models'), '')), p.next.length > 0 && h('p', { class: 'dim' }, 'Next in line: ', p.next.map((n, i) => [i ? ', ' : '', h('button', { type: 'button', class: 'plain', onclick: () => tell(n.ask) }, n.name)]))];
}
// What nobody asked about, but touches what was just answered. Two at most, and one that is sent away stays away.
async function touching(text, said_, root) {
  const d = await api('/api/desk/office', { do: 'beside', text, said: said_, room: talk.room || at_() }).catch(() => null); if (!d?.finds.length || !root?.isConnected) return;
  const box = h('section', { class: 'beside' }, h('p', { class: 'dim' }, 'You didn’t ask, but it touches this'), d.finds.map(f => { const line = h('p', {}, f.say, ' ', h('b', {}, f.so), ' ', h('button', { type: 'button', class: 'plain', onclick: oops(async () => { await api('/api/desk/office', { do: 'beside', drop: f.id }); line.remove(); if (!box.querySelector('b')) box.remove(); }) }, 'Not useful')); return line; }));
  root.append(box); inSight(root);
}
// What a colleague expects and when it will be known, once they have earned to say so unasked.
async function ahead(change) {
  const d = await api('/api/desk/office', { do: 'expect', ...change }).catch(() => null), box = talk.ahead; if (!d || !box) return;
  box.hidden = !d.next && !d.offer; box.replaceChildren(...[d.next && h('p', {}, `${d.next.say} `, h('span', { class: 'dim' }, d.next.record), ' ', button('Stop saying this', oops(() => ahead({ change: `first:${d.next.room}`, yes: false })), 'plain')),
    d.offer && h('p', {}, `${d.offer.say} `, button('Yes', oops(() => ahead({ change: d.offer.id, yes: true })), ''), button('No', oops(() => ahead({ change: d.offer.id, yes: false })), ''))].filter(Boolean));
}
// Something large is talked through first: who says what, one question at a time, and then one plan.
const crewed = async (body, show, told) => crewShown(await api('/api/desk/office', { do: 'crew', ...body }), show, told);
function crewShown(c, show, told) {
  talk.crew = c.ask ? c : null; const says = all => h('dl', { class: 'round' }, all.flatMap(r => [h('dt', {}, r.who), h('dd', {}, r.says, r.so && h('b', {}, ` ${r.so}`))]));
  // The one that people talk to says the first thing. What the others said to each other lies behind it.
  const [first, ...rest] = c.rounds, behind = all => all.length > 0 && h('details', {}, h('summary', {}, `${list3([...new Set(all.map(r => r.who))])} looked at it too`), says(all));
  if (c.ask) { show(h('p', { class: 'said-only' }, `${Object.keys(c.given || {}).length ? '' : 'A few questions first, one at a time. '}${c.ask.asks} ${c.ask.ways.length > 1 ? `I would say: ${c.ask.usual[0].toLowerCase()}${c.ask.usual.slice(1)}. Yes, or tell me yours.` : ''}`), h('p', {}, c.say), first && h('p', {}, first.says, ' ', h('b', {}, first.so)), behind(rest), h('h1', {}, c.ask.asks), h('div', { class: 'ends' }, c.ask.ways.map(w => button(w, () => tell(w), '')), button('Decide the rest for me', oops(() => crewed({ text: c.text, given: c.given, rest: true }, show, told)), 'plain')), h('p', { class: 'dim' }, c.ask.left === 1 ? 'This is the last question.' : `${c.ask.left} questions at most, and then there is a plan.`)); need.focus(); return told(c.ask.asks); }
  const file = () => { const a = h('a', { href: URL.createObjectURL(new Blob([c.brief], { type: 'text/markdown' })), download: `${c.text.slice(0, 60).replace(/[^\w ]/g, '').trim()}.md` }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); };
  show(h('h1', {}, c.verdict.say), ...c.verdict.against.map(t => h('p', {}, t)), h('p', {}, c.verdict.lasts), h('details', {}, h('summary', {}, 'Where they disagreed'), says(c.instincts)),
    c.money && h('p', {}, `It brings about ${c.money.month} a month and costs roughly ${c.money.cost} to build, so it is paid back after ${c.money.back}. `, h('span', { class: 'dim' }, `${c.money.how[0].toUpperCase()}${c.money.how.slice(1)}. Data, servers and models cost extra.`)),
    c.assumed.length > 0 && h('p', { class: 'dim' }, `I assumed: ${c.assumed.map(a => a.way.toLowerCase()).join(', ')}.`),
    h('ol', { class: 'plan' }, c.steps.map(s => h('li', { 'data-who': 'person' }, h('b', {}, `${s.who}: ${s.part}`), h('span', {}, `About ${s.hours} hours${s.after.length ? `, after ${s.after.join(' and ')}` : ''}. ${s.done[0] ? `Done when: ${s.done[0][0].toLowerCase()}${s.done[0].slice(1)}` : ''}${s.done.length > 1 ? ` And ${s.done.length - 1} more.` : ''}`)))),
    h('div', { class: 'ends' }, button('Save the plan', file, 'main'), button('Copy it for a coding AI', oops(async () => { await navigator.clipboard.writeText(c.brief); toast('Copied. It holds every test that has to pass.'); }), ''))); told(c.verdict.say);
}
// What anybody asks a colleague first. It needs no model.
function small(text, r) { const q = text.toLowerCase().trim().replace(/[.!?]+$/, ''); return /^(hi|hello|hey|good (morning|afternoon|evening)|what'?s (up|new|going on)|how is it going|how are things)( there| \w+)?$/.test(q) ? r.hello : /^(who are you|what (do|can) you do|what do you know|how can you help( me)?)$/.test(q) ? `I am ${office.one}. Here I look after ${r.name}. I know ${r.good[0].toLowerCase()}${r.good.slice(1)}. ${r.never}` : null; }
// Everybody talks to one, and to nobody else. Whoever was asked behind it stands in one quiet line, which leads to where the answer lies.
const at_ = () => office.room || talk.with;
function credit(root, ids, drawer) {
  const all = ids.map(roomOf).filter(Boolean); talk.room = all.length === 1 ? all[0].id : null; if (all[0]?.guest) talk.lean = [all[0].id]; root?.querySelector('.by')?.remove(); if (!all.length || !root) return;
  root.insertBefore(h('p', { class: 'dim by' }, `${office.one} asked `, all.flatMap((r, i) => [i ? i === all.length - 1 ? ' and ' : ', ' : '', r.guest ? r.name : h('button', { type: 'button', class: 'plain', onclick: () => walk(r.id, drawer) }, r.name)])), root.lastChild);
}
async function escort(text, root) {
  const to = await api('/api/desk/office', { do: 'where', text, room: at_() }).catch(() => null), ids = to?.room ? [to.room] : to?.also || []; credit(root, ids, to?.drawer); if (ids.length > 1) talk.room = `team:${ids.join(',')}`;
}
// Somebody gets their own Mello. The link is shown once, and works once.
function theirOwn(act) {
  const ends = h('div', { class: 'ends' }, button(act.label, oops(async () => {
    const r = await api(act.path, act.body); if (!r.link) return ends.replaceWith(h('p', {}, r.say)); ends.replaceWith(h('p', {}, `${r.name.split(' ')[0]} can come in with this link. It works once, on this computer, for 15 minutes. After that they type their name at 127.0.0.1:${new URL(r.link).port}, and you let them in.`), h('div', { class: 'ends' }, button('Copy the link', oops(async () => { await navigator.clipboard.writeText(r.link); toast('Copied.'); }), 'main'), h('a', { href: r.link, target: '_blank', rel: 'noopener' }, 'Open it here')));
  }), 'main')); return ends;
}
// Somebody stands at the door. Both see the same number, so that nobody comes in under the name of another.
async function atDoor(id) {
  const act = more => api('/api/desk/people', { do: 'let', id, ...more }); let one = await act({}); const first = one.name.split(' ')[0]; toast(`${first} is at the door.`); const { show, told } = turn(`${one.name} is at the door`);
  const no = button('No', oops(async () => { await act({ yes: false }); show(h('p', {}, `${first} stays outside.`)); }), ''), form = (box, go, next) => h('form', { onsubmit: oops(async e => { e.preventDefault(); await go(box.value.trim()); }) }, box, h('div', { class: 'ends' }, h('button', { class: 'do main' }, next), no));
  const paint = () => {
    if (!one.ready) return show(h('h1', {}, `${first} is at the door. What do they do here?`), one.say && h('p', {}, `${one.say} ${one.more || ''}`), form(h('input', { 'aria-label': `What ${first} does here`, placeholder: 'Their work, such as accountant', maxLength: 60, autocomplete: 'off', required: true }), async role => { one = await act({ role }); paint(); }, 'Go on'));
    show(h('h1', {}, `${first} is at the door.`), h('p', {}, `${one.say} ${one.more}`), h('p', {}, 'Ask them for the number on their screen, and type it here.'), form(h('input', { 'aria-label': 'The number on their screen', placeholder: 'Their number', inputMode: 'numeric', maxLength: 8, autocomplete: 'off', required: true }), async number => { await act({ yes: true, role: one.role, number }); show(h('p', {}, `${first} is in. Their page opened by itself.`)); }, 'Let them in'));
  }; paint(); told(`${first} is at the door.`);
}
// What somebody of the staff said, with what they worked out below it, and what can be done with it.
function spoke(staff, text, show, told, root) {
  if (staff.mail) return mailHere(show, staff.mail, told); if (staff.specialist) return specialistHere(staff.specialist, show, told); if (staff.slack) return slackHere(show, told, staff.slack === 'leave');
  credit(root, [staff.room], staff.drawer); talk.before = staff.room === homeOf('person')?.id ? null : { ask: text, answer: staff.say }; show(h('h1', {}, staff.say), staff.more && h('p', {}, staff.more), staff.letter && h('pre', { class: 'letter' }, staff.letter), staff.id === 'instinct' ? h('details', {}, h('summary', {}, 'What I guessed, and what broke'), staff.rows.map(([guess, came]) => h('p', {}, guess, ' ', h('b', {}, came))), h('p', { class: 'dim' }, staff.how)) : staff.rows.length > 0 && h('table', { class: staff.id === 'craft' ? 'spoken' : wordy(staff.rows) }, h('tbody', {}, staff.rows.map(([k, ...v]) => h('tr', {}, h('td', {}, k), v.map(x => h('td', { class: 'num' }, x)))))), (staff.copy || staff.go || staff.change || staff.post || staff.paper || staff.next) && h('div', { class: 'ends' }, ...doing(staff, show, told), staff.copy && button(staff.press?.[0] || 'Copy it for your AI', oops(async () => { await navigator.clipboard.writeText(staff.copy); toast(staff.press?.[1] || 'Copied, with a check for each step.'); }), staff.post ? '' : 'main'), staff.go && button(staff.go[1], () => launch(staff.go[0]), staff.copy ? '' : 'main')), staff.project && h('div', { class: 'ends' }, button(staff.project, oops(async () => { const r = await api('/api/desk/office', { do: 'project', text }); toast(`${many(r.files, 'file')} in ${r.folder}.${r.papers ? ` ${many(r.papers, 'paper')} of yours ${r.papers === 1 ? 'is' : 'are'} among them, so mind where it goes.` : ''}${r.kept.length ? ` ${r.kept.join(', ')} stayed as you changed it.` : ''}`); }), 'main')), staff.id === 'service' && staff.act && serviceHere(staff.act, show), staff.erp !== undefined && h('div', { class: 'ends' }, button('Enter them', () => erpHere(show, staff.erp), 'main')), staff.source && partsKeys(show), staff.id !== 'service' && staff.act && theirOwn(staff.act), staff.asks?.length > 0 && h('div', { class: 'ends' }, staff.asks.map(t => button(t, () => tell(t), ''))), staff.id !== 'instinct' && staff.how && h('p', { class: 'dim' }, staff.how)); text && touching(text, staff.say, root); return told(staff.say);
}
async function answerTo(a, text, show, told) {
  if (a.kind === 'known') return spoke(a, text, show, told, talk.turns.lastChild);
  if (a.kind === 'answer' || a.kind === 'agent') await escort(text, talk.turns.lastChild);
  if (a.kind === 'answer') { const r = await api('/api/desk/answer', { text: a.text }); talk.before = { ask: text, answer: a.say }; show(h('p', { class: 'said-only' }, a.say), replies(r, text)); touching(text, a.say, talk.turns.lastChild); return told(a.say); }
  if (a.kind === 'do') return proposed(a, show, told);
  if (a.kind === 'agent') return agentHere(a, text, show, told);
  if (a.kind === 'choose' || a.kind === 'more') {
    const words = a.question || a.say; talk.options = a.options || null; talk.before = { ask: text, answer: words };  // So that a yes is a yes to this.
    if (a.kind === 'more' && a.then?.kind === 'do') talk.into = { name: a.then.name, arguments: a.then.arguments, field: a.field };
    const open_ = a.options && !/(?:^|[.!?][”"']? )(?:do|does|did|is|are|should|shall|may|can|will)\b[^.!?]*\?$/i.test(words); if (a.options) under();
    show(open_ && h('p', { class: 'said-only' }, `${words.replace(/[?.:]\s*$/, '')}: ${anyOf(a.options.map(o => o.label))}?`), h('h1', {}, words), a.options && h('div', { class: 'ends' }, a.options.map(o => button(o.label, async () => { talk.options = null; try { await answerTo(o.then.kind === 'do' ? await api('/api/desk/say', { text: '1', context: { options: [{ label: '1', then: o.then }] } }) : o.then, text, show, told); } catch (e) { show(h('p', { class: 'bad' }, e.message)); } }, '')))); return told(words);
  }
  if (a.kind === 'ask') { show(h('p', {}, 'The Assistant looks at it.')); return launch('assistant', a.text || text); }
  if (a.kind === 'solve' && alone()) { const words = 'I don’t have that yet.'; show(h('h1', {}, words), h('div', { class: 'ends' }, button('Build something for it', () => solveFor(a.text || text), 'main'))); return told(`${words} Shall I build something for it?`); }  // It opens only after a yes.
  if (a.kind === 'solve' || a.kind === 'industry') { show(h('p', {}, a.kind === 'solve' ? 'This is worth building once, so that it runs by itself. The Builder has it.' : 'Where AI pays has it.')); return a.kind === 'solve' ? solveFor(a.text || text) : launch('industry', { text: a.text || text }); }
  if (a.kind === 'help' || a.kind === 'yes' || a.kind === 'no') return show(a.kind === 'help' && !a.say && h('p', { class: 'said-only' }, `I didn’t get that. You could ask me: ${tries()[0]}`), h('h1', {}, a.kind === 'help' ? a.say || 'I didn’t get that.' : 'There is nothing to decide right now.'), h('div', { class: 'ends' }, tries().map(t => button(t, () => tell(t), ''))));
  show(h('p', {}, a.kind === 'open' && APPS[a.app] ? `Opening ${APPS[a.app].name}.` : a.say || 'Done.')); return perform(a, text, false);
}
// A change is shown whole, and nothing happens before the yes.
function proposed(a, show, told) {
  if (!a.id) { show(h('h1', {}, a.say)); return told(a.say); }
  talk.pending = a.id; talk.argued = !!a.against; talk.decide = async (yes, show_ = show, told_ = told) => { talk.pending = null; const r = await api('/api/desk/confirm', { id: a.id, yes }); if (yes) { undoable = ways(r.all); await refresh(); } talk.before = null; show(h('p', {}, `${a.label}: ${yes ? 'yes' : 'no'}.`)); show_(h('h1', {}, yes ? r.done : 'Nothing was changed.'), yes && undoable.length > 0 && h('div', { class: 'ends' }, button('Undo', async () => { const last = undoable; undoable = []; await takeBack(last); show_(h('p', {}, 'Taken back.')); }, ''))); told_(yes ? r.done : 'Nothing was changed.'); };
  if (a.sure) return talk.decide(true);  // It was asked and answered just now, and it can be taken back.
  const tap = yes => async () => { try { await talk.decide(yes); } catch (e) { show(h('p', { class: 'bad' }, e.message)); } need.focus(); };
  show(h('p', { class: 'said-only' }, a.against ? `${a.against} ` : '', `${a.label}? ${a.details?.length ? `${a.details.length === 1 ? a.details[0][1] : a.details.map(([k, v]) => `${k}: ${v}`).join(', ')}`.replace(/[.]?$/, '. ') : ''}Yes or no?`), h('h1', {}, `${a.label}?`), a.against && h('p', {}, a.against), asked(a.touched, a.details), h('div', { class: 'ends' }, button(a.against ? 'Do it anyway' : 'Yes, do it', tap(true), a.against ? '' : 'main'), button('No', tap(false), a.against ? 'main' : ''))); told(`${a.against || ''} ${a.label}. Yes or no?`);
}
// The facts stand there at once. The agent reads them and what else it may, says what it thinks, and is gone.
async function agentHere(a, text, show, told) {
  const found = a.facts.map(f => { const sum = v => v == null ? '' : f.unit === 'money' ? money(v) : `${v.toLocaleString()} ${f.unit}`; return h('section', { class: 'found' }, h('p', {}, h('button', { class: 'plain', type: 'button', onclick: () => launch(f.window) }, f.label), h('span', { class: 'dim' }, `${f.of.toLocaleString()}${f.since ? ` since ${day(f.since)}` : ''}`)), h('table', {}, h('tbody', {}, f.most.map(([what, times, much]) => h('tr', {}, h('td', {}, what), h('td', { class: 'num' }, times ? times === 1 ? 'once' : `${times} times` : ''), h('td', { class: 'num' }, sum(much))))))); });
  // What stands out in the records is said at once. Reading more into it can take a model a while.
  const [top] = a.facts, most = top?.most[0], close = !a.about?.length, plain = close ? 'The records don’t answer that directly.' : most && most[1] > 1 && top.of > most[1] ? `${capital(most[0])}, ${most[1]} of ${top.of} times${top.since ? ` since ${day(top.since)}` : ''}.` : null;
  const near = a.near?.length > 0 && a.near.map((line, i) => h(i ? 'p' : 'h1', {}, line)), facts_ = near || found.length > 0 && [plain && h('h1', {}, plain), close && h('p', {}, 'This is what they hold that comes closest.'), h('div', { class: 'founds' }, found)], state = h('p', { class: 'dim' }), words = h('div', { class: 'verdict' }), limits = h('p'), basis = h('div'), acts = h('div', { class: 'ends' });
  if (a.stopped) return show(facts_, h('p', {}, 'All AI is stopped, so this is what the records say.'), h('div', { class: 'ends' }, button('Let AI work again', () => halt(false), '')));
  if (!a.models.length) {
    // The records come first. Then what a model would add, and which one suits this computer.
    const more = await api('/api/desk/advice').catch(() => null), load = async id => { try { await api('/api/desk/pulls', { name: id }); launch('connections', { at: 'here' }); } catch (e) { toast(e.message, true); } };
    return show(facts_ || h('h1', {}, 'The records don’t say.'), h('p', {}, near || found.length ? close ? 'A model could read it for you.' : 'That is what your records say. A model could read more into it.' : 'A model could read your documents and records for this.'), more && advised(more, load), h('div', { class: 'ends' }, button('Build something for it', () => solveFor(text), '')));
  }
  // At the front desk it reads all that this person may see, whoever is asked. Inside a department it reads that department's, and the gate holds it to that.
  const at = here() || roomOf(talk.room), team = !at && talk.room, inside = here(), reads = [...a.reads.filter(r => !inside || inside.reads?.includes(r.name)).map(r => r.label.toLowerCase()), a.documents.length && (!inside || inside.drawers.some(d => d.id === 'documents')) && 'your documents'].filter(Boolean); show(words, limits, state, basis, acts); state.textContent = 'Starting…'; sight.heard = 0;
  if (talk.run?.busy) await api('/api/desk/agents', { do: 'stop' });
  let run; for (let n = 0; ; n++) try { ({ run } = await api('/api/desk/agents', { do: 'spawn', text, before: talk.before, story: talk.story, whole: !here(), ...(at || team ? { room: at?.id || talk.room } : {}) })); break; } catch (e) { if (n > 20 || !/still working/.test(e.message)) throw e; await new Promise(r => setTimeout(r, 200)); }
  const mine = run.id, began = Date.now(), asked = () => { const who = run.heard || []; sight.heard = Math.min(4, who.length); return who.length && `Listening to ${list3(who)}`; }; clearInterval(talk.timer); let asking = false;
  const paint = () => {
    talk.run = run; const passed = Math.round((Date.now() - began) / 1000), open = !run.busy && OPEN_ENDS[run.end]; words.textContent = run.busy ? '' : run.answer || ''; words.classList.toggle('bad', !!run.failed); limits.textContent = [open, !run.busy && run.trade && !/^Your papers/.test(run.answer) && 'That is general knowledge of the trade, not from your records'].filter(Boolean).map(t => t.replace(/[.]?$/, '.')).join(' ');
    state.dataset.with = run.busy && asked() || ''; state.textContent = run.busy ? `${run.answer ? 'Writing' : run.queued ? 'Waiting until the model is free' : asked() || (reads.length ? `Reading ${list3(reads)}` : 'Thinking')}… ${passed > 3 ? `${passed} s. ` : ''}It can’t change anything.` : [`${run.model}, ${Math.round(run.took || passed)} s.`].join('. ');
    const key = run.busy ? 'busy' : 'done'; if (acts.dataset.key === key) return; acts.dataset.key = key;
    acts.replaceChildren(...run.busy ? [button('Stop', () => api('/api/desk/agents', { do: 'stop' }).catch(() => {}), '')] : [button('Build this for good', () => solveFor(text), ''), ...(run.failed ? [button('Ask the Assistant', () => launch('assistant', text), '')] : [])]);
    if (!run.busy) { clearInterval(talk.timer); basis.replaceChildren(...run.working && !run.failed ? [h('details', {}, h('summary', {}, 'How I worked it out'), h('p', {}, run.working))] : []); if (!run.failed) { talk.before = { ask: text, answer: run.answer.slice(0, 1500) }; told(run.answer); } }
  };
  paint(); talk.timer = setInterval(async () => { if (asking) return; asking = true; try { const got = (await api('/api/desk/agents', { do: 'run' })).run; if (!got || got.id !== mine) { clearInterval(talk.timer); state.textContent = 'Another agent took over. Ask again if you still need this.'; } else { const grew = got.answer !== run.answer; run = got; paint(); if (grew) words.scrollIntoView({ block: 'nearest' }); } } catch (e) { state.textContent = e.message; } finally { asking = false; } }, 400);
}
