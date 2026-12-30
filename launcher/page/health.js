'use strict';
/* Health: what works, what doesn't, and which records need someone. It looks again by itself while it is open. */
function health(w) {
  const at = standing(w, { label: 'Health' }), WORDS = { ok: 'Works', warn: 'Look at this', bad: 'Broken' }; let timer, last;
  const bring = f => button('Open', () => launch(f.app, f.go));
  function paint(d) {
    const bad = d.checks.filter(c => c.state === 'bad'), warn = d.checks.filter(c => c.state === 'warn'), sum = d.findings.reduce((n, f) => n + f.count, 0), first = bad[0] || warn[0], clock = new Date(d.checked).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
    const head = bad.length ? `${list3(bad.map(c => c.name))} ${bad.length === 1 && !/s$/.test(bad[0].name) ? 'needs' : 'need'} fixing.` : warn.length ? `Everything runs. ${many(warn.length, 'thing')} to look at.` : 'Everything works.';
    at.picture('/art/objects/turbine.webp'); at.say(head, `${first ? `${first.name}: ${first.detail.replace(/\.?$/, '.')} ` : ''}Checked at ${clock}, and again every 15 seconds.`, first?.app && button(`Open ${APPS[first?.app]?.name}`, () => launch(first.app, first.go), 'main'), button('Copy report', async () => copy(JSON.stringify(await api('/api/desk/status'), null, 2)), ''));
    const data = wellbeing(w, d.care, look);
    at.chapters([
      ['records', 'Records to look at', d.findings.length ? many(sum, 'record') : 'Nothing found', d.findings.length ? 'bad' : '', () => [d.trouble && h('p', { class: 'bad' }, d.trouble), d.findings.length ? grid([['What', f => [f.name, h('small', {}, f.advice)], 'main'], ['Records', f => f.count, 'num'], ['Which', f => f.which.join(', ') + (f.count > f.which.length ? '…' : ''), 'hide'], ['', bring, 'acts']], d.findings, f => launch(f.app, f.go)) : h('p', { class: 'none' }, 'Nothing is late, missing or in the wrong place.')]],
      ['data', 'Your data', d.care.stores.some(f => f.trouble) ? `${many(d.care.stores.filter(f => f.trouble).length, 'file')} damaged` : 'Whole. Checked at least daily', d.care.stores.some(f => f.trouble) ? 'bad' : '', () => data],
      ['system', 'System', bad.length || warn.length ? `${d.checks.length - bad.length - warn.length} of ${d.checks.length} fine` : `All ${d.checks.length} fine`, bad.length ? 'bad' : '', () => grid([['Part', c => [c.name, h('small', {}, c.area)], 'main'], ['State', c => mark(c.state === 'ok' ? 'ok' : 'bad', WORDS[c.state]), 'state'], ['Details', c => c.detail], ['', c => c.app && bring(c), 'acts']], [...bad, ...warn, ...d.checks.filter(c => c.state === 'ok')], c => c.app && launch(c.app, c.go))],
      ['watch', 'Use your own monitoring', './rattleos health', '', () => [h('p', { class: 'intro' }, 'Any monitoring that can run a command can use this. It prints this report and ends with 1 when something is broken.'), h('pre', { class: 'code' }, './rattleos health')]],
    ]);
  }
  async function look() { clearTimeout(timer); try { const [d, care] = await Promise.all([api('/api/desk/status'), api('/api/desk/care')]), now = JSON.stringify([d.findings, d.checks.map(c => c.name === 'Decision time' ? c.state : c), care]); if (now !== last) { last = now; paint({ ...d, care }); } } catch (e) { last = null; at.picture('/art/objects/turbine.webp'); at.say('Mellobell isn’t answering.', e.message, button('Try again', look, 'main')); at.chapters([]); } if (open.get('health') === w) timer = setTimeout(look, 15000); }
  w.closed = () => clearTimeout(timer); return { show: at.root, update: look };
}
