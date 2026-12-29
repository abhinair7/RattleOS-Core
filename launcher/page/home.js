'use strict';
/* The start: one field that everything can be said to, typed or spoken. What comes of it happens right here. An answer from the records
   stands there at once, a change waits for a yes, and an agent reads what the job needs while you watch. */
const VERBS = [['Bring in a file', () => launch('bring')], ['Set up an agent', () => launch('agents')], ['Train a model', () => launch('bases', { at: 'train' })], ['Make a ticketing system', () => tell('Make a ticketing system')], ['Build an MCP', () => launch('mcpdraft')], ['Automate my emails', () => tell('Automate my emails')], ['Make an app', () => launch('bases', { at: 'app' })], ['Open a database', () => launch('bases', { at: 'new' })]];
const talk = { turns: null, before: null, options: null, into: null, pending: null, run: null, timer: 0, last: '', at: -1, busy: false };
// What fits a company that has only just begun, and one that has records.
const tries = () => S.machines.length || S.orders.length ? ['Who owes us money?', 'What should we order next?', ...(S.machines.some(m => m.stopped) ? [`Why does ${S.machines.find(m => m.stopped).name} keep stopping?`] : ['Which machine stops most?'])] : ['Where does AI pay for us?', 'We retype orders from emails', 'Remember: we close at noon'];
const need = h('input', { id: 'need', placeholder: 'Describe the work you want done', 'aria-label': 'Describe the work you want done', autocomplete: 'off', role: 'combobox', 'aria-autocomplete': 'list', 'aria-expanded': 'false', 'aria-controls': 'matches', spellcheck: false, maxLength: 4000, oninput: () => { talk.at = -1; under(); meanwhile(need, under); }, onkeydown: e => {
  const n = $('matches')?.children.length || 0;
  if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && n) { e.preventDefault(); const step = e.key === 'ArrowDown' ? 1 : -1; talk.at = talk.at < 0 ? step > 0 ? 0 : n - 1 : talk.at + step >= n || talk.at + step < 0 ? -1 : talk.at + step; under(); }
  else if (e.key === 'ArrowUp' && !need.value && talk.last) { e.preventDefault(); need.value = talk.last; }
  else if (e.key === 'Escape') { e.stopPropagation(); if (need.value) { need.value = ''; under(); } else if (talk.turns?.children.length) settle(); }
} });
// What this person wants to know each time, answered now.
const pins = { all: [], async load() { try { this.all = (await api('/api/desk/pins')).pins; under(); } catch { /* The rest of the start works without them. */ } }, async drop(p) { this.all = (await api('/api/desk/pins', { remove: p.id })).pins; under(); } };
const near4 = () => { const text = need.value.trim(); if (!text) return []; const known = instantly(text); return [known, ...find(text).filter(r => !/^(Solve|Ask): /.test(r.name))].filter(Boolean).slice(0, 4); };
function under() {
  const openMore = $('under').querySelector('.home-more'); if (openMore) talk.more = openMore.open;
  $('front').classList.toggle('typing', !!need.value.trim());
  const near = near4(), line = (label, all) => h('p', {}, h('span', {}, label), all.map(([name, go]) => h('button', { type: 'button', onclick: go }, name)));
  need.setAttribute('aria-expanded', String(near.length > 0));
  if (near[talk.at]) need.setAttribute('aria-activedescendant', 'match-' + talk.at);
  else need.removeAttribute('aria-activedescendant');
  $('under').replaceChildren(...need.value.trim() ? [h('div', { id: 'matches', role: 'listbox', 'aria-label': 'Matching actions', hidden: !near.length },
    near.map((r, i) => h('button', { id: 'match-' + i, type: 'button', role: 'option', tabIndex: -1, 'aria-selected': String(i === talk.at), onclick: () => { need.value = ''; under(); r.go(); } }, h('b', {}, r.name), h('small', {}, r.note))))]
    : [h('div', { id: 'matches', role: 'listbox', hidden: true }), pins.all.length > 0 && h('div', { class: 'pins' }, pins.all.map(p => h('div', {}, h('button', { type: 'button', class: p.gone ? 'gone' : '', onclick: () => p.go ? launch('bases', p.go) : tell(p.question) }, h('b', {}, p.question), h('small', {}, p.text)), h('button', { type: 'button', class: 'off', 'aria-label': `Stop showing: ${p.question}`, title: 'Stop showing this', onclick: oops(() => pins.drop(p)) }, '×')))),
      h('details', { class: 'home-more', open: talk.more ? true : null },
        h('summary', {}, 'More tools and examples'),
        line('Ask', tries().map(t => [t, () => tell(t)])),
        line('Make', VERBS),
        line('Connect', ['Claude', 'Gemini', 'GitHub', 'Hugging Face', 'Grafana'].map(name => [[logo(name), ' ', name], () => name === 'Claude' ? launch('accounts') : launch('connections', { at: 'add' })]))), !S.drilled && line('Watch', [['What happens when an AI turns against you', () => launch('shield', { at: 'drill' })]]), talk.was?.length > 0 && line('Go on', [[`With ${list3(talk.was.map(id => APPS[id].name))}`, () => { const all = talk.was; talk.was = null; under(); all.forEach(id => launch(id)); }]])].filter(Boolean));
}
// Show a concrete pilot from the records that actually exist. The estimates are editable
// scenario assumptions, not model benchmarks, and nothing is connected or deployed here.
function homeExposure(state) {
  const kinds = {
    owed: ['in overdue invoices', 'invoices', 'Check the payment ledger before following up.'],
    stopped: ['in orders waiting on stopped equipment', 'maintenance', 'Check the stop and the affected jobs.'],
    delivery: ['in orders waiting on a late delivery', 'supply', 'Confirm the supplier’s arrival date.'],
    part: ['in orders waiting on materials', 'supply', 'Verify stock and open purchases before reordering.'],
    late: ['in orders waiting on late work', 'production', 'Check the schedule and remaining steps.'],
    missing: ['in orders with a production gap', 'orders', 'Review the missing work against stock.'],
    ship: ['in orders ready to ship', 'orders', 'Confirm availability before dispatch.']
  };
  const candidates = (state.summary?.needs || []).filter(n => Object.hasOwn(kinds, n.kind) &&
    Number.isSafeInteger(n.money) && n.money > 0 && (n.kind === 'owed' ? n.invoices?.length : n.orders?.length));
  const issue = candidates.sort((a, b) => Number(a.kind === 'ship') - Number(b.kind === 'ship') || b.money - a.money)[0];
  if (!issue) return null;
  const [heading, app, check] = kinds[issue.kind];
  const ids = issue.kind === 'owed' ? issue.invoices : issue.orders;
  return { heading, app, check, cents: issue.money, ids, label: issue.kind === 'owed' ? 'Invoices' : 'Orders',
    reason: issue.customer || issue.machine || issue.material || issue.product || '', since: issue.since };
}

