'use strict';
/* Better hearing. It says what it brings and what it costs, and downloads nothing before a yes. */
async function hearingHere(show, told = () => {}) {
  const get = does => api('/api/desk/hearing', { do: does }), ends = (...x) => h('div', { class: 'ends' }, ...x), size = n => `${(n / 1e9).toFixed(1)} GB`;
  const paint = async d => {
    better.state = d.state;
    if (d.state === 'here') { told('I hear better now.'); return show(h('h1', {}, 'I hear better now.'), h('p', {}, 'Your voice stays on this computer, as before.'), ends(button('Remove it', oops(async () => paint(await get('remove'))), ''))); }
    if (d.state === 'getting') {
      const bar = h('progress', { max: d.size, value: d.done, 'aria-label': 'Download' }), line = h('p', {}, ''); show(h('h1', {}, 'I’m getting it.'), line, bar, ends(button('Stop', oops(async () => { await get('stop'); }), '')));
      for (; d.state === 'getting'; d = await get('view')) { bar.value = d.done; line.textContent = d.done < d.size * .8 ? `${size(d.done)} of ${size(d.size)}. You can go on working.` : 'Almost there. I’m setting it up.'; await new Promise(r => setTimeout(r, 700)); if (!bar.isConnected) return; }
      return paint(d);
    }
    if (!d.can) return show(h('h1', {}, 'This is the best I can hear on this computer.'), h('p', {}, d.why));
    show(h('h1', {}, d.state === 'failed' ? d.why : 'I can hear you better.'), h('p', {}, 'In a loud office I get about 18 words of 100 wrong. With a better speech model it was 5, in my test with computer voices.'),
      h('p', { class: 'dim' }, `${d.name}, a download of ${size(d.size)} from Hugging Face, free under ${d.licence}. It uses about 2 GB of memory while you speak. Your voice never leaves this computer.`),
      ends(button(d.state === 'failed' ? 'Try again' : 'Get it', oops(async () => paint(await get('get'))), 'main'), button('Not now', () => { localStorage.setItem('better', 'no'); better.offer.hidden = true; show(h('h1', {}, 'All right.'), h('p', {}, 'Say “hear me better” if you change your mind.')); }, '')));
  };
  await paint(await get('view'));
}
// After it heard badly, or in a loud room, one button offers it. Whoever says "Not now" isn't asked again.
const better = { state: null, offer: h('button', { class: 'plain', hidden: true, onclick: async () => { leave(); await walk(office.room, office.drawer); tell('Hear me better'); } }, 'Hear me better') };
async function offerBetter() {
  if (localStorage.getItem('better') === 'no' || better.state === 'here') return; const d = await api('/api/desk/hearing', { do: 'view' }).catch(() => null); if (!d) return;
  better.state = d.state; better.offer.hidden = d.state !== 'none' || !d.can;
}
