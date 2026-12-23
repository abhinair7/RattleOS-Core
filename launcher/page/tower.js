'use strict';
/* All AI work at once, the way a control tower keeps its flights: a strip for each, in the bay where it stands. Running, waiting for you, done. */
const lasted = s => s == null ? '' : s < 60 ? `${Math.max(0, Math.round(s))} s` : s < 3600 ? `${Math.floor(s / 60)} min ${String(Math.floor(s % 60)).padStart(2, '0')}` : `${Math.floor(s / 3600)} h ${String(Math.floor(s % 3600 / 60)).padStart(2, '0')}`;
const clockAt = t => new Date(t * 1000).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });
const WHERE = { assistant: ['assistant'], agents: ['agents'], flows: ['flows'], tune: ['tune'], trials: ['compute', 'compare'], attack: ['shield'], change: ['assistant'] };
// What a person is asked to allow: everything that was asked for, and the records before and after. Nothing is left out or cut short.
const asked = (touched, details) => [details.length > 0 && facts(details), touched?.length > 0 && effect(touched)];
function atWork(w) {
  const head = h('h1', {}), text = h('p', {}), acts = h('div', { class: 'acts' }), bays = ['Running', 'Waiting for you', 'Done in the last 24 hours'].map(name => { const n = h('span', {}), slots = h('div', { class: 'slots', role: 'list', 'aria-label': name }); return { n, slots, root: h('section', { class: 'bay' }, h('h2', {}, name, n), slots) }; });
  const root = h('div', { class: 'rack' }, h('header', { 'aria-live': 'polite' }, head, text, acts), h('div', { class: 'bays' }, bays.map(b => b.root))); let seen = '', timer, now = { running: [], waiting: [], done: [] };
  const strip = (kind, by, title, ...more) => h('article', { class: `slip ${kind}`, role: 'listitem' }, h('div', { class: 'by' }, by), h('div', { class: 'of' }, h('b', { title }, title), more));
  const stop = r => oops(async () => { now = await api('/api/desk/work', { stop: r.kind }); draw(); })();
  const decide = (x, approve) => oops(async () => {
    if (x.kind === 'assistant') { S.assistant = await api('/api/desk/decide', { id: x.id, approve }); const card = S.assistant.cards.find(c => c.id === x.id); toast(approve ? card?.said || 'Done.' : 'Declined.', card?.state === 'failed'); }
    else { await api(`/api/desk/${x.kind}`, { do: 'decide', run: x.run, id: x.id, approve }); toast(approve ? 'Allowed. It goes on.' : 'Declined.'); }
    await refresh(); await look();
  })();
  const open = r => button('Open', () => launch(WHERE[r.kind][0], r.trace ? { id: r.trace } : WHERE[r.kind][1]), '');
  function draw() {
    const { running, waiting, done, stopped } = now, n = waiting.length, m = running.length;
    head.textContent = stopped ? 'All AI is stopped.' : n ? n === 1 ? `${waiting[0].who} waits for your yes.` : `${n} things wait for your yes.` : m ? m === 1 ? `${running[0].who} is at work.` : `${m} pieces of AI work are running.` : 'No AI is at work.';
    text.textContent = stopped ? 'Nothing can start until you turn it on again.' : n ? 'Each one shows what it would do to your records. Nothing happens until you decide.' : m ? 'You can stop any of them. What needs you will stand in the middle.' : done.length ? 'What was done today stands on the right. A change to your records can be taken back from there.' : 'Ask something, start an agent or run a workflow. Whatever it does, you see it here.';
    acts.replaceChildren(...stopped ? [button('Start AI again', async () => { await halt(false); look(); }, 'main')] : m || n ? [button('Stop all AI', async () => { await halt(true); look(); }, '')] : [button('Ask the assistant', () => launch('assistant'), 'main'), button('Start an agent', () => launch('agents'), ''), button('Run a workflow', () => launch('flows'), '')]);
    const put = (bay, list, make) => { bay.n.textContent = list.length ? list.length.toLocaleString() : ''; const y = bay.slots.scrollTop; bay.slots.replaceChildren(...list.map(make)); bay.slots.scrollTop = y; };
    put(bays[0], running, r => strip('', [h('b', {}, r.who), h('span', { class: 'lasted', 'data-began': r.began || '' }, r.began ? lasted(Date.now() / 1000 - r.began) : '')], r.what, h('small', {}, [r.now, r.model].filter(Boolean).join('. ')), h('div', { class: 'ends' }, button('Stop', () => stop(r), ''), open(r))));
    put(bays[1], waiting, x => strip('needs', [h('b', {}, x.who), h('span', {}, x.since ? clockAt(x.since) : '')], `${x.what}?`, x.for && h('small', {}, `For: ${x.for}`), asked(x.touched, x.details), x.final && h('small', {}, x.final), h('div', { class: 'ends' }, button(x.deed === 'send' ? 'Allow this once' : 'Yes, do it', () => decide(x, true), 'main'), button('No', () => decide(x, false), ''))));
    put(bays[2], done, d => strip(['failed', 'cut'].includes(d.state) ? 'went' : '', [h('b', {}, d.who), h('span', {}, clockAt(d.at))], d.what, d.touched?.length ? h('details', {}, h('summary', {}, 'What it changed'), effect(d.touched)) : null, h('small', {}, [{ failed: 'Failed', stopped: 'Stopped', cut: 'Cut off when RattleOS closed. Look at what it did before you start it again' }[d.state], d.seconds != null && lasted(d.seconds), d.model, d.cost && `$${d.cost.toFixed(d.cost < .1 ? 4 : 2)}`].filter(Boolean).join(', ')), h('div', { class: 'ends' }, d.back && button('Take back', () => takeBack([d.change]), ''), d.kind !== 'change' && (d.trace ? button('See each step', () => launch('traces', { id: d.trace }), '') : open(d)))));
  }
  async function look() {
    clearTimeout(timer); if (!root.isConnected) return; try { now = await api('/api/desk/work'); } catch (e) { return toast(e.message, true); }
    const same = JSON.stringify(now); if (same !== seen && !root.querySelector('.slip details[open]')) { seen = same; draw(); } for (const s of root.querySelectorAll('.lasted')) if (s.dataset.began) s.textContent = lasted(Date.now() / 1000 - s.dataset.began); if (now.running.length || now.waiting.length) timer = setTimeout(look, 1000);
  }
  w.closed = () => clearTimeout(timer);
  return { show: root, update: () => look() };
}