function exposurePanel(state) {
  const issue = homeExposure(state);
  if (!issue || !state.company?.currency) return null;
  return h('section', { class: 'home-pilot exposure', 'aria-label': 'Money in the records' },
    h('h2', {}, money(issue.cents) + ' ' + issue.heading),
    h('p', {}, [issue.reason, issue.since && 'Since ' + issue.since, issue.check].filter(Boolean).join(' · ')),
    h('details', {}, h('summary', {}, 'How do we know?'),
      h('p', {}, issue.label + ' · ' + issue.ids.join(', ')),
      h('p', { class: 'dim' }, 'Recorded face value. Several problems may affect the same order, so amounts are never added across causes. Actual losses and recoveries are unknown.')),
    h('button', { type: 'button', class: 'home-send', onclick: () => launch(issue.app) }, 'Review ' + issue.label.toLowerCase()));
}

function homeOpportunity(state) {
  if (!state.company) return null;
  const customers = state.customers?.length || 0, orders = state.orders?.length || 0;
  if (customers) return {
    title: 'Help customer service answer calls from approved knowledge.',
    reason: `You have ${customers} customer records and ${orders} orders. These can provide context, not proof of how to resolve a support issue.`,
    data: 'Approved support tickets and resolutions, product manuals, current policies, customer and order records.',
    target: 'A source-linked suggested answer, with an escalation when the knowledge base cannot support it.',
    limitation: 'Live call transcription and phone integration are not connected by this pilot. Start with typed cases; test the integration separately.',
    task: 'Pilot a read-only customer service copilot on typed simulated customer calls. Match the customer and current issue to authorized customer and order records, approved support resolutions, manuals and current policies. Cite each relevant source, distinguish outdated or conflicting records, say when evidence is missing, and recommend escalation rather than inventing answers. Never contact a customer, change records, or share private data. Compare suggested answers against held-back resolved cases before deployment.'
  };
  if (state.materials?.length) return {
    title: 'Review stock shortages before they stop work.',
    reason: `Your records contain ${state.materials.length} materials. Start with the existing supply calculation, not a model.`,
    data: 'Accurate stock, usage, open purchase orders, supplier lead times and prices.',
    target: 'A replenishment proposal with the date, quantity and source records.',
    limitation: 'Missing lead times or stale counts can make a proposed quantity unreliable. A buyer approves any purchase.',
    app: 'supply'
  };
  return {
    title: 'Find the first workflow worth automating.',
    reason: 'There are not enough records here to recommend a particular department yet.',
    data: 'Your line of work, recurring tasks, and the time they take.',
    target: 'A ranked, testable proposal with costs and the connections it needs.',
    limitation: 'Until you supply your own numbers, estimated returns are assumptions.',
    app: 'industry'
  };
}
function homeInference(calls, input, output, localRate, cloudRate, inPrice, outPrice) {
  return { tokens: calls * (input + output), local: output / localRate, cloud: output / cloudRate,
    cost: calls * (input * inPrice + output * outPrice) / 1e6 };
}
// Explicitly selected, current agent-readable documents. No model, data export or business write.
function pilotEvaluation() {
  const panel = h('div', {}), status = h('div', { 'aria-live': 'polite' });
  const fields = h('div', {}), cases = [], chosen = new Map();
  const run = h('button', { type: 'button', class: 'home-send', disabled: true }, 'Run local evaluation');
  const add = h('button', { type: 'button', class: 'plain', disabled: true }, 'Add another case');
  const call = h('input', { maxLength: 1000, placeholder: 'Type the customer’s current question' });
  const reply = h('div', { 'aria-live': 'polite' });
  const get = h('button', { type: 'button', class: 'home-send', disabled: true }, 'Find supporting evidence');
  let scopeVersion = 0, evaluationVersion = 0, running = false;
  function invalidateEvaluation() {
    evaluationVersion++;
    status.replaceChildren();
  }
  function invalidateAnswer() {
    scopeVersion++;
    reply.replaceChildren();
    get.disabled = ![...chosen.values()].some(c => c.checked);
  }
  const drafts = h('textarea', { rows: 3, maxLength: 4803, spellcheck: false });
  drafts.oninput = call.oninput = invalidateAnswer;
  fields.oninput = invalidateEvaluation;
  get.onclick = () => lookup();
  async function lookup(nearby, focusIndex) {
    const documents = [...chosen].filter(([, c]) => c.checked).map(([id]) => id);
    if (!call.value.trim()) { reply.textContent = 'Enter the question first.'; return; }
    const version = ++scopeVersion, question = call.value.trim();
    get.disabled = true; reply.textContent = 'Looking locally…';
    try {
      const lines = drafts.value.trim() ? drafts.value.trim().split('\n') : undefined;
      const r = await api('/api/desk/pilot-suggest', { documents, question, nearby, drafts: lines });
      if (version !== scopeVersion || call.value.trim() !== question) return;
      const controls = [];
      const excerpts = r.sources.map((src, i) => {
        const { document, passage, start, end } = src, more = src.nearby;
        const toggle = h('button', { type: 'button', class: 'plain', 'aria-expanded': String(!!more),
          onclick: () => lookup(more ? undefined : { document, passage, start, end }, i) },
          more ? 'Show only the match' : 'Read nearby text');
        controls.push(toggle);
        const quote = more ? [more.more_before && '…', more.before, h('strong', {}, src.quote), more.after, more.more_after && '…'] : [src.quote];
        return h('blockquote', {}, h('div', { style: 'white-space:pre-wrap;overflow-wrap:anywhere' }, ...quote),
          h('p', { class: 'dim' }, src.name + ', page ' + src.page), toggle,
          more && h('p', { class: 'dim' }, !more.before && !more.after ? 'This is the entire page.' : 'Nearby text from the same page. Check the full policy for other conditions.'));
      });
      const handoff = documents.every(id => !chosen.get(id).localOnly) && h('details', {}, h('summary', {}, 'Use this lookup in a workflow'),
        h('p', {}, 'Pipe one question to the command. Review the excerpts before replying. The document permissions are checked each time.'),
        h('code', {}, './rattleos evidence --json ' + documents.map(id => '--document ' + id).join(' ') + ' < question.txt'),
        h('p', {}, 'For a trusted MCP client, start this local process from the same installation and company folder. The client can read excerpts from all selected documents. Company restrictions still apply.'),
        h('code', {}, './rattleos evidence --mcp ' + documents.map(id => '--document ' + id).join(' ')));
      const checks = (r.draft_checks || []).map((check, i) =>
        h('li', {}, 'Draft ' + (i + 1) + (check === 'exact' ? ' matches a quote.' : ' has no exact match.')));
      reply.replaceChildren(h('p', {}, r.message), checks.length ? h('ul', {}, ...checks) : '', ...excerpts, h('p', { class: 'dim' }, 'Local lookup · No model calls'));
      if (handoff) reply.append(handoff);
      if (focusIndex !== undefined) (controls[focusIndex] || get).focus();
    } catch (e) { if (version === scopeVersion) reply.textContent = e.message; }
    finally { if (version === scopeVersion) get.disabled = false; }
  }
  function row() {
    if (cases.length >= 30) return;
    const question = h('textarea', { rows: 2, maxLength: 1000, placeholder: 'A held-back customer question' });
    const expected = h('textarea', { rows: 2, maxLength: 1200, placeholder: 'Exact supporting quotation; blank if unavailable' });
    const source = h('select', {}, h('option', { value: '' }, 'No expected source'));
    const item = { question, expected, source };
    const block = h('fieldset', {}, h('legend', {}, 'Test case'), h('label', {}, 'Question', question),
      h('label', {}, 'Expected evidence', expected), h('label', {}, 'Expected source', source),
      h('button', { type: 'button', class: 'plain', onclick: () => {
        if (cases.length === 1) return; cases.splice(cases.indexOf(item), 1); block.remove(); invalidateEvaluation(); add.disabled = running;
      } }, 'Remove case'));
    cases.push(item); fields.append(block); invalidateEvaluation(); updateSources(); add.disabled = cases.length >= 30;
  }
  function updateSources() {
    invalidateAnswer();
    const options = [...chosen].filter(([, c]) => c.checked).map(([id, c]) => [id, c.name]);
    for (const { source } of cases) {
      const was = source.value;
      source.replaceChildren(h('option', { value: '' }, 'No expected source'),
        ...options.map(([id, name]) => h('option', { value: String(id) }, name)));
      source.value = options.some(([id]) => String(id) === was) ? was : '';
    }
    run.disabled = running || !options.length;
  }
  const load = h('button', { type: 'button', class: 'plain', onclick: async () => {
    panel.replaceChildren(); chosen.clear(); updateSources();
    invalidateEvaluation(); add.disabled = true;
    load.disabled = true; status.textContent = 'Checking available documents…';
    try {
      const data = await api('/api/desk/documents');
      const rows = data.rows.filter(d => !d.replaced && d.pages > 0 && d.apps.includes('agents'));
      panel.replaceChildren(); chosen.clear();
      for (const d of rows) {
        const check = h('input', { type: 'checkbox', onchange: () => { invalidateEvaluation(); updateSources(); } });
        check.name = d.name; check.localOnly = d.stays !== false; chosen.set(d.id, check);
        panel.append(h('label', { class: 'tick' }, check, d.name));
      }
      status.textContent = rows.length ? 'Select the approved reference documents. Do not include held-back answers as documents.' : 'No current documents are available to Agents. Bring in approved knowledge and grant local agent read access first.';
      if (!cases.length) row(); updateSources(); add.disabled = !rows.length;
    } catch (e) { status.textContent = e.message; } finally { load.disabled = false; }
  } }, 'Choose approved documents');
  add.onclick = row;
  run.onclick = async () => {
    const selected = [...chosen].filter(([, c]) => c.checked).map(([id]) => id);
    const data = cases.map(c => ({ question: c.question.value.trim(), expected: c.expected.value.trim(), document: c.source.value ? Number(c.source.value) : null }));
    if (!selected.length || selected.length > 40 || data.some(c => !c.question || Boolean(c.expected) !== Boolean(c.document))) {
      status.textContent = 'Choose 1–40 documents; each case needs a question and either both an expected quotation and its source, or neither.'; return;
    }
    const version = ++evaluationVersion;
    running = run.disabled = load.disabled = add.disabled = true;
    status.textContent = 'Evaluating locally…';
    try {
      const r = await api('/api/desk/pilot-evaluate', { documents: selected, cases: data });
      if (version !== evaluationVersion) return;
      status.replaceChildren(h('h3', {}, 'Measured knowledge readiness'),
        h('p', {}, `Relevant source in top three: RattleOS ${r.retrieval_hits}/${r.answerable}; BM25 ${r.bm25_hits}/${r.answerable}. Supported extractive answers: ${r.supported}/${r.answerable}. No-evidence abstentions: ${r.abstained}/${r.unanswerable}.`),
        h('p', {}, `95th percentile local search: ${r.p95_ms.retrieval_ms} ms; answer extraction: ${r.p95_ms.answer_ms} ms. ${r.review} cases need review.`),
        h('p', { class: 'dim' }, r.scope),
        ...r.cases.map(c => h('details', {}, h('summary', {}, c.verdict + ' — ' + c.question),
          h('p', {}, c.answer), ...c.sources.map(src => h('p', {}, `${src.name}, page ${src.page}: ${src.quote}`)))));
    } catch (e) { if (version === evaluationVersion) status.textContent = e.message; }
    finally {
      running = load.disabled = false;
      add.disabled = cases.length >= 30;
      run.disabled = ![...chosen.values()].some(c => c.checked);
    }
  };
  return h('details', { class: 'pilot-eval' }, h('summary', {}, 'Test knowledge readiness before deployment'),
    h('p', {}, 'Use questions that were not used to configure the workflow. Include missing-answer and conflicting-policy cases. This measures local evidence lookup, not AI answer quality. Nothing runs until you choose documents and start the test.'),
    load, panel, h('details', {}, h('summary', {}, 'Try a typed customer question'),
      h('p', { class: 'dim' }, 'Local source lookup only. No microphone, call connection, synthesis or customer contact.'),
      h('label', {}, 'Customer question', call),
      h('details', {}, h('summary', {}, 'Check proposed replies'),
        h('label', {}, 'Drafts to compare', drafts),
        h('p', { class: 'dim' }, 'Paste up to four replies, one per line. Each is compared with full retrieved quotes. Agreement alone proves nothing. Nothing is sent.')),
      get, reply),
    fields, add, run, status);
}
function homePilot(pilot, state) {
  const parts = [h('p', { class: 'dim' }, pilot.reason),
    h('p', {}, pilot.target),
    h('details', {}, h('summary', {}, 'What it needs and where it can fail'),
      h('p', {}, pilot.data), h('p', {}, pilot.limitation))];
  if (pilot.task) {
    const specs = [['Cases per month', 1000, 0, 1], ['Input tokens per case', 3000, 0, 1],
      ['Output tokens per case', 120, 0, 1], ['Local output tokens/sec', 15, 1, 1],
      ['Cloud output tokens/sec', 60, 1, 1], ['Cloud input $/million tokens', 1, 0, .01],
      ['Cloud output $/million tokens', 5, 0, .01], ['Current minutes per case', 8, 0, .1], ['Assisted minutes per case', 5, 0, .1]];
    const result = h('div', { 'aria-live': 'polite' });
    const fields = specs.map(([label, value, min, step]) => {
      const field = h('input', { type: 'number', value, min, max: 100000000, step, oninput: () => calculate() });
      return { field, label: h('label', {}, label, field) };
    });
    function calculate() {
      const values = fields.map(({ field }) => field.valueAsNumber);
      if (fields.some(({ field }) => !field.validity.valid || !Number.isFinite(field.valueAsNumber))) {
        result.textContent = 'Enter valid nonnegative values and positive token rates.'; return;
      }
      const m = homeInference(...values), seconds = n => n.toFixed(1) + ' s';
      const hours = values[0] * (values[7] - values[8]) / 60;
      result.replaceChildren(h('dl', { class: 'pilot-compare' },
        h('dt', {}, 'Search only'), h('dd', {}, 'No model tokens. Fast lookup; no synthesized answer.'),
        h('dt', {}, 'Local model'), h('dd', {}, `${seconds(m.local)} output generation. No API fee; hardware and electricity still cost money. Accuracy and concurrency must be tested.`),
        h('dt', {}, 'Paid cloud model'), h('dd', {}, `${seconds(m.cloud)} output generation; $${m.cost.toFixed(2)} / month in example token fees. Network, privacy, provider availability and limits apply.`)),
        h('p', {}, `Example labor impact: ${Math.abs(hours).toFixed(1)} hours ${hours >= 0 ? 'saved' : 'added'} per month before review and integration work.`),
        h('p', { class: 'dim' }, `${m.tokens.toLocaleString()} tokens/month. Illustrative rates, not measured or provider quotes. Excludes speech, retrieval, input processing, queues, retries, hosting and integration. Use held-back calls to measure end-to-end P95 latency and answer correctness.`));
    }
    calculate();
    parts.push(pilotEvaluation(), h('details', {}, h('summary', {}, 'Compare free, local and paid inference'),
      h('p', {}, 'Pilot first with resolved cases withheld from the knowledge base. Measure time to first usable suggestion, full response latency, source accuracy, wrong advice and escalation rate before using it on calls.'),
      h('p', { class: 'dim' }, 'Adjust the workload and rates before deciding. A free hosted tier can have quotas, data restrictions and no latency guarantee.'),
      h('div', { class: 'pilot-fields' }, fields.map(f => f.label)), result,
      h('p', {}, 'When you are ready, compare real models on checked questions in Best setup. Review measured consumption and response times in AI cost and speed. Your questions and documents stay local unless you explicitly allow a remote test.'),
      h('div', { class: 'pilot-other' }, h('button', { type: 'button', class: 'plain', onclick: () => launch('tune', { at: 'questions' }) }, 'Compare actual models'),
        h('button', { type: 'button', class: 'plain', onclick: () => launch('traces') }, 'See measured AI cost and speed'))));
  }
  const other = [
    pilot.app !== 'supply' && state.materials?.length && ['Prevent stock shortages', () => launch('supply')],
    state.invoices?.length && ['Find invoices that need follow-up', () => launch('invoices')],
    state.machines?.length && ['Find recurring equipment stops', () => launch('maintenance')],
    pilot.app !== 'industry' && ['Find more ideas for your industry', () => launch('industry')]
  ].filter(Boolean);
  return h('section', { class: 'home-pilot' }, h('h2', {}, pilot.title), ...parts,
    h('button', { type: 'button', class: 'home-send', onclick: () => pilot.task ? launch('agents', { task: pilot.task }) : launch(pilot.app) },
      pilot.task ? 'Prepare a read-only pilot' : 'Review the opportunity'),
    other.length > 0 && h('details', {}, h('summary', {}, 'Other opportunities'),
      h('div', { class: 'pilot-other' }, other.map(([label, go]) => h('button', { type: 'button', class: 'plain', onclick: go }, label)))));
}
// The first screen describes useful business outcomes, not the internal components that implement them.
function homeGoals(state) {
  const actions = [
    ['Monthly findings from emails', 'Choose people and a month; consolidate their reports.', () => launch('mailreport')],
    ['Make a ticketing system', 'Track requests, owners, urgency and resolution.', () => tell('Make a ticketing system')],
    ['Automate repetitive work', 'Build a workflow from a recurring business problem.', () => launch('builder')],
    ['Build a customer-service agent', 'Prepare a source-backed assistant with read-only access.', () => launch('agents', { task: 'Prepare a read-only customer service assistant. Use approved knowledge and cite sources; escalate when unsure. Never send messages or change records.' })],
    ['Build an MCP tool', 'Generate and test a local read-only data tool.', () => launch('mcpdraft')],
    ['Forecast demand or check order risk', 'Test a prediction on past records before relying on it.', () => launch('predictions')],
    ['Find opportunities for AI', 'Identify useful projects based on the company and its industry.', () => launch('industry')]
  ];
  return h('section', { class: 'home-goals', 'aria-label': 'Start with a business outcome' },
    h('h2', {}, 'Start with an outcome'),
    h('div', { class: 'goal-list' }, actions.map(([title, detail, go]) =>
      h('button', { type: 'button', onclick: go, 'aria-label': title }, h('b', {}, title), h('small', {}, detail)))));
}
// Check uncertain outcomes first. No approval or automatic retry from Home.
function attentionLine({ uncertain, decisions, stopped } = {}) {
  if (uncertain) return uncertain === 1 ? 'Check one unconfirmed action before retrying.' : 'Check ' + uncertain + ' unconfirmed actions before retrying.';
  if (stopped) return 'All AI work is paused.';
  if (decisions) return decisions === 1 ? 'One decision needs you.' : decisions + ' decisions need you.';
  return '';
}

