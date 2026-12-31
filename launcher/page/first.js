'use strict';
/* The first minutes: what is your work, a few sign-ins, one key. Each step can be left out, and none ends without a way on. */
const keyForm = (label, fields, go, more) => { const all = fields.map(([name, text, extra]) => h('label', {}, text, h('input', { name, required: true, autocomplete: 'off', spellcheck: false, ...extra }))), said = h('p', { class: 'bad', role: 'alert' });
  return h('form', { class: 'keys', onsubmit: async e => { e.preventDefault(); const b = e.target.querySelector('.do'), was = b.textContent; b.disabled = true; b.textContent = 'Trying it…'; said.textContent = ''; try { await go(Object.fromEntries(new FormData(e.target))); } catch (x) { said.textContent = x.message; } b.disabled = false; b.textContent = was; } }, more && h('p', { class: 'dim' }, more), ...all, said, h('div', { class: 'ends' }, h('button', { class: 'do main' }, label))); };
// The service's own page is open in the browser. This one waits for what comes of it, and says it.
async function signIn(id, say) {
  let now = (await api('/api/desk/services', { do: 'start', id })).now; for (; now.state === 'open' || now.state === 'look'; ({ now } = await api('/api/desk/services', {}))) { say(now.say, now.state === 'open' && button('Stop', () => api('/api/desk/services', { do: 'stop' }), '')); await new Promise(r => setTimeout(r, 700)); if (now.id !== id) return false; }
  say(now.say); return now.state === 'in';
}
function erpHere(show, kind, after) {
  api('/api/desk/erp', {}).then(d => {
    const pick = h('div', { class: 'ends' }), body = h('div'), one = k => { pick.replaceChildren(...d.kinds.map(x => button(x.name, () => one(x), x === k ? 'main' : ''))); body.replaceChildren(keyForm('Connect', [['address', 'Its address', { placeholder: k.example }], ['key', k.key, { type: 'password' }]], async v => {
      const got = await api('/api/desk/erp', { do: 'connect', kind: k.id, ...v }), found = Object.entries(got.found).map(([name, n]) => many(n, name.slice(0, -1)));
      show(h('h1', {}, found.length ? `I found ${list3(found)}.` : 'It let me in, but it shows me nothing yet.'), h('p', {}, 'Shall I take them into your records and look again every 15 minutes? I never write there.'), got.out.length > 0 && h('p', { class: 'dim' }, `${many(got.out.length, 'row')} would stay out, such as: ${got.out[0].why}`),
        h('div', { class: 'ends' }, button('Yes, take them in', oops(async () => { const r = await api('/api/desk/erp', { do: 'add' }); await refresh(); show(h('h1', {}, r.done || 'Everything was here already.')); after?.(); }), 'main'), button('No', oops(async () => { await api('/api/desk/erp', { do: 'forget' }); show(h('p', {}, 'Nothing was kept, and the key is gone.')); after?.(); }), '')));
    }, `${k.where} I keep the key in ${d.keeper || 'this computer'}, and send it to this address only.`)); }; one(d.kinds.find(k => k.id === kind) || d.kinds[0]); show(h('h1', {}, kind ? `Connect ${d.kinds.find(k => k.id === kind)?.name || 'your ERP'}` : 'Which one do you use?'), !kind && pick, body, h('p', { class: 'dim' }, 'Another one? Hand me its lists as Excel or CSV. ', h('button', { type: 'button', class: 'plain', onclick: chooseList }, 'Choose a file')));
  }).catch(e => show(h('p', { class: 'bad' }, e.message)));
}
const partsHere = (s, show, after) => show(h('h1', {}, `One key for ${s.name}`), keyForm('Connect', [['key', s.keys, { type: 'password' }]], async v => { await api('/api/desk/parts', { do: 'connect', source: s.id, ...v }); show(h('h1', {}, `I can look parts up at ${s.name} now.`), h('p', {}, 'Ask me about a part number, such as “Is there a replacement for MAX232CPE?”')); after?.(); }, s.where));
const serviceHere = (act, show) => h('div', { class: 'ends' }, button(act.label, oops(() => signIn(act.body.id, (words, stop) => show(h('h1', {}, words), stop && h('div', { class: 'ends' }, stop)))), 'main'));
const partsKeys = show => { const ends = h('div', { class: 'ends' }); api('/api/desk/parts', {}).then(d => ends.replaceChildren(...d.sources.filter(s => !s.in).map((s, i) => button(`Use ${s.name}`, () => partsHere(s, show), i ? '' : 'main')))).catch(() => {}); return ends; };
// Every company has somebody whom everybody asks. Mello asks them too, once for each thing.
const knower = () => { const name = h('input', { 'aria-label': 'Who does everybody ask?', placeholder: 'Their name', maxLength: 60, autocomplete: 'off' }), form = h('form', { class: 'keys', onsubmit: oops(async e => { e.preventDefault(); if (!name.value.trim()) return; const a = await api('/api/desk/office', { do: 'ask', text: `${name.value.trim()} knows everything` }); form.replaceWith(h('p', {}, a?.say || `I’ll ask ${name.value.trim()}.`)); }) }, h('label', {}, 'Who does everybody here ask when they are stuck?', name), h('div', { class: 'ends' }, h('button', { class: 'do' }, 'Ask them too'))); return form; };
async function firstDay(work, aloud_) {
  let d = await api('/api/desk/first', work ? { do: 'begin', work } : {}); const { show, told } = turn(work || d.work, aloud_);
  const again = async () => { d = await api('/api/desk/first', {}); paint(); }, later = () => setTimeout(again, 1600);
  const line = s => {
    const said = h('small'), act = h('span'), press = label => act.replaceChildren(button(label, oops(async () => {
      if (s.kind === 'erp') return erpHere(show, '', later); if (s.kind === 'parts') return partsHere(s, show, later); if (s.kind === 'mail') return mailHere(show, 'connect');
      await signIn(s.id, (words, stop) => { said.textContent = words; act.replaceChildren(...stop ? [stop] : []); }) ? await again() : press('Try again');
    }), '')); s.done ? act.append(h('small', { class: 'ok' }, 'Connected')) : press(s.kind === 'service' ? 'Sign in' : 'Connect'); return h('li', { title: s.about }, h('b', {}, s.name), said, act);
  };
  const paint = () => show(h('h1', {}, d.steps.length ? 'Connect what you use.' : 'Good. Then we begin with what you tell me.'),
    d.steps.length > 0 && h('ul', { class: 'uses' }, d.steps.map(line)), h('div', { class: 'ends' }, button(d.steps.some(s => s.done) ? 'That’s all' : 'Begin without them', finish, 'main')));
  const finish = oops(async () => { show(h('p', { class: 'dim' }, 'One moment. I’m trying myself first.')); const r = await api('/api/desk/first', { do: 'ready' }); await refresh(); await index(); show(h('h1', {}, r.say), h('p', {}, r.more), knower(), r.knows > 0 && h('div', { class: 'ends' }, button('What matters first?', () => settle(), 'main'))); told(r.say); });
  paint(); told('Connect what you use, and leave out the rest.');
}
// "Supply chain", said to an empty company, is the answer to what it was asked.
const isWork = text => document.body.dataset.blank === 'true' && text.length < 60 && !/[?\d]/.test(text) && text.trim().split(/\s+/).length < 8;
