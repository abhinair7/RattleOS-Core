'use strict';
/* Health: what works, what doesn't, and which records need someone. It looks again by itself while it is open. */
function health(w) {
  const body = h('div', { class: 'body report' }), WORDS = { ok: 'Works', warn: 'Look at this', bad: 'Broken' }; let timer, shown;
  function paint(d) {
    const now = JSON.stringify({ ...d, checked: null, checks: d.checks.map(c => c.name === 'Decision time' ? c.state : c) }); if (now === shown) { const at = body.querySelector('.asof'); if (at) at.textContent = `Checked at ${new Date(d.checked).toLocaleTimeString()}`; return; } shown = now;
    const bad = d.checks.filter(c => c.state === 'bad'), warn = d.checks.filter(c => c.state === 'warn'), sum = d.findings.reduce((n, f) => n + f.count, 0);
    const say = bad.length ? `${bad.map(c => c.name).join(' and ')} ${bad.length === 1 && !/s$/.test(bad[0].name) ? 'needs' : 'need'} fixing.` : warn.length ? `Everything runs. ${many(warn.length, 'thing')} to look at.` : 'Everything works.';
    body.replaceChildren(h('header', {}, h('h1', {}, say), h('p', { class: 'asof' }, `Checked at ${new Date(d.checked).toLocaleTimeString()}`)),
      part('Records to look at', d.findings.length ? many(sum, 'record') : 'Nothing found', d.trouble && h('p', { class: 'bad' }, d.trouble), d.findings.length > 0 && grid([['What', f => [f.name, h('small', {}, f.advice)], 'main'], ['Records', f => f.count, 'num'], ['Which', f => f.which.join(', ') + (f.count > f.which.length ? '…' : ''), 'hide'], ['', f => button('Open', () => launch(f.app, f.go)), 'acts']], d.findings, f => launch(f.app, f.go))),
      ...wellbeing(w, d.care, () => { shown = null; look(); }),
      part('System', '', grid([['Part', c => [c.name, h('small', {}, c.area)], 'main'], ['State', c => mark(c.state === 'ok' ? 'ok' : 'bad', WORDS[c.state]), 'state'], ['Details', c => c.detail], ['', c => c.app && button('Open', () => launch(c.app, c.go)), 'acts']], [...bad, ...warn, ...d.checks.filter(c => c.state === 'ok')], c => c.app && launch(c.app, c.go))));
  }
  async function look() { clearTimeout(timer); try { const [d, care] = await Promise.all([api('/api/desk/status'), api('/api/desk/care')]); paint({ ...d, care }); } catch (e) { shown = null; body.replaceChildren(h('p', { class: 'none bad' }, e.message)); } if (open.get('health') === w) timer = setTimeout(look, 15000); }
  w.closed = () => clearTimeout(timer); return { show: [h('div', { class: 'tools' }, h('span', { class: 'dim' }, 'Looks again every 15 seconds. Your own monitoring can run ', h('code', { style: 'user-select:text' }, './rattleos health')), h('span', { class: 'gap' }), button('Check now', look, ''), button('Copy report', async () => copy(JSON.stringify(await api('/api/desk/status'), null, 2)), '')), body], update: look };
}
