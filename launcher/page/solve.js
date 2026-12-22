'use strict';
/* From a problem to what to build */
const SIGNS = { person: 'M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.500 20.500c.5-4 3.500-6 7.500-6s7 2 7.500 6', ai: 'M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2z', shield: 'M12 3l8 3v5.500c0 4.700-3.300 8-8 9.500-4.700-1.500-8-4.800-8-9.500V6zM8.500 12l2.500 2.500 4.500-5', plug: 'M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4', data: 'M5 6c0-1.700 3.100-3 7-3s7 1.300 7 3-3.100 3-7 3-7-1.300-7-3zM5 6v12c0 1.700 3.100 3 7 3s7-1.300 7-3V6M5 12c0 1.700 3.100 3 7 3s7-1.300 7-3', page: 'M4 4h16v16H4zM4 9h16M7 6.500h.01M8 13h8M8 16.500h5', app: 'M7 3h10v18H7zM10 6h4M11 18h2', chart: 'M4 20V4M4 20h16M8 16v-4M12 16V8M16 16v-6', clock: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3.500 2', done: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM8 12.500l2.800 2.800L16 9.500' };
const solveFor = text => launch('solve', text);
function solver(w) {
  const body = h('div', { class: 'body' }), foot = h('div', { class: 'foot' }), writer = h('div', { class: 'writer' }), agree = h('input', { type: 'checkbox' }), model = h('select', { 'aria-label': 'Model', onchange: () => footer() }); let found, shown, facts = {}, draft, timer;
  w.closed = () => clearTimeout(timer);
  async function go(text, keep) { if (!keep) { facts = {}; draft = null; } try { found = await api('/api/desk/solve', { text, facts }); shown = found.ranked[0].id; paint(); if (!keep) body.scrollTop = 0; } catch (e) { toast(e.message, true); } }
  function start() {
    const box = h('input', { 'aria-label': 'Your problem', placeholder: 'Such as: operators write scrap counts on paper', maxLength: 4000, style: 'flex:1' });
    foot.hidden = true; body.replaceChildren(h('form', { class: 'idle', style: 'max-width:560px;width:100%;padding-top:9vh', onsubmit: e => { e.preventDefault(); if (box.value.trim()) go(box.value); } }, h('h3', {}, 'What’s the problem?'), h('p', { class: 'dim' }, 'Say it as you would to a colleague. You’ll see the best way to solve it, whether that is a page, an app, a workflow, an agent or a connection, and why.'), h('div', { style: 'display:flex;gap:8px' }, box, h('button', { class: 'do main' }, 'Solve')), h('div', { class: 'ideas' }, IDEAS.map(i => h('button', { class: 'do small', type: 'button', onclick: () => go(i) }, i)))));
  }
  const now = () => found.ranked.find(r => r.id === shown);
  function paint() {
    const r = now(), best = found.ranked[0], second = found.ranked[1], a = /^[aeiou]/i.test(r.name) ? 'an' : 'a', y = body.scrollTop;
    const choice = q => { const guess = found.guessed.includes(q.key); return h('label', { class: guess ? 'guess' : '' }, h('span', {}, q.ask, guess ? h('small', {}, ' A guess. Is it right?') : null), h('select', { onchange: e => { facts[q.key] = e.target.value; go(found.text, true); } }, q.choices.map(([v, t]) => h('option', { value: v, selected: found.facts[q.key] === v }, t)))); };
    body.replaceChildren(h('div', { class: 'idea' }, h('blockquote', {}, `“${found.text}”`),
      h('div', {}, h('h1', {}, r === best ? `Build ${a} ${r.name.replace(/^[A-Z](?=[a-z])/, c => c.toLowerCase())}` : `Or ${a} ${r.name.replace(/^[A-Z](?=[a-z])/, c => c.toLowerCase())}`), h('p', {}, r.short)),
      found.ready.length ? h('div', { class: 'note' }, h('span', {}, `RattleOS already has ${found.ready.map(x => x.name).join(' and ')}. Look there first.`), h('span', { style: 'display:flex;gap:8px' }, found.ready.map(x => button(`Open ${x.name}`, () => launch(x.id))))) : null,
      h('div', { class: 'path', role: 'img', 'aria-label': r.path.map(p => p[1]).join(', then ') }, r.path.flatMap(([sign, text], i) => [i ? h('i') : null, h('div', { class: sign === 'shield' ? 'rule' : '' }, h('span', { class: 'tile' }, icon(SIGNS[sign])), text)])),
      h('div', { class: 'two' }, h('div', {}, h('h3', {}, 'Why this fits'), h('ul', {}, r.why.map(t => h('li', {}, t))), h('p', { class: 'dim', style: 'margin-top:12px' }, `Pick something else if ${r.unless}.`)), h('div', {}, h('h3', {}, 'How to start'), h('ol', {}, r.steps.map(t => h('li', {}, t))))),
      h('div', {}, h('h3', {}, 'The full plan'), draft ? h('div', { class: 'draft' + (draft.failed ? ' error' : ''), 'aria-live': 'polite' }, draft.busy ? mark('warn', `${draft.model} is writing…`, 'pulse') : draft.text) : h('p', { class: 'dim' }, 'A model can write it out: what it needs, who approves what, and how to try it in a week.'), writer),
      h('div', {}, h('h3', {}, 'What I understood'), h('div', { class: 'facts' }, found.questions.map(choice))),
      h('div', {}, h('h3', {}, found.close ? `A close call between ${best.name} and ${second.name}` : 'How the others compare'), h('div', { class: 'ways' }, found.ranked.map(o => { const s = h('s'); s.style.setProperty('--fit', o.fit + '%'); return h('button', { 'aria-pressed': String(o.id === shown), 'aria-label': `${o.name}, fits ${o.fit} percent as well as the best`, onclick: () => { shown = o.id; draft = null; paint(); } }, o.name, s); }))),
      h('p', { class: 'dim' }, `${found.source.text} `, h('a', { href: found.source.url, target: '_blank', rel: 'noreferrer noopener', style: 'color:var(--ice)' }, found.source.title), `, ${found.source.by}.`))); body.scrollTop = y; footer();
  }
  function footer() {
    foot.hidden = false; const models = S.assistant?.models || []; if (model.options.length !== models.length) model.replaceChildren(...models.map(m => h('option', { value: m.id }, m.cloud ? m.label : `${m.label}, on this computer`)));
    const m = models.find(x => x.id === model.value);
    writer.hidden = draft?.busy; writer.replaceChildren(...(manual ? ['Unavailable here: this Mac app keeps models off.'] : m ? [model, button(draft ? 'Write it again' : 'Write the full plan', write, ''), m.cloud && h('label', {}, agree, 'Send this text to Anthropic. This can cost money.')] : ['This needs Claude Code, and a model in Ollama or a Claude account.']).filter(Boolean));
    foot.replaceChildren(button('New problem', start, ''), h('span'), h('span', { class: 'dim' }, 'Next, you pick the model and tools. Nothing starts yet.'), button('Start building', build, 'main'));
  }
  async function write() { try { draft = await api('/api/desk/plan', { text: found.text, approach: shown, model: model.value, consent: agree.checked }); paint(); wait(); } catch (e) { toast(e.message, true); } }
  async function wait() { clearTimeout(timer); try { draft = await api('/api/desk/plan'); } catch (e) { return toast(e.message, true); } if (draft.busy) timer = setTimeout(wait, 900); else paint(); }
  // The setup page takes the problem over as a skill, so that the AI knows its job from the start.
  function build() {
    const r = now(), text = `# ${r.name} for: ${found.text}\n\nGoal: solve this problem with ${r.name === 'API' || r.name === 'App' || r.name === 'Agent' ? 'an' : 'a'} ${r.name}. ${r.short}\n\n## Parts\n${r.path.map(p => '- ' + p[1]).join('\n')}\n\n## First steps\n${r.steps.map((s, i) => `${i + 1}. ${s}`).join('\n')}\n${draft?.text && !draft.failed ? `\n## Plan\n${draft.text}\n` : ''}\nAsk before you change or send anything.\n`;
    sessionStorage.setItem('build', JSON.stringify({ name: r.id, job: r.job, text, about: found.text })); if (open.has('setup')) { open.get('setup').el.remove(); open.delete('setup'); } launch('setup');
  }
  start(); return { show: [body, foot], go };
}
