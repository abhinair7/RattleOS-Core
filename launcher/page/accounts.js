'use strict';
/* Accounts. Each one signs in on its maker's own page, and RattleOS never sees the password. */
const PLACES = [['AI', [['ChatGPT', 'https://chatgpt.com'], ['Codex', 'https://chatgpt.com/codex'], ['Gemini', 'https://gemini.google.com']]], ['Email and calendar', [['Gmail', 'https://mail.google.com'], ['Outlook', 'https://outlook.office.com/mail/'], ['Google Calendar', 'https://calendar.google.com']]], ['Work', [['Microsoft Teams', 'https://teams.microsoft.com'], ['Slack', 'https://app.slack.com'], ['Google Drive', 'https://drive.google.com'], ['SharePoint', 'https://www.office.com/launch/sharepoint'], ['SAP', 'https://www.sap.com'], ['Odoo', 'https://www.odoo.com/web/login']]]];
const visit = url => window.open(url, '_blank', 'noopener,noreferrer');
const own = () => { try { return JSON.parse(localStorage.getItem('links')) || []; } catch { return []; } };
function accounts(w) {
  const body = h('div', { class: 'question object small' }); let signed = {};
  const card = (name, note, go) => h('button', { class: 'service', onclick: go }, logo(name), h('span', {}, h('b', {}, name), note));
  const tool = (id, name) => card(name, { in: mark('ok', 'Signed in'), out: mark('warn', 'Sign in'), missing: h('small', {}, 'Not installed') }[signed[id]] || h('small', {}, 'Checking…'), async () => { if (signed[id] === 'missing') return visit(id === 'claude' ? 'https://claude.com/product/claude-code' : 'https://cli.github.com'); if (signed[id] === 'in') return visit(id === 'claude' ? 'https://claude.ai' : 'https://github.com'); try { await api('/api/desk/signin', { id }); toast('Finish signing in there, then come back here.'); } catch (e) { toast(e.message, true); } });
  const site = ([name, url]) => card(name, null, () => visit(url));
  const add = () => sheet(w, 'Add an account', [['name', 'Name', { required: true, maxLength: 40 }], ['url', 'Address', { required: true, type: 'url', placeholder: 'https://', pattern: 'https://.+' }]], async v => { if (!/^https:\/\//.test(v.url)) throw Error('Use an address that starts with https://'); localStorage.setItem('links', JSON.stringify([...own(), [v.name, v.url]])); paint(); }, 'Add');
  function paint() {
    const y = body.scrollTop, there = [['claude', 'Claude'], ['github', 'GitHub']].filter(([id]) => signed[id] === 'in').map(x => x[1]), column = (title, ...inside) => h('section', {}, h('h2', {}, title), inside);
    body.replaceChildren(h('img', { class: 'backdrop', src: '/art/objects/keys.webp', alt: '', draggable: false }), h('header', {}, h('h1', {}, there.length ? `Signed in to ${list3(there)}.` : 'Sign in to what you already use.'), h('p', {}, 'Every name opens its maker’s own page, so Mellobell never sees a password.')),
      h('div', { class: 'services' }, ...PLACES.map(([group, sites], i) => column(group, i ? null : [tool('claude', 'Claude'), tool('github', 'GitHub')], sites.map(site))), column('Yours', own().map(site), h('button', { class: 'service', onclick: add }, h('b', {}, 'Add another'), h('small', {}, 'Any https address')))));
    body.scrollTop = y;
  }
  const look = async () => { try { signed = await api('/api/desk/accounts'); } catch { signed = { claude: 'out', github: 'out' }; } paint(); }; addEventListener('focus', look); w.closed = () => removeEventListener('focus', look);
  paint(); look(); return { show: body };
}
