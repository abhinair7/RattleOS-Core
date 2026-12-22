'use strict';
/* Tools: what people already use at work. Each runs in their own terminal, with their own account, in the folder they choose. */
function tools(w) {
  const body = h('div', { class: 'body' }), box = h('input', { type: 'search', placeholder: 'Find a tool', 'aria-label': 'Find a tool', oninput: paint });
  const folder = h('input', { value: localStorage.getItem('folder') || '~', spellcheck: false, 'aria-label': 'Folder to run in', class: 'mono', style: 'width:220px', onchange: () => localStorage.setItem('folder', folder.value) });
  let data, job = localStorage.getItem('job') || '';
  const send = async (t, what, note) => { try { await api('/api/desk/toolbox', { id: t.id, ...what }); toast(note); } catch (e) { toast(e.message, true); } };
  const install = t => t.install
    ? sheet(w, `Install ${t.name}`, [], async () => { await api('/api/desk/toolbox', { id: t.id, do: 'install' }); toast('Installing in your terminal. Come back here when it’s done.'); }, 'Install', { show: [h('p', {}, 'This command runs in your terminal, where you can watch and stop it.'), h('pre', { class: 'code' }, t.install)] })
    : visit(t.page);
  const sign = t => send(t, { do: 'sign in' }, 'Finish signing in there, then come back here.');
  const run = (t, what) => send(t, { do: 'run', what, folder: folder.value }, `${t.name} opens in your terminal.`);
  const state = t => !t.installed ? h('span', { class: 'dim' }, 'Not installed') : !t.checked ? h('span', { class: 'dim' }, 'Checking…') : t.ready === null ? h('span', { class: 'dim' }, t.account ? 'Installed, sign-in unknown' : 'Installed') : mark(t.ready ? 'ok' : 'warn', t.words[t.ready ? 0 : 1]);
  const acts = t => !t.installed ? [button(t.install ? 'Install' : 'Get it', () => install(t))]
    : [t.account && !t.ready && button('Sign in', () => sign(t)), ...t.run.map(what => button(what, () => run(t, what)))];
  function paint() {
    if (!data) return; const words = box.value.trim().toLowerCase();
    const all = data.tools.filter(t => (words || !job || t.jobs.includes(job)) && `${t.name} ${t.about} ${t.jobs.map(j => data.jobs[j]).join(' ')}`.toLowerCase().includes(words)).sort((a, b) => b.installed - a.installed);
    tabs.replaceChildren(...[['', 'All'], ...Object.entries(data.jobs)].map(([id, name]) => h('button', { 'aria-pressed': String(!words && id === job), onclick: () => { job = id; localStorage.setItem('job', id); box.value = ''; paint(); } }, name)));
    body.replaceChildren(all.length ? grid([['Tool', t => [t.name, h('small', {}, t.about)], 'main'], ['State', state, 'state'], ['Version', t => t.version || '', 'mono hide'], ['', acts, 'acts stay']], all, t => t.installed ? t.account && t.ready === false ? sign(t) : run(t, t.run[0]) : install(t)) : h('p', { class: 'none' }, 'No tool matches.'),
      h('p', { class: 'intro' }, 'These run as you, with your own account. RattleOS never sees a password, and the Rattle gate doesn’t check what they do. For an agent that it does check, use ', h('button', { class: 'link', onclick: () => launch('setup') }, 'Set up an agent'), '.'));
  }
  const tabs = h('div', { class: 'pick jobs', role: 'group', 'aria-label': 'Kind of work' });
  const look = async () => { try { data = await api('/api/desk/toolbox'); paint(); data = await api('/api/desk/toolbox', { do: 'look' }); paint(); } catch (e) { body.replaceChildren(h('p', { class: 'none bad' }, e.message)); } };
  addEventListener('focus', look); w.closed = () => removeEventListener('focus', look);
  body.append(h('p', { class: 'none' }, 'Looking for your tools…')); look();
  return { show: [h('div', { class: 'tools' }, tabs, h('span', { class: 'gap' }), h('label', { class: 'at' }, 'Run in', folder), box), body] };
}
