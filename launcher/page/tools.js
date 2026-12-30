'use strict';
/* Tools: what people already use at work. Each runs in their own terminal, with their own account, in the folder they choose. */
function tools(w) {
  const at = standing(w, { label: 'Tools' }), box = h('input', { type: 'search', placeholder: 'Find a tool', 'aria-label': 'Find a tool', oninput: () => { list.replaceChildren(rows(data.tools)); } }), list = h('div');
  const folder = h('input', { value: localStorage.getItem('folder') || '~', spellcheck: false, 'aria-label': 'Folder to run in', class: 'mono', style: 'width:220px', onchange: () => localStorage.setItem('folder', folder.value) });
  let data;
  const send = async (t, what, note) => { try { await api('/api/desk/toolbox', { id: t.id, ...what }); toast(note); } catch (e) { toast(e.message, true); } };
  const install = t => t.install
    ? sheet(w, `Install ${t.name}`, [], async () => { await api('/api/desk/toolbox', { id: t.id, do: 'install' }); toast('Installing in your terminal. Come back here when it’s done.'); }, 'Install', { show: [h('p', {}, 'This command runs in your terminal, where you can watch and stop it.'), h('pre', { class: 'code' }, t.install)] })
    : visit(t.page);
  const sign = t => send(t, { do: 'sign in' }, 'Finish signing in there, then come back here.');
  const run = (t, what) => send(t, { do: 'run', what, folder: folder.value }, `${t.name} opens in your terminal.`);
  const state = t => !t.installed ? h('span', { class: 'dim' }, 'Not installed') : !t.checked ? h('span', { class: 'dim' }, 'Checking…') : t.ready === null ? h('span', { class: 'dim' }, t.account ? 'Installed, sign-in unknown' : 'Installed') : mark(t.ready ? 'ok' : 'warn', t.words[t.ready ? 0 : 1]);
  const acts = t => !t.installed ? [button(t.install ? 'Install' : 'Get it', () => install(t))]
    : [t.account && !t.ready && button('Sign in', () => sign(t)), ...t.run.map(what => button(what, () => run(t, what)))];
  function rows(some) {
    const words = box.value.trim().toLowerCase(), all = some.filter(t => `${t.name} ${t.about} ${t.jobs.map(j => data.jobs[j]).join(' ')}`.toLowerCase().includes(words)).sort((a, b) => b.installed - a.installed);
    return all.length ? grid([['Tool', t => [t.name, h('small', {}, t.about)], 'main'], ['State', t => [state(t), t.version && h('small', {}, t.version)], 'state'], ['', acts, 'acts stay']], all, t => t.installed ? t.account && t.ready === false ? sign(t) : run(t, t.run[0]) : install(t)) : h('p', { class: 'none' }, 'No tool matches.');
  }
  const where = () => h('label', { class: 'at' }, 'Run in this folder', folder);
  function paint() {
    const here = data.tools.filter(t => t.installed), out = here.filter(t => t.account && t.ready === false);
    at.picture('/art/objects/case.webp');
    at.say(here.length ? `${many(here.length, 'tool')} ${here.length === 1 ? 'is' : 'are'} ready here.` : 'Bring your own tools.', `${here.length ? `${list3([...here.slice(0, 4).map(t => t.name), here.length > 4 && `${here.length - 4} more`].filter(Boolean))}. ` : ''}They run as you, with your own account. Mellobell never sees a password, and the Rattle gate doesn’t check what they do.`, out[0] && button(`Sign in to ${out[0].name}`, () => sign(out[0]), 'main'), button('Find a tool', () => { box.value = ''; at.open('all'); box.focus(); }, out[0] ? '' : 'main'));
    at.chapters([['here', 'Ready to use', here.length ? String(here.length) : 'None yet', '', () => [where(), here.length ? rows(here) : h('p', { class: 'none' }, 'Nothing is installed yet.')]], ...Object.entries(data.jobs).map(([id, name]) => { const of = data.tools.filter(t => t.jobs.includes(id)); return [id, name, `${of.filter(t => t.installed).length} of ${of.length}`, '', () => [where(), rows(of)]]; }), ['all', 'All tools', String(data.tools.length), '', () => { list.replaceChildren(rows(data.tools)); return [box, where(), list]; }]]);
  }
  const look = async () => { try { data = await api('/api/desk/toolbox'); box.value = ''; paint(); data = await api('/api/desk/toolbox', { do: 'look' }); if (at.at !== 'all') paint(); else list.replaceChildren(rows(data.tools)); } catch (e) { at.say('The list of tools didn’t load.', e.message, button('Try again', look, 'main')); } };
  addEventListener('focus', look); w.closed = () => removeEventListener('focus', look);
  at.picture('/art/objects/case.webp'); at.say('Looking for your tools…', ''); look();
  return { show: at.root };
}