function draftPrompt() {
  const notes = h('textarea', { rows: 4, maxLength: 4000, spellcheck: false, autocomplete: 'off' });
  const status = h('p', { 'aria-live': 'polite' });
  const panel = h('details', { class: 'prompt-notes' }, h('summary', {}, 'Draft by voice or keyboard'),
    h('label', {}, 'Work notes', notes),
    h('p', {}, 'Dictate in short turns or type. Review the draft before you move it to the command field.'),
    h('button', { type: 'button', class: 'plain', onclick: () => {
      if (hear.why) { status.textContent = hear.why; return; }
      if (hear.on || hear.starting) return;
      notes.focus();
      listen();
    } }, 'Dictate a note'),
    h('button', { type: 'button', class: 'plain', onclick: () => {
      const text = notes.value.trim().replace(/\s*\n\s*/g, ' ');
      if (!text) { status.textContent = 'Add a note first.'; return; }
      const next = [need.value.trim(), text].filter(Boolean).join(' ');
      if (next.length > need.maxLength) { status.textContent = 'Shorten the combined request to 4,000 characters.'; return; }
      need.value = next; notes.value = ''; status.textContent = ''; panel.open = false;
      need.dispatchEvent(new Event('input', { bubbles: true })); need.focus();
    } }, 'Add to command'),
    h('button', { type: 'button', class: 'plain', onclick: () => { notes.value = ''; status.textContent = ''; notes.focus(); } }, 'Clear notes'), status);
  notes.oninput = () => { status.textContent = notes.value.length > notes.maxLength ? 'Shorten these notes to 4,000 characters.' : ''; };
  return panel;
}

