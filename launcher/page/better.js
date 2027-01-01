'use strict';
/* The open models that do one thing better than Mello does alone. It says what one brings and what it costs, and downloads nothing before a yes. */
const SPECIALISTS = {
  hearing: { offer: 'I can hear you better.', none: 'This is the best I can hear on this computer.', size: 'It uses about 2 GB of memory while you speak. Your voice never leaves this computer.', again: 'hear me better',
    why: 'In a loud office I get about 18 words of 100 wrong. With a better speech model it was 4, in my test with computer voices.', now: async () => ['I hear better now.', 'Your voice stays on this computer, as before.'] },
  foresight: { offer: 'I can plan your stock better.', none: 'These are the best forecasts I can make on this computer.', size: 'It uses about 1 GB of memory while it works. Your records never leave this computer.', again: 'forecast better',
    why: 'What a material will need I miss by about 35%. With a forecasting model it was 31%, in my test with 50 made-up companies. I use it only if it comes closer than I do on your own past weeks.',
    async now(say) {
      let plan = await api('/api/desk/supply'); if (plan.coming) { say('I have it.', 'I’m trying it on your past weeks.'); for (; plan.coming; plan = await api('/api/desk/supply')) await new Promise(r => setTimeout(r, 700)); }
      const o = plan.other; if (!o) return ['I have it.', 'I’ll try it as soon as there are more weeks of use to try it on.'];
      return [o.used ? 'I plan with better forecasts now.' : 'My own forecasts are closer for you.', `On your own past weeks, I was off by ${inPercent(o.own, 1)} and the model by ${inPercent(o.off, 1)}. ${o.used ? 'So it makes the forecasts.' : 'So I keep mine, and look again as weeks go by.'}`];
    } },
};
async function specialistHere(kind, show, told = () => {}) {
  const one = SPECIALISTS[kind], get = does => api(`/api/desk/${kind}`, { do: does }), ends = (...x) => h('div', { class: 'ends' }, ...x), size = n => n < 1e9 ? `${Math.round(n / 1e6)} MB` : `${(n / 1e9).toFixed(1)} GB`;
  const deaf = kind === 'hearing' && !!hear.why;  // Nothing else on this computer can hear, so this isn't about hearing better.
  const paint = async d => {
    if (kind === 'hearing') better.state = d.state;
    if (d.state === 'here' && deaf) api('/api/desk/voice').then(v => { if (v.ready) { hear.why = null; mic.classList.remove('off'); mic.title = 'Speak (hold Space, or Ctrl+Shift+Space)'; } }).catch(() => {});
    if (d.state === 'here') {
      const off = ends(button('Remove it', oops(async () => paint(await get('remove'))), '')), say = (title, text) => show(h('h1', {}, title), h('p', {}, text), off), [title, text] = await one.now(say); say(title, text); return told(title);
    }
    if (d.state === 'getting') {
      const bar = h('progress', { max: d.size, value: d.done, 'aria-label': 'Download' }), line = h('p', {}, ''); show(h('h1', {}, 'I’m getting it.'), line, bar, ends(button('Stop', oops(async () => { await get('stop'); }), '')));
      for (let was = -1; d.state === 'getting'; d = await get('view')) { bar.value = d.done; line.textContent = d.done !== was || !d.done ? `${size(d.done)} of ${size(d.size)}. You can go on working.` : 'Almost there. I’m setting it up.'; was = d.done; await new Promise(r => setTimeout(r, 700)); if (!bar.isConnected) return; }
      return paint(d);
    }
    if (!d.can) return show(h('h1', {}, one.none), h('p', {}, d.why));
    show(h('h1', {}, d.state === 'failed' ? d.why : deaf ? 'I can’t hear you here yet.' : one.offer), h('p', {}, deaf ? 'With a speech model I can. I’ll write down what you said when you stop.' : one.why), h('p', { class: 'dim' }, `${d.name}, a download of ${size(d.size)} from Hugging Face, free under ${d.licence}. ${deaf ? 'It uses about 3 GB of memory. Your voice never leaves this computer.' : one.size}`),
      ends(button(d.state === 'failed' ? 'Try again' : 'Get it', oops(async () => paint(await get('get'))), 'main'), button('Not now', () => { localStorage.setItem(kind === 'hearing' ? 'better' : kind, 'no'); if (kind === 'hearing') better.offer.hidden = true; show(h('h1', {}, 'All right.'), h('p', {}, `Say “${one.again}” if you change your mind.`)); }, '')));
  };
  await paint(await get('view'));
}
// After it heard badly, or in a loud room, one button offers it. Whoever says "Not now" isn't asked again.
const better = { state: null, offer: h('button', { class: 'plain', hidden: true, onclick: async () => { leave(); await walk(office.room, office.drawer); tell('Hear me better'); } }, 'Hear me better') };
async function offerBetter() {
  if (localStorage.getItem('better') === 'no' || better.state === 'here') return; const d = await api('/api/desk/hearing', { do: 'view' }).catch(() => null); if (!d) return;
  better.state = d.state; better.offer.hidden = d.state !== 'none' || !d.can;
}
