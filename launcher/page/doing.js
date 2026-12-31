'use strict';
/* What Mello has ready is one yes away: a change that is written down, the email in the person's own mail program, a page as a PDF, or the next thing.
   And what somebody asked to be told arrives by itself, like a message from a colleague. */
const opened = p => { navigator.clipboard?.writeText(p.text).catch(() => {}); h('a', { href: `mailto:${encodeURIComponent(p.to).replace(/%40/g, '@')}?subject=${encodeURIComponent(p.subject)}&body=${encodeURIComponent(p.text.replace(/\n/g, '\r\n'))}` }).click(); };
function saved(paper) { const a = h('a', { href: URL.createObjectURL(new Blob([Uint8Array.from(atob(paper.pdf), c => c.charCodeAt(0))], { type: 'application/pdf' })), download: paper.name }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000); }
function doing(a, show, told) {
  const say = (words, ...more) => { show(h('h1', {}, words), ...more); told(words); }, posts = [a.post].flat().filter(Boolean);
  // One email after the other, since a mail program opens one at a time.
  const mail = (n, first = '') => { const p = posts[n], next = posts[n + 1]; opened(p); say(`${first}The email to ${p.who || p.to || 'them'} is open. Read it, and press Send there.`, next && h('p', {}, `The next one goes to ${next.who || next.to}.`), h('div', { class: 'ends' }, next && button('Open the next one', oops(() => mail(n + 1)), 'main'), undoable.length > 0 && first && button('Undo', back, ''))); };
  const back = oops(async () => { const last = undoable; undoable = []; await takeBack(last); say('Taken back.'); });
  if (a.change) return [button(a.change.label, oops(async () => { const r = await api('/api/desk/confirm', { id: a.change.id, yes: true }); undoable = ways(r.all); await refresh(); if (posts.length) return mail(0, `${a.change.done || r.done} `); say(a.change.done || r.done, h('div', { class: 'ends' }, undoable.length > 0 && button('Undo', back, ''))); }), 'main')];
  if (posts.length) return [button(a.label || 'Open the email', oops(() => mail(0)), 'main')];
  if (a.paper) return [button('Save it as a PDF', () => { saved(a.paper); say(`Saved as “${a.paper.name}”.`, h('p', {}, 'It’s with your downloads.')); }, 'main')];
  return a.next ? [button(a.label[0].toUpperCase() + a.label.slice(1), () => tell(a.next), 'main')] : [];
}
// Told once, and only when nobody is in the middle of something. Behind another window, the name of the tab says that something is there.
const NAME = document.title; document.addEventListener('visibilitychange', () => { if (!document.hidden) document.title = NAME; });
async function arrive() {
  if (!S.company || !alone() || need.value || talk.run?.busy || talk.pending || talk.crew || talk.options || hear.on || document.querySelector('.sheet')) return;
  const { told } = await api('/api/desk/office', { do: 'due', hidden: document.hidden }).catch(() => ({ told: [] })); if (!told.length) return;
  if (document.hidden) document.title = `${told.length} from Mello`;
  for (const one of told) { const { root, show, told: aloud } = turn('', !document.hidden && spoken.on && !!navigator.userActivation?.hasBeenActive); root.classList.add('by-itself'); spoke(one, '', show, aloud, root); }
}
// Mello in Slack: made there with one press, let in with one key, and tied to this person with one code.
function slackHere(show, told, leave) {
  const ask = body => api('/api/desk/slack', body);
  const paint = (d, first) => {
    if (leave && d.state === 'off') { show(h('h1', {}, 'I’m not in your Slack.')); return told('I’m not in your Slack.'); }
    if (d.state === 'off') { const steps =
      h('ol', { class: 'way' }, h('li', {}, h('a', { href: d.link, target: '_blank', rel: 'noreferrer' }, 'Create Mello in your Slack'), '. Everything is filled in: press Next, then Create.'), h('li', {}, 'Press Install to Workspace, then Allow.'), h('li', {}, 'Open OAuth & Permissions and copy the key that begins with xoxb-.')), form = keyForm('Connect', [['key', 'The key', { type: 'password', placeholder: 'xoxb-' }]], async v => paint(await ask({ do: 'connect', ...v })), `I keep the key in ${d.keeper || 'this computer'}. It lets me read only what is written to me.`);
      form.prepend(steps); show(h('h1', {}, 'I can be in your Slack too.'), h('p', {}, 'What you ask me there, and what I answer, goes through Slack. Everything else stays on this computer.'), form); return first && told('I can be in your Slack too.'); }
    if (d.state === 'on' || leave) { show(h('h1', {}, d.state === 'on' ? `I’m in your Slack, ${d.team}.` : `I’m waiting for the code from your Slack, ${d.team}.`), h('p', {}, d.trouble || leave && 'If I leave, the key is deleted here, and I answer only on this page.' || 'Write to me there as you do here. What you asked me to tell you comes there too, when this page isn’t open.'), h('div', { class: 'ends' }, button('Leave Slack', oops(async () => { await ask({ do: 'forget' }); show(h('h1', {}, 'I’ve left your Slack, and the key is deleted here.'), h('p', {}, 'You can remove Mello in Slack too, under Apps.')); }), leave ? 'main' : ''))); return told(`I’m in your Slack, ${d.team}.`); }
    show(h('h1', { class: d.code ? 'code' : '' }, d.code ? `Send me ${d.code} in Slack.` : 'That code has run out.'), h('p', {}, d.trouble || (d.code ? 'You find me there under Apps. The code tells me that it’s you, and I answer nobody else.' : '')), h('div', { class: 'ends' }, button(d.code ? 'Another code' : 'Make a new one', oops(async () => paint(await ask({ do: 'code' }))), d.code ? '' : 'main')));
    if (d.code) wait(d, d.code);
  };
  const wait = (d, code) => setTimeout(async () => { if (!document.querySelector('.code')) return; const now = await ask({}).catch(() => d); if (now.state !== 'wait' || now.code !== code) paint(now); else wait(now, code); }, 2000);
  ask({}).then(d => paint(d, true)).catch(e => show(h('p', { class: 'bad' }, e.message)));
}