function home() {
  pins.load(); if ($('front').children.length) { under(); return index(); }
  talk.turns = h('div', { class: 'turns', 'aria-live': 'polite' });
  const speak_ = h('button', { type: 'button', class: 'speak', 'aria-label': 'Speak', title: 'Speak, or hold the space bar', onpointerdown: e => e.preventDefault(), onclick: () => { need.focus(); if (hear.why) return toast(hear.why, true); hear.on ? finish() : listen(); } }, icon('M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5.500 11a6.500 6.500 0 0 0 13 0M12 17.500V21'));
  // The day comes first, as a person would say it. The field to ask in stands below it.
  talk.today = h('section', { id: 'today', hidden: true });
  talk.attention = h('button', { type: 'button', hidden: true, class: 'attention', onclick: () => launch('work') });
  const pilot = homeOpportunity(S);
  $('front').replaceChildren(h('form', { onsubmit: e => { e.preventDefault(); const near = near4(), text = need.value.trim(), one = near[talk.at] || near.find(r => r.name.toLowerCase() === text.toLowerCase()); if (!text) return; if (one) { need.value = ''; under(); return one.go(); } tell(text); } }, need, h('button', { type: 'submit', class: 'home-send', 'aria-label': 'Ask or prepare action' }, 'Go'), speak_), talk.attention, draftPrompt(), talk.turns, talk.today, ...[exposurePanel(S)].filter(Boolean), homeGoals(S), ...[pilot && homePilot(pilot, S)].filter(Boolean), h('div', { id: 'under', 'aria-label': 'Suggestions' }));
  under(); index(); if (document.body.classList.contains('bare') && document.activeElement === document.body) need.focus({ preventScroll: true }); setInterval(() => { if (!document.hidden && document.body.classList.contains('bare')) { index(); if (pins.all.length) pins.load(); } }, 30000);
}
// What was tested when RattleOS started, and is tested again while it runs. Only what needs a person has a colour.
async function index() {
  const request = talk.indexRequest = (talk.indexRequest || 0) + 1;
  let d; try { d = await api('/api/desk/front'); } catch {
    if (request === talk.indexRequest) talk.attention.hidden = true;
    return;
  }
  if (request !== talk.indexRequest) return;
  const attention = attentionLine(d.attention);
  talk.attention.hidden = !attention;
  talk.attention.textContent = attention ? attention + ' Review AI work' : '';
  const open_ = d.parts.filter(p => p.state !== 'ok'), first = S.summary?.needs?.[0], news = first && problem(null, first);
  // The day in a sentence, before anything else.
  talk.today.hidden = !news; document.body.classList.toggle('told', !!news); need.placeholder = 'Describe the work you want done'; need.setAttribute('aria-label', need.placeholder);
  if (news && talk.today.dataset.said !== news.head + news.text) { talk.today.dataset.said = news.head + news.text; talk.today.replaceChildren(h('h1', {}, news.head), h('p', {}, news.text), h('button', { type: 'button', class: 'primary', onclick: () => launch('overview') }, 'See what to do')); under(); }
  $('index').replaceChildren(...open_.filter(p => !news || p.app !== 'overview').map(p => h('button', { class: 'bad', onclick: () => launch(p.app, p.go || undefined) }, h('span', {}, p.name), h('span', {}, p.said))), h('button', { title: d.parts.filter(p => p.state === 'ok').map(p => `${p.name}: ${p.said}`).join('\n'), onclick: () => launch('health') }, h('span', {}, open_.length ? 'Everything else' : 'Everything'), h('span', {}, 'View health checks')));
}
function settle() { if (talk.busy) return toast('Wait for the current request to finish.'); clearInterval(talk.timer); if (talk.run?.busy) api('/api/desk/agents', { do: 'stop' }).catch(() => {}); if (talk.pending) api('/api/desk/confirm', { id: talk.pending, yes: false }).catch(() => {}); Object.assign(talk, { before: null, options: null, into: null, pending: null, run: null }); talk.turns.replaceChildren(); document.body.classList.remove('talking'); under(); need.focus(); }

