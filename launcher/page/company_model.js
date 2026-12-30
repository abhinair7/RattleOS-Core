'use strict';
// Session only. Never scrape text, learn from background launches or perform the predicted action.
const companyModel = (() => {
  const fresh = () => ({ enabled: false, events: [], depth: 2, support: 2, approved: '' });
  let state = fresh(), owner, generation = 0, last, redraw;
  function reset() { state = fresh(); generation++; last = null; redraw?.(); }
  function check() {
    const current = S.company?.name;
    if (current !== owner) { owner = current; reset(); }
  }
  async function score() {
    const stamp = ++generation;
    last = null;
    redraw?.();
    try {
      const r = await api('/api/desk/company-model', { ...state, approved: '', query: '' });
      if (stamp === generation) last = r;
    } catch { if (stamp === generation) last = { error: true }; }
    redraw?.();
  }
  function visit(id) {
    check();
    if (!state.enabled || !Object.hasOwn(APPS, id) || id === 'companymodel' || !/^[a-z_]+$/.test(id)) return;
    state.events = [...state.events, id].slice(-160);
    score();
  }
  function suggestion() {
    check();
    const id = last?.next?.[0];
    return state.enabled && id && Object.hasOwn(APPS, id) ? h('button', { onclick: () => launch(id) }, 'Suggested next · ' + APPS[id].name) : null;
  }
  function make(w) {
    check();
    const info = h('p', { role: 'status' }), output = h('section', { 'aria-live': 'polite' });
    const btn = (name, onclick) => h('button', { type: 'button', onclick }, name);
    let serial = 0;
    const invalidate = () => { serial++; output.replaceChildren(); };
    const field = { spellcheck: false, autocomplete: 'off', oninput: invalidate };
    const notes = h('textarea', { ...field, rows: 5, maxLength: 24000, value: state.approved });
    const query = h('input', { ...field, maxLength: 512, placeholder: 'Review stock' });
    const setting = (key, min, max) => h('input', { type: 'number', min, max, value: state[key], onchange: e => {
      const n = e.target.valueAsNumber;
      if (Number.isInteger(n) && n >= min && n <= max) { state[key] = n; invalidate(); score(); }
      else e.target.value = state[key];
    } });
    const depth = setting('depth', 1, 5), support = setting('support', 2, 10);
    const learn = h('input', { type: 'checkbox', checked: state.enabled, onchange: () => {
      state.enabled = learn.checked;
      if (!state.enabled) { state.events = []; last = null; generation++; }
      redraw();
    } });
    const history = h('p', {});
    redraw = () => {
      info.textContent = !state.enabled ? 'App learning is off.' : last?.error ? 'Local model unavailable.' :
        state.events.length + ' visits · ' + (last ? last.hits + ' correct next steps out of ' + last.seen + ' predictions. Most frequent app scored ' + last.baseline + ' on those same steps.' : 'Waiting for a pattern.');
      history.textContent = state.events.map(id => APPS[id].name).join(' → ');
    };
    redraw();
    w.closed = () => { redraw = null; invalidate(); };
    const example = btn('Try a fictional handoff', () => {
      invalidate();
      notes.value = 'Review stock before confirming delivery.\nReview stock before quoting availability.\nNotify dispatch after approval.';
      query.value = 'Review stock';
    });
    const train = btn('Approve and test locally', async () => {
      invalidate();
      const stamp = serial, approved = notes.value;
      try {
        const result = await api('/api/desk/company-model', { ...state, approved, query: query.value });
        if (serial !== stamp) return;
        state.approved = approved;
        output.replaceChildren(h('h2', {}, result.word ? 'Next word · ' + result.word[0] : 'No repeated continuation'),
          h('p', {}, result.word ? result.word[1] + ' matching contexts. Review before using.' : 'Try a phrase that occurs at least twice.'),
          ...result.sources.map(([n]) => h('p', {}, 'Line ' + n + ' · ' + approved.split(/\r?\n/)[n - 1])));
      } catch (e) { if (serial === stamp) output.textContent = e.message; }
    });
    return { show: h('div', { class: 'body report pilot-workspace' },
      h('h1', {}, 'What usually comes next?'),
      h('p', {}, 'This tab only. Reloading clears the model. No cloud account or model download.'),
      h('label', {}, learn, ' Learn from app choices in Start or on the desktop'), info,
      h('details', {}, h('summary', {}, 'Review app history and scoring'), history,
        h('p', {}, 'Last 160 choices. Suggestions appear in Start or on the desktop after five predictions if more than half were right and they beat the most frequent app. Turning learning off clears visits.')),
      h('h2', {}, 'Practice company wording'),
      h('p', {}, 'Use approved examples only. This small word model predicts a continuation and finds related lines by word overlap. It cannot verify a policy or take action.'),
      example, h('label', {}, 'One example per line', notes), h('label', {}, 'Phrase to complete', query), train, output,
      h('details', {}, h('summary', {}, 'Tune both models'), h('label', {}, 'Context length (1–5)', depth), h('label', {}, 'Minimum repeats (2–10)', support)),
      btn('Forget this session', () => { invalidate(); reset(); learn.checked = false; notes.value = query.value = ''; depth.value = support.value = 2; })) };
  }
  return { visit, suggestion, make };
})();
