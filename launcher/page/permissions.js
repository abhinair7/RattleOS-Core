'use strict';
/* What AI may do here: by itself, with which models, and what may leave this computer. Every switch is one rule, and every change to one is in the log. */
function permissions(w) {
  const past = h('div', { class: 'past' }), GROUPS = [['Look things up', false], ['Change your records', true]];
  // No app's own rule gets past these three. A lit switch lets it.
  const OUT = [['leaves', 'Send something elsewhere', 'To a model on another computer, a connection or a web page'], ['customer', 'Show customers elsewhere', 'To a model on another computer, with their orders and invoices'], ['supplier', 'Show suppliers elsewhere', 'To a model on another computer, with prices, purchases and deliveries']];
  let b;
  const at = standing(w, { label: 'A switchboard. Each switch is one thing an AI may do.', view: [[-7.6, .2, 0], [-13, 6.6, 55], { floor: -30, reach: 22, near: 14, far: 96, fov: 30, lamps: [2.3, .3, .4, .4], room: .95, panels: [[12, 5, 2, 9, 8, 1.3]] }], aside: [[11, -.2, 0], [7, 6, 66]], build: async show => {
    const { panel } = await import('/three/panel.js'), m = panel(show, GROUPS.map(([title, changes]) => ({ title, items: S.permissions.filter(p => p.changes === changes).map(p => ({ id: p.name, label: p.label, about: p.about })) })), { title: 'Off this computer', items: OUT.map(([id, label, about]) => ({ id, label, about })) });
    show.onpick = hit => { if (hit.id === 'stop') return halt(!S.assistant.stopped); if (!b) return; if (hit.id === 'leaves') return bound({ sealed: !b.sealed }); if (OUT.some(([id]) => id === hit.id)) return keep(hit.id, b.kept[hit.id] !== 'all'); const p = S.permissions.find(x => x.name === hit.id); set(p.name, !p.allowed); }; setTimeout(() => lay(m), calm ? 0 : 350); return m; } });
  const lay = m => { if (!m) return; const live = !S.assistant.stopped; for (const p of S.permissions) m.set(p.name, p.allowed, live); if (b) for (const [id] of OUT) m.set(id, !b.sealed && (id === 'leaves' || b.kept[id] !== 'all'), live); m.stop(S.assistant.stopped); };
  async function set(name, on) { try { S.permissions = await api('/api/desk/allow', { tools: S.permissions.filter(p => p.name === name ? on : p.allowed).map(p => p.name) }); } catch (e) { toast(e.message, true); } update(); }
  async function bound(body) { try { b = await api('/api/desk/bounds', body); await refresh(); } catch (e) { toast(e.message, true); } draw(); }
  const keep = async (every, stays) => { await act('keep_here', { every, stays }); update(); };
  const flip = (on, name, note, go, said, long) => h('label', { class: `perm ${long ? 'long' : ''}` }, h('input', { type: 'checkbox', class: 'switch', checked: on, onchange: e => go(e.target.checked) }), h('span', {}, h('b', {}, name), h('small', {}, note)), said || '');
  const row = p => flip(p.allowed, p.label, p.about, on => set(p.name, on), p.allowed ? mark('ok', 'Allowed') : mark('dim', p.changes ? 'Asks you first' : 'Blocked'));
  const list = () => [h('p', {}, 'The Rattle kernel decides about every call, and the words on the right are its answers. People who use this desktop aren’t limited by it.'), ...GROUPS.flatMap(([title, c]) => [h('h3', { class: 'part' }, title), ...S.permissions.filter(p => p.changes === c).map(row)])];
  // Where something can go at this moment, by name.
  const ways = () => { const models = b.models.filter(m => m.remote && !m.why), links = b.elsewhere.filter(c => c.apps.length); if (b.sealed) return h('p', {}, 'Nowhere. The kernel refuses each try, for every app.'); if (!models.length && !links.length) return h('p', {}, 'Nowhere yet. No model elsewhere is set up, and no app uses a connection to another computer.');
    return [...models.map(m => h('div', { class: 'todo' }, h('div', {}, m.label, h('small', {}, home(m))), button('Turn off', () => bound({ model: m.id, on: false }), ''))), ...links.map(c => h('div', { class: 'todo' }, h('div', {}, c.name, h('small', {}, `A connection for ${anyOf(c.apps.map(nameOf))}`)), button('Open', () => launch('connections', { at: c.id }), '')))]; };
  const home = m => m.place === 'here' ? 'On this computer' : m.place === 'cloud' ? 'At Anthropic' : m.place === 'server' ? 'On your own server' : 'Not here any more';
  const leaves = () => [
    flip(b.sealed, 'Nothing leaves', 'No AI asks a model elsewhere, uses a connection to another computer or opens a web page. What you do yourself goes on, such as a download or a copy to another place. So does a program that you start outside Mellobell.', on => bound({ sealed: on }), mark(b.sealed ? 'ok' : 'dim', b.sealed ? 'On' : 'Off'), true),
    flip(b.kept.customer === 'all', 'All customers stay', 'With their orders and invoices, also customers that are still to come. To a model elsewhere they don’t exist.', on => keep('customer', on), mark(b.kept.customer === 'none' ? 'dim' : 'ok', { all: 'On', some: 'Only some', none: 'Off' }[b.kept.customer]), true),
    flip(b.kept.supplier === 'all', 'All suppliers stay', 'With prices, purchases and deliveries, also suppliers that are still to come.', on => keep('supplier', on), mark(b.kept.supplier === 'none' ? 'dim' : 'ok', { all: 'On', some: 'Only some', none: 'Off' }[b.kept.supplier]), true),
    part('Where something can go now', '', ways()),
    part('What a model elsewhere gets', 'Once you agree', h('ul', { class: 'plainly' }, ['Your question, and what was said before it.', 'The window that you show it.', 'The records that it looks up, without the ones that stay here.', 'Parts of documents that you released.'].map(x => h('li', {}, x)))),
    part('What Anthropic keeps', 'By its own page, read on December 24, 2026', h('p', {}, 'It keeps what is sent for 30 days. With a personal account that allows training, for 5 years. Keeping nothing is something that a company agrees on with Anthropic. ', h('a', { href: 'https://code.claude.com/docs/en/data-usage', target: '_blank', rel: 'noreferrer noopener' }, 'Their page')))];
  const models = () => [h('p', {}, 'A model that is off can’t be picked by any app, and what it was doing stops.'),
    ...b.models.map(m => flip(m.on, m.label, home(m), on => bound({ model: m.id, on }), mark(m.why ? 'dim' : 'ok', !m.on ? 'Off' : m.why ? 'Nothing leaves' : 'May work'))),
    flip(!b.fresh, 'New models wait', 'A model that is added later does nothing until you let it in here.', on => bound({ fresh: !on }), mark(b.fresh ? 'dim' : 'ok', b.fresh ? 'Off' : 'On'), true)];
  // Calls and changed rules in one line of time, so that it shows what was allowed when something happened.
  const CALL = { done: ['ok', 'Allowed'], blocked: ['bad', 'Blocked'], failed: ['warn', 'Allowed, but failed'], unsure: ['warn', 'No answer came'] }, BY = { person: r => r.account, rattleos: () => 'Mellobell by itself', outside: () => 'Not through Mellobell', before: () => 'Before this log began' };
  async function history() {
    try {
      const [calls, rules] = await Promise.all([api('/api/desk/history'), api('/api/desk/rulings')]);
      const lines = [...calls.map(c => ({ at: c.when, what: c.label, who: c.app ? nameOf(c.app) : 'AI', said: mark(...CALL[c.outcome]) })), ...rules.map(r => ({ at: Date.parse(r.at), what: r.result, who: BY[r.by]?.(r) || '', said: r.by === 'outside' ? mark('bad', 'Rule changed elsewhere') : mark('', 'Rule') }))].sort((x, y) => y.at - x.at);
      past.replaceChildren(h('p', {}, 'What AI asked for with the kernel’s answer, and every change to these rules with the account of the computer that made it. '), ...lines.length ? [...lines.map(l => h('div', { class: 'todo tall' }, h('div', {}, l.what, h('small', {}, `${new Date(l.at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}${l.who ? `, ${l.who}` : ''}`)), l.said)), h('p', { class: 'acts next' }, button('Save as a file', () => save(`what-ai-did-${new Date().toISOString().slice(0, 10)}.json`, JSON.stringify({ made: new Date().toISOString(), calls, rules }, null, 1)), ''))] : [h('p', { class: 'dim' }, 'Nothing yet. AI hasn’t asked for anything, and every rule is as Mellobell comes.')]);
    } catch (e) { past.textContent = e.message; }
  }
  function draw() {
    if (!b) return; const on = S.permissions.filter(p => p.allowed), ask = S.permissions.filter(p => !p.allowed && p.changes), changes = on.filter(p => p.changes).length, may = b.models.filter(m => !m.why).length, out = b.models.some(m => m.remote && !m.why) || b.elsewhere.some(c => c.apps.length);
    if (S.assistant.stopped) at.say('All AI is stopped.', 'Every call is refused, also after a restart.', button('Let AI work again', () => halt(false), 'main'));
    else if (b.trouble) at.say('Look at these rules.', b.trouble, button('Which AI may work here', () => at.open('models'), 'main'));
    else at.say(on.length ? `AI may do ${many(on.length, 'thing')} by itself here.` : 'AI may do nothing by itself here.', `${b.sealed ? 'Nothing it does leaves this computer. ' : ''}${changes ? `${changes === 1 ? 'One of them changes' : `${changes} of them change`} your records.` : 'It can look, and changes nothing.'} ${ask.length ? `It asks you before the other ${ask.length}. ` : ''}Flip a switch to change that.`, button('Stop all AI', () => halt(true), ''));
    lay(at.model); at.chapters([['list', 'What it may do by itself', `${on.length} of ${S.permissions.length} allowed`, '', list], ['leaves', 'What may leave this computer', b.sealed ? 'Nothing' : out ? 'Only what you agree to' : 'Nothing yet', '', leaves], ['models', 'Which AI may work here', `${may} of ${b.models.length}`, '', models], ['past', 'What happened', 'Every call and every changed rule', '', () => { history(); return past; }]]);
  }
  async function update() { try { b = await api('/api/desk/bounds'); } catch (e) { return at.say('The rules can’t be read.', e.message); } draw(); }
  return { show: at.root, update, go: k => k?.at && (b ? at.open(k.at) : update().then(() => at.open(k.at))) };
}
