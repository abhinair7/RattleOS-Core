'use strict';
/* Where a database lives: a file on this computer, or a PostgreSQL server. Moving copies it, compares every value, and waits for a yes. */
const serverSheet = (w, title, text, start, go) => sheet(w, title, [['host', 'Computer that runs PostgreSQL', { required: true, value: start?.host || '127.0.0.1' }], ['port', 'Port', { inputMode: 'numeric', value: start?.port || 5432 }],
  ['database', 'Database on the server', { required: true, value: start?.database || '' }], ['user', 'User', { required: true, value: start?.user || '' }], ['password', 'Password', { type: 'password' }],
  ['authority', 'Certificate file of your company’s authority', { placeholder: 'Only if it signs its own certificates' }]],
  async ({ password, ...server }) => go(await askBase('sign in', { server, password })), text, { show: [h('p', {}, 'The password goes into the keychain. A server on another computer is reached encrypted or not at all.')] });

const fromServer = (w, done) => serverSheet(w, 'Open a database from a server', 'Look', null, async found => {
  if (!found.held.length) throw new Error(found.others ? `${many(found.others, 'database')} there ${found.others === 1 ? 'belongs' : 'belong'} to another user of the server. Sign in as that user.` : 'Mellobell has no database on this server yet. Move one there first.');
  const names = found.held.map(b => `${b.name} (${b.schema})`);
  setTimeout(() => sheet(w, 'Which one?', [['name', 'Database', { choices: names }]], async v => done((await askBase('attach', { server: { ...found.server, schema: found.held[names.indexOf(v.name)].schema } })).id), 'Open'));
});

/* What was compared, and the question that follows */
function compared(said, there, notes, yes, no) {
  const lines = [...said.tables.map(t => [t.name, t]), ['Change log', said.log]], odd = said.tables.flatMap(t => t.odd.map(o => `${t.name}, row ${o.id}: ${o.missing ? 'missing in the copy' : o.extra ? 'only in the copy' : `${o.column} is ${JSON.stringify(o.is)} and not ${JSON.stringify(o.was)}`}.`));
  return h('div', { class: 'lean' }, h('h1', {}, said.fine ? 'The copy is the same' : 'The copy is not the same'),
    h('p', {}, said.fine ? `Every row was read back from ${there} and compared, value by value. Nothing has moved yet.` : 'Nothing has moved. These values differ:'), odd.map(o => h('p', { class: 'bad' }, o)),
    grid([['Table', l => l[0], 'main'], ['Original', l => l[1].rows.toLocaleString(), 'num'], ['Copy', l => l[1].there.toLocaleString(), 'num'], ['The same', l => l[1].same.toLocaleString(), 'num']], lines),
    said.fine && h('p', {}, 'With your yes, changes made in the meantime are copied too, and all of it is compared once more.'), notes.map(n => h('p', { class: 'warn' }, n)),
    h('div', { class: 'ends', style: 'justify-content:start' }, said.fine && button(yes[0], yes[1], 'main'), button(no[0], no[1], '')));
}

const speeds = {};
function whereabouts(w, id, ask, done) {
  const box = h('div', { class: 'body' });
  const wait = text => box.replaceChildren(h('div', { class: 'lean' }, h('h1', {}, text), h('p', {}, 'People can go on working.')));
  const step = (text, go) => async () => { wait(text); try { await go(); } catch (e) { toast(e.message, true); await draw(); } };
  async function draw() {
    let at; try { at = await ask('where'); } catch (e) { return box.replaceChildren(h('div', { class: 'lean' }, h('h1', {}, 'It can’t be reached'), h('p', { class: 'bad' }, e.message))); }
    box.replaceChildren(at.server ? away(at) : here(at)); if (!at.server && !speeds[id]) { speeds[id] = (await ask('speed')).each_second; box.replaceChildren(here(at)); }
  }
  function here(at) {
    const each = speeds[id], busy = at.busiest?.changes || 0, tight = each && busy / 60 > each / 4;
    const send = () => serverSheet(w, 'Move to PostgreSQL', 'Copy and compare', null, found => { step('Copying and comparing', async () => { const said = await ask('copy', { server: found.server });
      box.replaceChildren(compared(said, said.server.host, found.notes, ['Use PostgreSQL from now on', step('Moving', async () => { await ask('move', { server: said.server }); await done(); toast('Moved. The old rows are still in the file here.'); })], ['Leave it here', draw])); })(); });
    return h('div', { class: 'lean' }, h('h1', {}, 'On this computer'), h('p', {}, each ? `Changes are saved one after the other, about ${Math.round(each).toLocaleString()} a second on this disk. The busiest minute so far had ${busy.toLocaleString()}. ${tight ? 'That is getting close, and a PostgreSQL server takes more at once.' : 'Speed is no reason to move yet. Do it if people on other computers should write to this database too.'}` : 'Measuring how fast this disk saves changes.'),
      h('div', { class: 'ends', style: 'justify-content:start' }, button('Move to PostgreSQL', send, 'main')));
  }
  function away(at) {
    const near = ['localhost', '127.0.0.1', '::1'].includes(at.server.host) || at.server.host.startsWith('/');
    const back = step('Copying and comparing', async () => { const said = await ask('copy back'); box.replaceChildren(compared(said, 'the new file', [], ['Use this computer from now on', step('Moving', async () => { await ask('move back'); await done(); toast('It lives on this computer again.'); })], ['Leave it on the server', draw])); });
    return h('div', { class: 'lean' }, h('h1', {}, near ? 'On a server on this computer' : `On ${at.server.host}`), h('p', {}, `In the database ${at.server.database} of a PostgreSQL server, as ${at.server.user}.${near ? '' : ' To use it on another computer, open Databases there, then New database, then Open one from a server.'}`),
      at.old > 0 && [h('p', {}, `${many(at.old, 'row')} from before the move ${at.old === 1 ? 'is' : 'are'} still in the file here.`), h('div', {}, button('Remove the old rows', () => sheet(w, `Remove ${many(at.old, 'old row')} from this computer?`, [], async () => { await ask('forget'); draw(); toast('Removed. The backups from before still have them.'); }, 'Remove'), ''))],
      h('div', { class: 'ends', style: 'justify-content:start' }, button('Move back to this computer', back, '')));
  }
  draw(); return box;
}