/* One thing that was said, and what came of it */
async function tell(text, aloud_) {
  if (talk.busy) return toast('Wait for the current request to finish.');
  talk.busy = true;
  need.value = ''; talk.last = text; talk.at = -1; under(); document.body.classList.add('talking');
  const out = h('div', { class: 'out' }), root = h('article', {}, h('h2', {}, text), out), show = (...x) => { out.replaceChildren(...x.flat(3).filter(x => x != null && x !== false)); if (root.parentNode) root.scrollIntoView({ block: root.offsetHeight > root.parentNode.clientHeight ? 'start' : 'end' }); }, told = words => { if (aloud_) speak(words); };
  talk.turns.append(root); show(h('p', { class: 'dim' }, 'Looking…')); need.focus();
  try {
    if (/^(undo|take (it|that) back)( that| it| please)*[.!]?$/i.test(text)) { const last = undoable; undoable = []; if (!last.length) return show(h('p', {}, 'There is nothing to take back.')); await takeBack(last); return show(h('p', {}, 'Taken back.')); }
    const { before, options, into, pending } = talk; Object.assign(talk, { options: null, into: null });
    const say = (words, more) => api('/api/desk/say', { text: words, context: { waiting: !!pending, options, before }, ...more });
    let a = into ? await say(text, { into }) : null; if (a?.kind !== 'do') a = await say(text);
    if (pending && ['yes', 'no'].includes(a.kind)) return await talk.decide(a.kind === 'yes', show, told);
    if (pending && talk.pending === pending) { talk.pending = null; await api('/api/desk/confirm', { id: pending, yes: false }).catch(() => {}); }
    await answerTo(a, text, show, told);
  } catch (e) { show(h('p', { class: 'bad' }, e.message)); } finally { talk.busy = false; }
}
async function answerTo(a, text, show, told) {
  if (a.kind === 'answer') { const r = await api('/api/desk/answer', { text: a.text }); talk.before = { ask: text, answer: a.say }; show(replies(r, text)); return told(a.say); }
  if (a.kind === 'do') return proposed(a, show, told);
  if (a.kind === 'agent') return agentHere(a, text, show, told);
  if (a.kind === 'choose' || a.kind === 'more') {
    const words = a.question || a.say; talk.options = a.options || null; if (a.kind === 'more' && a.then?.kind === 'do') talk.into = { name: a.then.name, arguments: a.then.arguments, field: a.field };
    show(h('h1', {}, words), a.options && h('div', { class: 'ends' }, a.options.map(o => button(o.label, async () => { if (talk.options !== a.options || talk.busy) return toast('This choice is no longer current.'); talk.busy = true; talk.options = null; try { await answerTo(o.then.kind === 'do' ? await api('/api/desk/say', { text: '1', context: { options: [{ label: '1', then: o.then }] } }) : o.then, text, show, told); } catch (e) { show(h('p', { class: 'bad' }, e.message)); } finally { talk.busy = false; } }, '')))); return told(words);
  }
  if (a.kind === 'ask') { show(h('p', {}, 'The Assistant looks at it.')); return launch('assistant', a.text || text); }
  if (a.kind === 'solve' || a.kind === 'industry') { show(h('p', {}, a.kind === 'solve' ? 'This is worth building once, so that it runs by itself. The Builder has it.' : 'Where AI pays has it.')); return a.kind === 'solve' ? solveFor(a.text || text) : launch('industry', { text: a.text || text }); }
  if (a.kind === 'help' || a.kind === 'yes' || a.kind === 'no') return show(h('h1', {}, a.kind === 'help' ? a.say || 'I didn’t get that.' : 'There is nothing to decide right now.'), h('div', { class: 'ends' }, tries().map(t => button(t, () => tell(t), ''))));
  show(h('p', {}, a.kind === 'open' && APPS[a.app] ? `Opening ${APPS[a.app].name}.` : a.say || 'Done.')); return perform(a, text, false);
}
// A change is shown whole, and nothing happens before the yes.
function proposed(a, show, told) {
  if (!a.id) { show(h('h1', {}, a.say)); return told(a.say); }
  talk.pending = a.id; const decide = async (yes, show_ = show, told_ = told) => {
    if (talk.pending !== a.id) return show_(h('p', {}, 'This request is no longer current. Ask again if you still need it.'));
    talk.pending = null; const r = await api('/api/desk/confirm', { id: a.id, yes }); let ownUndo = null;
    if (yes) { ownUndo = undoable = ways(r.all); await refresh(); }
    talk.before = null;
    show(h('p', {}, `${a.label}: ${yes ? 'yes' : 'no'}.`));
    show_(h('h1', {}, yes ? r.done : 'Nothing was changed.'), ownUndo?.length > 0 && h('div', { class: 'ends' }, button('Undo', async () => {
      if (undoable !== ownUndo || talk.busy) return toast('This undo is no longer current. Review the records.');
      talk.busy = true; undoable = [];
      try { await takeBack(ownUndo); show_(h('p', {}, 'Taken back.')); }
      catch (e) { show_(h('p', { class: 'bad' }, e.message)); }
      finally { talk.busy = false; }
    }, ''))); told_(yes ? r.done : 'Nothing was changed.'); };
  talk.decide = decide;
  const tap = yes => async () => {
    if (talk.busy) return toast('Wait for the current request to finish.');
    talk.busy = true;
    try { await decide(yes); } catch (e) { show(h('p', { class: 'bad' }, e.message)); }
    finally { talk.busy = false; need.focus(); }
  };
  show(h('h1', {}, `${a.label}?`), asked(a.touched, a.details), h('div', { class: 'ends' }, button('Yes, do it', tap(true), 'main'), button('No', tap(false), ''))); told(`${a.label}. Yes or no?`);
}
// The facts stand there at once. The agent reads them and what else it may, says what it thinks, and is gone.
async function agentHere(a, text, show, told) {
  const found = a.facts.map(f => { const sum = v => v == null ? '' : f.unit === 'money' ? money(v) : `${v.toLocaleString()} ${f.unit}`; return h('section', { class: 'found' }, h('p', {}, h('button', { class: 'plain', type: 'button', onclick: () => launch(f.window) }, f.label), h('span', { class: 'dim' }, `${f.of.toLocaleString()}${f.since ? ` since ${day(f.since)}` : ''}`)), h('table', {}, h('tbody', {}, f.most.map(([what, times, much]) => h('tr', {}, h('td', {}, what), h('td', { class: 'num' }, times ? times === 1 ? 'once' : `${times} times` : ''), h('td', { class: 'num' }, sum(much))))))); });
  // What stands out in the records is said at once. Reading more into it can take a model a while.
  const [top] = a.facts, most = top?.most[0], plain = most && most[1] > 1 && top.of > most[1] ? `${capital(most[0])}, ${most[1]} of ${top.of} times${top.since ? ` since ${day(top.since)}` : ''}.` : null;
  const facts_ = found.length > 0 && [plain && h('h1', {}, plain), h('div', { class: 'founds' }, found)], state = h('p', { class: 'dim' }), words = h('div', { class: 'verdict' }), acts = h('div', { class: 'ends' });
  if (a.stopped) return show(facts_, h('p', {}, 'All AI is stopped, so this is what the records say.'), h('div', { class: 'ends' }, button('Let AI work again', () => halt(false), '')));
  if (!a.models.length) {
    // The records come first. Then what a model would add, and which one suits this computer.
    const more = await api('/api/desk/advice').catch(() => null), load = async id => { try { await api('/api/desk/pulls', { name: id }); launch('connections', { at: 'here' }); } catch (e) { toast(e.message, true); } };
    return show(facts_ || h('h1', {}, 'The records don’t say.'), h('p', {}, found.length ? 'That is what your records say. A model could read more into it.' : 'A model could read your documents and records for this.'), more && advised(more, load), h('div', { class: 'ends' }, button('Build something for it', () => solveFor(text), '')));
  }
  const reads = [...a.reads.map(r => r.label.toLowerCase()), a.documents.length && 'your documents'].filter(Boolean); show(facts_, words, state, acts); state.textContent = 'Starting…';
  if (talk.run?.busy) await api('/api/desk/agents', { do: 'stop' });
  let run; for (let n = 0; ; n++) try { ({ run } = await api('/api/desk/agents', { do: 'spawn', text, before: talk.before })); break; } catch (e) { if (n > 20 || !/still working/.test(e.message)) throw e; await new Promise(r => setTimeout(r, 200)); }
  const mine = run.id, began = Date.now(); clearInterval(talk.timer); let asking = false;
  const paint = () => {
    talk.run = run; const passed = Math.round((Date.now() - began) / 1000), open = !run.busy && OPEN_ENDS[run.end]; words.textContent = run.answer || ''; words.classList.toggle('bad', !!run.failed);
    state.textContent = run.busy ? `${run.answer ? 'Writing' : run.queued ? 'Waiting until the model is free' : reads.length ? `Reading ${list3(reads)}` : 'Thinking'}… ${passed > 3 ? `${passed} s. ` : ''}It can’t change anything.` : [open, `${run.model}, ${Math.round(run.took || passed)} s.`].filter(Boolean).join('. ');
    const key = run.busy ? 'busy' : 'done'; if (acts.dataset.key === key) return; acts.dataset.key = key;
    acts.replaceChildren(...run.busy ? [button('Stop', () => api('/api/desk/agents', { do: 'stop' }).catch(() => {}), '')] : [button('Build this for good', () => solveFor(text), run.failed ? '' : 'main'), ...(run.failed ? [button('Ask the Assistant', () => launch('assistant', text), '')] : [])]);
    if (!run.busy) { clearInterval(talk.timer); if (!run.failed) { talk.before = { ask: text, answer: run.answer.slice(0, 1500) }; told(run.answer); } }
  };
  paint(); talk.timer = setInterval(async () => { if (asking) return; asking = true; try { const got = (await api('/api/desk/agents', { do: 'run' })).run; if (!got || got.id !== mine) { clearInterval(talk.timer); state.textContent = 'Another agent took over. Ask again if you still need this.'; } else { const grew = got.answer !== run.answer; run = got; paint(); if (grew) words.scrollIntoView({ block: 'nearest' }); } } catch (e) { state.textContent = e.message; } finally { asking = false; } }, 400);
}
// The picture answers the pointer a little, as a view through a window does.
function scenery() { if ($('scenes').children.length) return paintScene(); $('scenes').replaceChildren(...['hall', 'day', 'servers'].map(art => h('i', { 'data-scene': art, style: `background-image:url(/art/${art}.jpg)` }))); paintScene(); }
function paintScene() { const art = look.wallpaper === 'servers' ? 'servers' : look.theme === 'light' ? 'day' : 'hall'; document.documentElement.dataset.scene = art; for (const e of $('scenes').children) e.classList.toggle('on', e.dataset.scene === art); }
if (!calm) addEventListener('pointermove', e => { if (e.target.closest?.('.win')) return; const s = $('scenes').style; s.setProperty('--x', (e.clientX / innerWidth - .5) * -14 + 'px'); s.setProperty('--y', (e.clientY / innerHeight - .5) * -8 + 'px'); }, { passive: true });
