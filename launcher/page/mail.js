'use strict';
/* Email, one at a time and the most important first. What goes out is what stands in the field, and only after Send. */
async function mailHere(show, what, told = () => {}) {
  const get = (does, more) => api('/api/desk/mail', { do: does, ...more }), ends = (...x) => h('div', { class: 'ends' }, ...x); let d = await get('view'), at = 0;
  const step = go => oops(async () => { try { await go(); } catch (e) { d = await get('view').catch(() => d); throw e; } });
  const enter = async client => {
    d = await get('start', client ? { client } : {});
    for (; d.now && ['open', 'look'].includes(d.now.state); d = await get('view')) { show(h('h1', {}, d.now.say), d.now.state === 'open' && ends(button('Stop', () => get('stop'), ''))); await new Promise(r => setTimeout(r, 700)); }
    if (d.now?.state !== 'in') return show(h('h1', {}, d.now?.say || 'Nobody signed in.'), ends(button('Try again', step(() => enter(client)), 'main')));
    index(); one();
  };
  // Without a sign-in it still reads what somebody hands it.
  const paste = () => { const field = h('textarea', { rows: 8, 'aria-label': 'The email', placeholder: 'Paste an email here' }); show(h('h1', {}, 'Which email is it?'), h('div', { class: 'post' }, field), ends(button('Read it', step(async () => { d = await get('read', { text: field.value }); at = d.letters.findIndex(l => l.id.startsWith('pasted:')); one(); }), 'main'))); field.focus(); };
  const ask = () => show(h('h1', {}, 'Outlook doesn’t know me yet.'), h('p', {}, 'If your company has registered me at Microsoft, give me the application ID. Or paste an email, and I’ll tell you what it needs.'),
    keyForm('Sign in', [['client', 'Application ID', { placeholder: '1b2c3d4e-0000-0000-0000-123456789abc' }]], v => enter(v.client.trim())), ends(button('Paste an email', paste, '')));
  const one = () => {
    const l = d.letters[at], left = d.letters.length - at - 1; if (!l) { told('No email needs you.'); return show(h('h1', {}, 'No email needs you.'), d.held?.said && h('p', { class: 'bad' }, d.held.said), ends(d.held && button('Look again', step(async () => { d = await get('look'); at = 0; one(); }), ''), button('Paste an email', paste, ''))); }
    // An order goes into the records first, and only then an answer goes out. So nobody confirms what isn't written down.
    const pasted = l.id.startsWith('pasted:'), first = l.change, field = h('textarea', { rows: 9, 'aria-label': `Answer to ${l.to || l.name}` }), box = h('div', { class: 'post', hidden: first || l.reply == null }, field), out = pasted ? 'Copy it' : `Send to ${l.to}`; field.value = l.reply || '';
    const send = button(box.hidden ? 'Write an answer' : out, step(async () => {
      if (box.hidden) { box.hidden = false; send.textContent = out; return field.focus(); }
      if (pasted) { await navigator.clipboard.writeText(field.value); return toast('Copied.'); }
      d = await get('send', { id: l.id, to: l.to, text: field.value }); toast(d.done); index(); one();
    }), first ? '' : 'main');
    const enterIt = first && button('Enter it', step(async () => {
      const card = await get('change', { id: l.id }), [c] = card.changes; proposed({ id: card.id, label: c.label, details: c.details, touched: [] }, show, told); const was = talk.decide;
      talk.decide = async (yes, ...more) => { await was(yes, ...more); if (yes) { d = await get('entered', { id: l.id }); await refresh(); } show(talk.turns.lastChild.querySelector('.out').firstChild, ends(button(yes ? 'Now the answer' : 'Back to the email', one, 'main'))); };
    }), 'main');
    show(h('h1', { class: l.kind === 'risk' ? 'bad' : '' }, l.say), l.more && h('p', {}, l.more), h('p', { class: 'dim' }, [l.from || `To ${l.to}`, l.subject].filter(Boolean).join(', ')), box,
      ends(enterIt, l.kind !== 'risk' && send, button(l.kind === 'risk' ? 'I’ve seen it' : 'Needs nothing', step(async () => { d = await get('aside', { id: l.id }); index(); one(); }), ''), left > 0 && button('Next', () => { at++; one(); }, '')), left > 0 && h('p', { class: 'dim' }, `${left} more`)); told(l.say);
  };
  if (d.held && what !== 'paste') { if (what === 'list' && (!d.held.last || Date.now() / 1000 - d.held.last > 60)) { show(h('p', { class: 'dim' }, 'Looking…')); try { d = await get('look'); } catch (e) { d = await get('view'); d.held.said = e.message; } } return one(); }
  if (!d.makers[0].ready) return ask();
  show(h('h1', {}, 'Outlook opens its own sign-in page.'), h('p', {}, 'I never see your password. The emails stay with Microsoft, and I send nothing before you say so.'), ends(button('Open it', step(() => enter()), 'main')));
}
