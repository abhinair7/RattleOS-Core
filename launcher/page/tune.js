'use strict';
/* Best setup: test models, search and settings together on your own questions, and use the winner */
const askTune = (what, body = {}) => api('/api/desk/tune', { do: what, ...body });
const WAYS = { words: 'Words', meaning: 'Meaning', both: 'Words and meaning' };
const CAUSES = {
  data: ['The documents don’t hold the answer', 'Add the document that does.'], search: ['The search missed the right page', 'With that page in hand, the model answered it.'],
  model: ['The model had the right page and still got it wrong', 'A stronger model would help, more documents wouldn’t.'], both: ['The search missed the page, and the model failed even with it', 'Try a stronger model first.'],
  invented: ['The model made up an answer that isn’t in the documents', 'Check its answers against the source.'], unknown: ['No source is known for this question', 'Add the sentence that holds the answer to see why.'],
};
function tune(w) {
  const TABS = { result: 'Result', questions: 'Questions', test: 'Test' }, body = h('div', { class: 'body report' }), tabs = h('div', { class: 'tabs', role: 'tablist' });
  let at = 'result', d, run, timer, rows, set, dirty = false;
  const put = (...x) => body.replaceChildren(...x.flat().filter(Boolean)), pct = v => `${Math.round(v * 100)}%`, secs = s => s < 1 ? `${Math.round(s * 1000)} ms` : s < 120 ? `${s.toFixed(s < 10 ? 1 : 0)} s` : `${(s / 60).toFixed(1)} min`;
  const go = k => { at = k; draw(); }, take = said => { d = said; run = d.run; rows = d.questions.map(q => ({ ...q })); dirty = false; };
  const draw = () => { clearTimeout(timer); tabs.replaceChildren(...Object.entries(TABS).map(([k, t]) => h('button', { role: 'tab', 'aria-selected': String(k === at), onclick: () => go(k) }, t))); if (run?.busy && at !== 'questions') return working(); ({ result, questions, test })[at](); };
  const checked = () => rows.filter(q => q.checked).length, named = m => run.models[m] || 'A model';
  const says = a => `${named(a.model)}, ${a.count} passages of ${a.size.toLocaleString()} characters`;

  // While it tests
  function working() {
    const last = run.rounds.at(-1), spent = Math.min(1, (Date.now() / 1000 - run.began) / run.limit), top = last && Math.max(...last.arms.map(a => a.right));
    const now = { queued: 'Waiting for the agent to finish', read: 'Reading the documents in', search: 'Trying every way of searching', plan: 'Timing one answer', try: last && `Round ${run.rounds.length}: ${last.of} setups on ${last.questions} questions`, confirm: 'Checking the winner on questions it never saw' }[run.stage];
    put(h('header', {}, h('h1', {}, `${now}.`), h('p', {}, `${run.stage === 'queued' ? '' : `At most ${secs(run.limit * (1 - spent))} to go. `}You can close this window.`)), run.stage !== 'queued' && h('div', { class: 'gauges' }, h('div', {}, h('b', {}, 'Time'), h('span', { class: 'gauge', role: 'img', 'aria-label': `${pct(spent)} of the time used` }, h('i', { style: `width:${spent * 100}%` })), h('span', { class: 'num' }, pct(spent)))),
      last && part('This round', 'The better half goes on to twice as many questions', grid([['Setup', says, 'main'], ['Right', a => `${a.right} of ${last.questions}`, 'num'], ...(last.arms.some(a => a.points !== a.right) ? [['Points', a => a.points, 'num']] : []), ['Time', a => secs(a.seconds), 'num']], [...last.arms].sort((a, b) => (b.points ?? b.right) - (a.points ?? a.right) || a.seconds - b.seconds))),
      h('p', { class: 'next acts' }, button('Stop', async () => { try { ({ run } = await askTune('stop')); } catch (e) { toast(e.message, true); } watch(); }, '')));
    timer = setTimeout(watch, 1500);
  }
  async function watch() { clearTimeout(timer); if (!w.el.isConnected) return; try { ({ run } = await askTune('run')); if (!run?.busy) {
      const latest = await api('/api/desk/tune');
      if (dirty) { d = latest; run = latest.run; } else take(latest);
    } } catch (e) { toast(e.message, true); } if (at !== 'questions') draw(); else if (run?.busy) timer = setTimeout(watch, 1500); }

  // What came out
  const bar = (name, s, best) => h('div', { class: 'range' }, h('b', {}, name), h('span', { class: 'span', role: 'img', 'aria-label': `${s.right} of ${s.of} right, likely between ${pct(s.low)} and ${pct(s.high)}` }, h('i', { style: `left:${s.low * 100}%;width:${(s.high - s.low) * 100}%` }), h('em', { class: best ? 'best' : '', style: `left:${s.right / s.of * 100}%` })), h('span', { class: 'num' }, `${s.right} of ${s.of}`));
  // When a mistake costs more than silence, what counts is how the misses split.
  const split = (name, s) => { const all = [['right', s.right, 'right'], ['quiet', s.silent, 'didn’t know'], ['wrong', s.of - s.right - s.silent, 'wrong']]; return h('div', { class: 'range split3' }, h('b', {}, name), h('span', { class: 'thirds', 'aria-hidden': true }, all.filter(x => x[1]).map(([k, n]) => h('i', { class: k, style: `flex:${n}` }))), h('p', {}, all.map(([k, n, says]) => h('span', { class: k }, `${n} ${says}`)))); };
  function result() {
    if (!run?.result) return put(h('header', {}, h('h1', {}, run?.failed ? 'It didn’t finish.' : 'Which setup answers your questions best?'), h('p', {}, run?.failed || 'Mellobell tries your models, ways of searching and settings together on questions from your own work, then checks the winner on questions it never saw.')),
      h('p', { class: 'next acts' }, checked() < d.fewest ? button('Start with your questions', () => go('questions'), 'main') : button('Set up a test', () => go('test'), 'main')));
    const r = run.result, b = r.best, s = r.start, better = r.verdict === 'better', faster = r.pace.p < 0.05 && r.pace.times < 1, using = d.now?.run === run.id, cost = r.cost || 0, much = v => cost ? `${Math.abs(v).toFixed(1)} points a question` : pct(Math.abs(v));
    const head = { better: cost ? `This setup scores ${many(r.new.points, 'point')}. Yours scores ${String(r.now.points).replace('-', '−')}.` : `This setup gets ${r.new.right} of ${r.new.of} right. Yours gets ${r.now.right}.`, worse: 'Keep your setup. The other one did worse on new questions.', same: 'Your setup is the best of those tried.', unclear: faster ? `Too close to call on right answers, but ${(1 / r.pace.times).toFixed(1)} times as fast.` : 'Too close to call. Keep your setup.' }[r.verdict];
    const sub = { better: `If both were equally good, chance alone would give a gap like this ${r.p < 0.001 ? 'less than once in 1,000 tries' : `${Math.max(1, Math.round(r.p * 1000))} times in 1,000`}.`, unclear: `The other setup could be up to ${much(Math.max(0, -r.low))} worse or ${much(Math.max(0, r.high))} better.${r.needed ? ` About ${r.needed.toLocaleString()} questions held back would settle a gap this size.` : ''}`, worse: 'It only looked better on the questions that it was picked on.', same: `${many(r.tried, 'setup')} went in. None beat it.` }[r.verdict];
    const line = (name, get) => { const x = get(s), y = get(b); return [name, x, y, x !== y]; }, table = [line('Model', a => named(a.model)), line('Search by', a => WAYS[a.way]), line('Passages', a => String(a.count)), line('Passage size', a => `${a.size.toLocaleString()} characters`), line('Model sorts what was found', a => a.rerank ? 'Yes' : 'No'), line('Temperature', a => String(a.temperature)), ...((run.tells || []).length > 1 ? [line('Told what a mistake costs', a => run.tells[a.tell || 0] ? 'Yes' : 'No')] : []), ['One answer takes', secs(r.now.seconds), secs(r.new.seconds), false], ['Tokens for each answer', r.now.tokens.toLocaleString(), r.new.tokens.toLocaleString(), false]];
    const why = Object.entries(CAUSES).map(([k, c]) => [c, r.causes.filter(x => x.cause === k)]).filter(x => x[1].length).sort((x, y) => y[1].length - x[1].length);
    const review = miss => {
      const matches = rows.filter(q => q.checked && q.ask === miss.question);
      if (run.cases_changed || dirty || matches.length !== 1) return null;
      return button('Review expected answer', () => {
        const index = rows.indexOf(matches[0]);
        go('questions');
        body.querySelectorAll('.asked input[aria-label="What a right answer holds"]')[index]?.focus();
      }, '');
    };
    const use = async () => { try { take(await askTune('use', { run: run.id })); toast('Agents that answer from documents now start from this setup.'); draw(); } catch (e) { toast(e.message, true); } };
    put(h('header', {}, h('h1', {}, head), h('p', {}, sub)),
      h('div', { class: 'ranges' }, cost ? [!r.same && split('Tested setup', r.new), split('Your setup', r.now), h('p', { class: 'dim' }, `On ${r.kept} held-back questions. Right gives 1 point, “I don’t know” gives 0 and wrong costs ${cost}.`)] : [!r.same && bar('Tested setup', r.new, true), bar('Your setup', r.now, r.same), h('p', { class: 'dim' }, `Dots are what was measured on ${r.kept} held-back questions. Bars show where the true share likely lies, 95% of the time.`)]),
      h('p', { class: 'next acts' }, using ? h('span', { class: 'ok' }, 'In use') : !run.cases_changed && !dirty && !r.same && ['better', 'unclear'].includes(r.verdict) && button(better ? 'Use this setup' : 'Use despite uncertainty', use, better ? 'main' : ''), !dirty && d.back && button('Go back to the one before', async () => { try { take(await askTune('back')); toast('Put back.'); draw(); } catch (e) { toast(e.message, true); } }, ''), button('Test again', () => go('test'), better || faster ? '' : 'main')),
      dirty ? h('p', { class: 'warn' }, 'Save your edits before choosing a setup.') :
        run.cases_changed ? h('p', { class: 'warn' }, 'These results are historical. Test again with the current checked questions and answers.') :
        d.now?.old && h('p', { class: 'warn' }, 'The setup in use needs a new test against the current documents and checked questions.'),
      part('What differs', '', grid([['', x => x[0], 'main'], ['Your setup', x => x[1]], ['Tested setup', x => x[3] ? h('b', {}, x[2]) : x[2]]], table)),
      why.length > 0 && part('What holds it back', `${r.causes.length} of ${r.kept} weren’t right`, h('div', { class: 'causes' }, why.map(([[name, then], all]) => h('details', {}, h('summary', {}, h('b', {}, `${all.length}`), h('span', {}, name, h('small', {}, then))), all.map(x => h('div', {}, h('p', {}, x.question), h('p', { class: 'dim' }, `It said: ${x.answer || 'nothing'}`), x.found && h('p', { class: 'dim' }, `The document says: ${x.found}`), review(x))))))),
      run.search && part('Ways of searching', `Out of ${run.search.questions} questions with a known source`, grid([['Search by', x => WAYS[x.way], 'main'], ['Passages', x => x.count, 'num'], ['Size', x => x.size.toLocaleString(), 'num'], ['Found the source', x => x.found, 'num'], ['Text to read', x => x.text.toLocaleString(), 'num']], run.search.tried.slice(0, 6))),
      h('details', { class: 'how' }, h('summary', {}, 'How this was worked out'), h('p', {}, `${r.chose} questions picked the winner and ${r.kept} were held back, split by chance (seed ${r.seed}). Of ${many(r.possible, 'possible setup')}, ${r.tried} fit the time. Each round kept the better half and doubled the questions (successive halving). ${many(r.answers, 'answer')} in ${secs(r.seconds)}${r.early ? '. Time ran out before the last round, so a better setup may have been missed' : ''}.`),
        h('p', {}, `Held-back questions: both right ${r.new.right - r.won}, only the tested setup right ${r.won}, only yours right ${r.lost}. ${r.grouped ? `The questions come from ${r.sources} documents, and those about one document count together. Exact sign-flip test` : cost ? 'Exact sign-flip test' : 'Exact McNemar test'} p = ${r.p.toFixed(4)}. Difference ${cost ? `${r.gap.toFixed(2)} points a question, 95% interval ${r.low.toFixed(2)} to ${r.high.toFixed(2)}` : `${(r.gap * 100).toFixed(1)} percentage points, 95% interval ${(r.low * 100).toFixed(1)} to ${(r.high * 100).toFixed(1)}`}.${r.sees != null ? ` A test of this size shows gaps of ${cost ? `${r.sees.toFixed(2)} points` : pct(r.sees)} or more in 4 of 5 tries.` : ''} Time per answer ${r.pace.times.toFixed(2)} times yours, p = ${r.pace.p.toFixed(4)}. This is measured on your questions. It isn’t a proof.`),
        h('p', {}, 'The planning and the grouping follow ', h('a', { class: 'plain', href: 'https://arxiv.org/abs/2411.00640', target: '_blank', rel: 'noreferrer' }, 'Anthropic’s paper on error bars'), cost > 0 && [', and the points follow ', h('a', { class: 'plain', href: 'https://arxiv.org/abs/2509.04664', target: '_blank', rel: 'noreferrer' }, 'OpenAI’s paper on made-up answers')], '.'),
        h('p', {}, 'Repeat it from a terminal: ', h('code', {}, 'rattleos tune best-setup.json'), ' ', button('Save that file', async () => { try { save('best-setup.json', JSON.stringify((await askTune('export')).job, null, 1)); } catch (e) { toast(e.message, true); } }, 'plain'))));
  }

  // The questions, which decide everything
  function questions() {
    const table = h('div', { class: 'asked' }), count = h('p', { class: 'dim next' }), told = () => { const n = checked(); count.textContent = `${n} checked. ${n < d.fewest ? `${d.fewest - n} more to start.` : n < 40 ? 'More questions find smaller differences. 40 or more is good.' : ''}`; saveIt.disabled = !dirty; };
    const store = async () => { await askTune('keep', { questions: rows }); if (set) set.consent = false; take(await api('/api/desk/tune')); draw(); }, saveIt = button('Save', async () => { try { await store(); toast('Saved.'); } catch (e) { toast(e.message, true); } }, 'main');
    const row = q => { const set = (k, get) => e => { q[k] = get(e.target); dirty = true; told(); }, answer = h('input', { value: q.none ? '' : (q.answers || []).join(' | '), disabled: q.none, placeholder: q.none ? 'The documents don’t say' : 'What a right answer holds', 'aria-label': 'What a right answer holds', oninput: set('answers', i => i.value.split('|').map(x => x.trim()).filter(Boolean)) });
      return h('div', {}, h('label', { class: 'tick' }, h('input', { type: 'checkbox', checked: q.checked, 'aria-label': 'I checked this', onchange: set('checked', i => i.checked) })), h('div', {}, h('input', { value: q.ask, placeholder: 'A question, the way people ask it', 'aria-label': 'Question', oninput: set('ask', i => i.value) }), answer,
        h('details', {}, h('summary', {}, q.found ? `“${q.found.length > 90 ? q.found.slice(0, 90) + '…' : q.found}”${q.where ? ` ${q.where}` : ''}` : q.none ? 'No source, since the documents don’t say' : 'Add the sentence that holds the answer'), !q.none && h('textarea', { rows: 2, value: q.found, 'aria-label': 'The exact words in the document', placeholder: 'Copy the exact words from the document. It lets Mellobell tell a missed search from a wrong answer.', oninput: set('found', i => i.value) }), h('label', { class: 'tick' }, h('input', { type: 'checkbox', checked: q.none, onchange: e => { q.none = e.target.checked; dirty = true; fill(); } }), 'The documents don’t answer this, and it should say so'))),
        h('button', { class: 'plain', title: 'Remove', 'aria-label': 'Remove this question', onclick: () => { rows = rows.filter(x => x !== q); dirty = true; fill(); } }, 'Remove')); };
    const fill = () => { table.replaceChildren(...(rows.length ? rows.map(row) : [h('p', { class: 'none' }, 'No questions yet.')])); told(); };
    const draft = async () => { if (dirty) try { await store(); } catch (e) { return toast(e.message, true); } toast('A model on this computer is reading your documents. This can take two minutes.'); try { const said = await askTune('draft'); take({ ...d, run, questions: said.questions }); toast(`${many(said.wrote, 'question')} to check. ${said.dropped ? `${said.dropped} left out, since the page didn’t hold their answer.` : ''}`); if (at === 'questions') draw(); } catch (e) { toast(e.message, true); } };
    put(h('header', {}, h('h1', {}, 'What do people really ask?'), h('p', {}, 'Tick a question once you have checked its answer. Only ticked ones count. Put | between answers that are equally right.')),
      h('p', { class: 'acts' }, button('Add a question', () => { rows.unshift({ ask: '', answers: [], found: '', where: '', none: false, checked: true }); dirty = true; fill(); table.querySelector('input:not([type])')?.focus(); }, rows.length ? '' : 'main'), d.documents.some(x => x.may) && button('Draft some from my documents', draft, ''), saveIt, checked() >= d.fewest && button('Set up a test', () => go('test'), '')), count, table); fill();
  }

  // What takes part
  function test() {
    if (dirty) return put(h('header', {}, h('h1', {}, 'Save your corrections first'),
      h('p', {}, 'Tests use the checked answers you saved.')), button('Go to questions', () => go('questions'), 'main'));
    set ||= { models: d.models.filter(m => !m.remote).slice(0, 3).map(m => m.id), documents: d.documents.filter(x => x.may).map(x => x.id), embed: d.embedders[0] || '', seconds: 1800, most: '', cost: 1, rerank: false, temperature: false, consent: false };
    const n = checked(), far = d.models.some(m => m.remote && set.models.includes(m.id)), tick = (list, id, label, off) => h('label', { class: 'tick' }, h('input', { type: 'checkbox', checked: set[list].includes(id), disabled: off, onchange: e => { set[list] = e.target.checked ? [...set[list], id] : set[list].filter(x => x !== id); set.consent = false; test(); } }), label), flag = (k, label) => h('label', { class: 'tick' }, h('input', { type: 'checkbox', checked: set[k], onchange: e => { set[k] = e.target.checked; } }), label);
    const start = async () => { try { ({ run } = await askTune('start', { ...set, most: Number(set.most) || 0, embed: set.embed || null })); draw(); } catch (e) { toast(e.message, true); } };
    put(h('header', {}, h('h1', {}, n < d.fewest ? `Check ${d.fewest - n} more ${d.fewest - n === 1 ? 'question' : 'questions'} first.` : `Test on ${n} questions`), h('p', {}, n < d.fewest ? 'With fewer than 12, chance decides.' : `Every way of searching is tried by itself. The best ones are then joined with each model. This many questions can tell two setups apart if they differ by about ${pct(d.sees)}. A smaller gap takes more questions.`)),
      h('div', { class: 'halves' }, part('Models', '', d.models.length ? h('div', { class: 'may' }, d.models.map(m => tick('models', m.id, m.place === 'here' ? `${m.label}, on this computer` : m.label))) : h('button', { class: 'plain', onclick: () => launch('connections', { at: 'here' }) }, 'Download a model first'), far && h('div', { style: 'margin-top:10px' }, flag('consent', 'Send my questions and these documents to that server'))),
        part('Documents', '', d.documents.length ? h('div', { class: 'may' }, d.documents.map(x => tick('documents', x.id, x.may ? x.name : `${x.name}, not allowed for agents`, !x.may || x.stays && far))) : h('button', { class: 'plain', onclick: () => launch('documents') }, 'Add documents'))),
      part('Limits', '', h('div', { class: 'ticks' }, h('label', {}, 'Time for the whole test', (s => { s.value = String(set.seconds); s.onchange = () => { set.seconds = +s.value; }; return s; })(h('select', {}, [[600, '10 minutes'], [1800, '30 minutes'], [3600, '1 hour'], [14400, '4 hours'], [28800, '8 hours, overnight']].map(([v, t]) => h('option', { value: v }, t))))), h('label', {}, 'A wrong answer costs', (s => { s.value = String(set.cost); s.onchange = () => { set.cost = +s.value; }; return s; })(h('select', {}, [[0, 'No more than “I don’t know”'], [1, 'As much as a right one gains'], [3, '3 times what a right one gains'], [9, '9 times what a right one gains']].map(([v, t]) => h('option', { value: v }, t))))), h('label', {}, 'Slowest answer you’d accept', h('input', { type: 'number', min: 0, step: 'any', placeholder: 'Any, in seconds', value: set.most, onchange: e => { set.most = e.target.value; } })),
        d.embedders.length > 0 && h('label', {}, 'Model for searching by meaning', (s => { s.value = set.embed; s.onchange = () => { set.embed = s.value; }; return s; })(h('select', {}, [['', 'Words only'], ...d.embedders.map(e => [e, e])].map(([v, t]) => h('option', { value: v }, t)))))), h('div', { class: 'may', style: 'margin-top:12px' }, flag('rerank', 'Also try having the model sort what was found'), flag('temperature', 'Also try temperatures of 0.3 and 0.7')), h('p', { class: 'dim', style: 'margin-top:8px' }, 'The test runs at temperature 0. On 1,000 questions and nine models, anything from 0 to 1 made ', h('a', { href: 'https://arxiv.org/abs/2402.05201', target: '_blank', rel: 'noreferrer noopener' }, 'no measurable difference to right answers'), ', so trying more is rarely worth the time.')),
      h('p', { class: 'next acts' }, n < d.fewest ? button('Go to questions', () => go('questions'), 'main') : h('button', { class: 'do main', disabled: d.stopped || !set.models.length || !set.documents.length, onclick: start }, 'Start the test'), d.stopped && h('span', { class: 'dim' }, 'All AI is stopped.')), h('p', { class: 'dim next' }, 'It uses this computer’s models at full speed while it runs. You can stop it at any time.'));
  }
  w.closed = () => clearTimeout(timer);
  (async () => { try { take(await api('/api/desk/tune')); } catch (e) { return put(h('p', { class: 'none bad' }, e.message)); } if (!run && checked() < d.fewest && rows.length) at = 'questions'; draw(); })();
  // A background refresh may return after the user opens a result or starts typing.
  // Keep the existing controls when nothing changed, including focus and disclosure state.
  const occupied = () => !d || run?.busy || dirty || body.contains(document.activeElement) ||
    tabs.contains(document.activeElement) || body.querySelector('details[open]');
  const update = async () => {
    if (occupied()) return;
    const current = d, tab = at, trial = run;
    try {
      const next = await api('/api/desk/tune');
      if (occupied() || d !== current || tab !== at || trial !== run || !w.el.isConnected) return;
      if (JSON.stringify(next) === JSON.stringify(current)) return;
      take(next); draw();
    } catch { /* The next change asks again. */ }
  };
  return { show: [tabs, body], update, go: g => { const k = typeof g === 'string' ? g : g.at; if (TABS[k] && d) go(k); else if (TABS[k]) at = k; } };
}
