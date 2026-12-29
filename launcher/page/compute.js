'use strict';
/* Compute: what a model needs, what a server really does, and what machines there are */
// Compare decimal meter registers at their displayed precision. Never infer resource use from bits or tokens.
function meterInterval(start, end, hours, limit = '') {
  function reading(raw) {
    if (!/^\d{1,12}(?:\.\d{1,3})?$/.test(raw)) throw Error('Use nonnegative readings with up to 12 digits and three decimal places.');
    const [whole, fraction = ''] = raw.split('.');
    return Number(whole) * 1000 + Number(fraction.padEnd(3, '0'));
  }
  const used = reading(end) - reading(start);
  if (used < 0) throw Error('The closing reading is lower. Check the meter, units and any reset before comparing.');
  if (!/^\d{1,6}(?:\.\d{1,3})?$/.test(hours) || Number(hours) <= 0) throw Error('Enter a positive duration in hours, with up to three decimal places.');
  return { total: used / 1000, average: used / (1000 * Number(hours)), difference: limit === '' ? null : (used - reading(limit)) / 1000 };
}

function compute(w) {
  const front = standing(w, { label: 'Compute' }); let timer, planned; const saved = key => JSON.parse(localStorage.getItem(key) || '{}');
  const field = (label, props, kind = '') => { const i = props.choices ? h('select', {}, props.choices.map(([v, t]) => h('option', { value: v, selected: v === props.value }, t))) : h('input', { spellcheck: false, autocomplete: 'off', ...props }); return [i, h('label', { class: kind }, label, i)]; };
  const n = (v, d = 1) => v == null ? '–' : v.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d }), gb = v => n(v / 1e9);
  function planner() {
    const kept = JSON.parse(localStorage.getItem('plan') || '{}'), info = h('div', { class: 'spec', hidden: true }), out = h('div', { class: 'scroll' }), files = h('div', { class: 'files', hidden: true }), inputs = {}; let found, picked;
    const make = (key, label, props, kind) => { const [i, l] = field(label, { value: kept[key] ?? props.value, ...props, ...(kept[key] != null ? { value: kept[key] } : {}) }, kind); inputs[key] = i; i.addEventListener('change', go); return l; };
    const whole = { type: 'number', min: 1, required: true }, form = h('form', { class: 'knobs', onsubmit: e => { e.preventDefault(); go(); } },
      make('model', 'Model on Hugging Face', { value: 'Qwen/Qwen3-32B', required: true }, 'long'), make('prompt', 'Prompt tokens', { ...whole, value: 4096 }), make('output', 'Output tokens', { ...whole, value: 512 }), make('concurrency', 'At once', { ...whole, value: 32 }),
      make('ttft_ms', 'TTFT target, ms', { type: 'number', min: .1, step: 'any', value: 500 }), make('itl_ms', 'ITL target, ms', { type: 'number', min: .01, step: 'any', value: 25 }), make('weights', 'Weights', { choices: [['published', 'As published'], ['bf16', 'BF16'], ['fp8', 'FP8'], ['int4', '4-bit']] }), make('kv', 'KV cache', { choices: [['bf16', 'BF16'], ['fp8', 'FP8']] }),
      make('utilization', 'Memory share', { type: 'number', min: .1, max: 1, step: .01, value: .9 }), make('reserve_gb', 'Reserve, GB/GPU', { type: 'number', min: 0, max: 64, step: .5, value: 2 }), make('watts', 'Most W/GPU', { type: 'number', min: 1, value: 1200 }), h('button', { class: 'do main' }, 'Plan'));
    const ask = () => Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.type === 'number' ? Number(i.value) : i.value.trim()]));
    async function go() { if (!form.reportValidity()) return; const body = ask(); localStorage.setItem('plan', JSON.stringify(body)); files.hidden = true; picked = null; if (!found) out.replaceChildren(h('p', { class: 'none' }, 'Reading the model’s config from Hugging Face…')); try { found = await api('/api/desk/capacity', body); } catch (e) { found = null; info.hidden = true; return out.replaceChildren(h('p', { class: 'none bad', role: 'alert' }, e.message)); } paint(); }
    function paint() {
      const m = found.model, fact = (k, v) => h('span', {}, `${k} `, h('b', {}, v)); info.hidden = false;
      info.replaceChildren(fact('Commit', m.revision.slice(0, 12)), fact('Parameters', `${n(m.params / 1e9)} B`), fact('On disk', `${gb(m.stored)} GB`), fact('Layers', m.layers), fact('Attention', m.attention), m.experts ? fact('Experts', `${m.used} of ${m.experts}`) : '', fact('Precision', m.precision), fact('Context', m.context.toLocaleString()), fact('KV cache per request', `${n(found.each / 1e9, 2)} GB`), ...m.notes.map(t => h('span', { class: 'bad' }, t)));
      const rows = found.rows, table = grid([['Hardware', r => h('a', { href: r.source, target: '_blank', rel: 'noreferrer noopener', title: 'The maker’s own figures', style: 'color:inherit' }, r.name), 'main'], ['GPUs', r => r.count, 'num'], ['Weights', r => gb(r.weights), 'num'], ['KV + reserve', r => gb(r.usable - r.weights - r.spare), 'num'], ['Spare', r => h('span', { class: r.spare < 0 ? 'bad' : '' }, gb(r.spare)), 'num edge'], ['Most at once', r => r.most == null ? '–' : r.most.toLocaleString(), 'num'],
        ['TTFT ≥', r => r.ttft_ms == null ? '–' : `${n(r.ttft_ms)} ms`, 'num'], ['ITL ≥', r => `${n(r.itl_ms, 2)} ms`, 'num'], ['Tokens/s ≤', r => n(r.rate, 0), 'num'], ['Limit', r => r.bound === 'memory' ? 'Bandwidth' : 'Compute'], ['Rated GPU power', r => r.watts ? `${n(r.watts / 1000)} kW` : '–', 'num'], ['Kernel', r => r.ok ? mark('ok', 'Fits') : mark('bad', `No: ${r.why}`)], ['', r => r.memory && button('Files', () => write(r)), 'acts']], rows, r => r.memory && write(r));
      out.replaceChildren(table, h('p', { class: 'none' }, 'GB are per GPU. Each row uses the fewest GPUs that meet both targets. Times are floors and throughput is a ceiling, from peak bandwidth and peak dense BF16 rate, with nothing for the network or the engine. A dash means that the maker doesn’t publish the figure. Measure before you buy.'));
      out.mark = r => rows.forEach((x, i) => table.tBodies[0].rows[i].classList.toggle('picked', x === r));
    }
    async function write(r) {
      let made; try { made = await api('/api/desk/emit', { ...ask(), hardware: r.id, count: r.count }); } catch (e) { return toast(e.message, true); } picked = r; out.mark(r); const names = Object.keys(made), nav = h('nav'), text = h('pre', { tabIndex: 0 }); let on = names[0];
      const pick = id => { on = id; text.textContent = made[id]; nav.replaceChildren(...names.map(x => h('button', { 'aria-selected': String(x === on), onclick: () => pick(x) }, x))); }; pick(on);
      files.replaceChildren(nav, h('div', {}, h('header', {}, h('span', { class: 'dim', style: 'flex:1' }, `${r.count} × ${r.name}. Nothing here has been started or bought.`), button('Copy', () => copy(made[on])), button('Save', () => save(on, made[on])), button('Close', () => { files.hidden = true; out.mark(null); })), text)); files.hidden = false;
    }
    go(); return [form, info, out, files];
  }
  function tester() {
    const kept = JSON.parse(localStorage.getItem('test') || '{}'), out = h('div', { class: 'scroll' }), inputs = {}; const make = (key, label, props, kind) => { const [i, l] = field(label, { ...props, ...(kept[key] != null ? { value: kept[key] } : {}) }, kind); inputs[key] = i; return l; }, go = h('button', { class: 'do main' }, 'Start');
    const num = (value, min = 1) => ({ type: 'number', min, step: 'any', value, required: true }), rate = make('rate', 'Requests/s', num(1, .01)), flying = make('concurrency', 'At once', num(4)), form = h('form', { class: 'knobs', onsubmit: async e => { e.preventDefault(); const body = Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.type === 'number' ? Number(i.value) : i.value.trim()])); localStorage.setItem('test', JSON.stringify(body)); try { paint(await api('/api/desk/bench', go.textContent === 'Stop' ? { stop: true } : body)); watch(); } catch (x) { toast(x.message, true); } } },
      make('url', 'Server', { value: 'http://127.0.0.1:11434/v1', required: true }, 'long'), make('model', 'Model', { value: S.assistant?.models.find(m => !m.cloud)?.id || '', required: true }, 'mid'), make('mode', 'Load', { choices: [['closed', 'Closed: fixed number at once'], ['open', 'Open: fixed rate, Poisson']] }, 'mid'), flying, rate, make('requests', 'Requests', num(16)), make('prompt', 'Prompt words', num(128)), make('output', 'Output tokens', num(64, 2)), make('key', 'Key variable', { placeholder: 'None', title: 'The name of an environment variable that holds the key' }), go);
    const mode = () => { rate.hidden = inputs.mode.value !== 'open'; flying.hidden = !rate.hidden; }; inputs.mode.addEventListener('change', mode); mode();
    function paint(v) {
      const busy = v.state === 'warming' || v.state === 'running'; go.textContent = busy ? 'Stop' : 'Start'; if (v.state === 'idle') return out.replaceChildren(h('p', { class: 'none' }, 'Point this at a running vLLM, SGLang, llama.cpp or Ollama server. It times every token. The first request warms the server up and isn’t counted.'));
      const row = (name, s) => [name, s], ms = (s, k) => s ? `${n(s[k], s[k] < 100 ? 2 : 0)}` : '–', state = { warming: 'Warming up…', running: `Running, ${v.finished} of ${v.asked}`, done: 'Finished', stopped: 'Stopped', failed: 'Failed' }[v.state];
      out.replaceChildren(...[h('div', { class: 'spec' }, h('b', { class: v.state === 'failed' ? 'bad' : '' }, state), h('span', {}, 'Finished ', h('b', {}, `${v.finished} of ${v.asked}`)), h('span', {}, 'Failed ', h('b', { class: v.failed ? 'bad' : '' }, v.failed)), h('span', {}, 'Output ', h('b', {}, `${n(v.throughput)} tokens/s`)), h('span', {}, 'Time ', h('b', {}, `${n(v.seconds)} s`)), v.per_chunk && v.per_chunk > 1.05 ? h('span', {}, `Each message carried ${n(v.per_chunk, 2)} tokens, so ITL is per message`) : null), v.error ? h('p', { class: 'none bad', role: 'alert' }, v.error) : null,
        v.ttft ? grid([['Milliseconds', r => r[0], 'main'], ...[['Mean', 'mean'], ['p50', 'p50'], ['p90', 'p90'], ['p99', 'p99'], ['p99.9', 'p999'], ['Max', 'max']].map(([t, k]) => [t, r => ms(r[1], k), 'num']), ['Samples', r => r[1] ? r[1].n.toLocaleString() : '–', 'num']], [row('Time to first token (TTFT)', v.ttft), row('Between tokens (ITL)', v.itl), row('Whole answer', v.e2e)]) : null, ...v.why.map(t => h('p', { class: 'none bad' }, t)), v.ttft && v.ttft.n < 1000 ? h('p', { class: 'none' }, `With ${many(v.ttft.n, 'request')}, percentiles above p${v.ttft.n < 10 ? 50 : v.ttft.n < 100 ? 90 : 99} are close to the maximum. ${v.mode === 'open' ? 'Times count from when each request was due.' : ''}`) : null].filter(Boolean));
    }
    async function watch() { clearTimeout(timer); await null; if (front.at !== 'test' || !open.has('compute')) return; try { const v = await api('/api/desk/bench'); paint(v); if (v.state === 'warming' || v.state === 'running') timer = setTimeout(watch, 500); } catch (e) { toast(e.message, true); } }
    watch(); return [form, out];
  }
  /* Paid by the token, rented, or bought: what a month costs, and how busy a GPU has to be before it pays */
  function readings() {
    const [resource, choose] = field('Meter type', { choices: [['electric', 'Electricity (kWh)'], ['water', 'Water (L)']], value: 'electric' }, 'mid');
    const form = h('form', { class: 'knobs', autocomplete: 'off' });
    const result = h('div', { role: 'status', 'aria-live': 'polite', 'aria-atomic': 'true' });
    function prepare() {
      const electric = resource.value === 'electric', unit = electric ? 'kWh' : 'L';
      const entry = (label, required = true) => field(label, { type: 'text', inputMode: 'decimal', required }, 'mid');
      const [start, first] = entry('Opening reading (' + unit + ')'), [end, last] = entry('Closing reading (' + unit + ')');
      const [hours, period] = entry('Elapsed hours'), [limit, target] = entry('Optional limit (' + unit + ')', false);
      form.replaceChildren(first, last, period, target, h('button', { class: 'do main', type: 'submit' }, 'Check usage'));
      result.replaceChildren();
      form.onsubmit = e => {
        e.preventDefault();
        try {
          const value = input => input.value.trim();
          const r = meterInterval(value(start), value(end), value(hours), value(limit));
          const amount = v => v.toLocaleString(undefined, { maximumFractionDigits: 3 }) + ' ' + unit;
          const verdict = r.difference == null ? '' : r.difference === 0 ? 'Exactly at the limit.' :
            amount(Math.abs(r.difference)) + (r.difference > 0 ? ' over the limit.' : ' below the limit.');
          const rate = r.average.toLocaleString(undefined, { maximumSignificantDigits: 4 });
          result.replaceChildren(h('h3', {}, amount(r.total) + ' used'), h('p', {}, verdict),
            h('p', {}, electric ? 'Average power was about ' + rate + ' kW.' : 'Average flow was about ' + rate + ' L/h.'),
            h('p', { class: 'dim' }, 'Based on the readings you entered. The total includes everything on this meter. It cannot isolate one AI request or establish what caused a change.'));
        } catch (err) { result.textContent = err.message; }
      };
    }
    resource.addEventListener('change', prepare);
    form.addEventListener('input', () => result.replaceChildren());
    prepare();
    return h('div', { class: 'scroll', 'data-secret': 'apart' }, h('div', { class: 'lean' },
      h('p', {}, 'Use two readings from the same cumulative meter. Set a limit for that interval if you want to check a target. Use a decimal point and no thousands separators.'),
      h('div', { class: 'knobs' }, choose), form, result,
      h('p', { class: 'dim' }, 'Manual readings stay in this view. Switching meters clears them.')));
  }
  function ways() {
    const kept = saved('ways'), form = h('form', { class: 'knobs', onsubmit: e => { e.preventDefault(); go(); } }), out = h('div', { class: 'scroll' }), inputs = {}; let d;
    const usd = v => new Intl.NumberFormat(undefined, { style: 'currency', currency: 'USD', maximumFractionDigits: v < 100 ? 2 : 0 }).format(v), million = v => `${Number(v.toPrecision(v < 100 ? 2 : 3)).toLocaleString()} million`, part_ = v => `${v < .01 ? 'less than 1' : Math.round(v * 100)}%`;
    const make = (key, label, props, kind) => { const [i, l] = field(label, { ...props, ...(kept[key] != null ? { value: kept[key] } : {}) }, kind); inputs[key] = i; i.addEventListener('change', () => { if (key === 'model') priced(); if (key === 'hardware') built(); go(); }); return l; };
    const num = (value, min = 0) => ({ type: 'number', min, step: 'any', value, required: true }), put = (key, v) => { inputs[key].value = v ?? ''; };
    const priced = () => { const t = d.prices.token.find(t => t.model === inputs.model.value); if (t) { put('read_price', t.read); put('write_price', t.write); } };
    // What the plan says a group could do at the very most. Half of it is a guess until somebody times a real server.
    const built = () => { const id = inputs.hardware.value, c = d.hardware.find(c => c.id === id), r = planned?.find(r => r.id === id); put('rent', d.prices.rent[id].hour); put('price', d.prices.buy[id]?.each); put('watts', Math.round(c.watts * 1.8)); if (r) { put('gpus', r.count); if (r.flow) put('speed', Math.round(r.flow / 2)); } };
    async function go() {
      if (!form.reportValidity()) return; const body = Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.type === 'number' ? Number(i.value) : i.value])); localStorage.setItem('ways', JSON.stringify(body)); const { model, hardware, ...ask } = body;
      let r; try { r = await api('/api/desk/ways', ask); } catch (e) { return out.replaceChildren(h('p', { class: 'none bad', role: 'alert' }, e.message)); }
      const NAMES = { token: 'Pay by the token', rent: 'Rent the GPUs', buy: 'Buy the GPUs' }, m = r.month, other = Object.keys(NAMES).filter(k => k !== r.best), turn = r.turns, does = { token: 'paying by the token would cost', rent: 'renting would cost', buy: 'buying would cost' };
      const even = r.even.rent == null ? 'Without a price for tokens there is nothing to compare with.' : r.even.rent > 1 ? 'At these prices a rented GPU never costs less than tokens, even if it never waited. Sellers of tokens put many customers on each GPU at once, and one company rarely can.' : `A rented GPU costs less than tokens once it is busy ${part_(r.even.rent)} of the time. With this much text it would be busy ${part_(r.used)}.`;
      const links = [d.prices.rent[hardware], d.prices.buy[hardware], d.prices.power, d.prices.token.find(t => t.model === model)].filter(Boolean).filter((x, i, all) => all.findIndex(y => y.source === x.source) === i);
      out.replaceChildren(h('div', { class: 'lean ways' }, h('h1', {}, `${NAMES[r.best]}.`), h('p', {}, `That is about ${usd(m[r.best])} a month. In comparison, ${other.map(k => `${does[k]} ${usd(m[k])}`).join(', and ')}.`), h('p', {}, even, turn ? ` ${{ token: 'Tokens become', rent: 'Renting becomes', buy: 'Buying becomes' }[turn.to]} the cheapest at about ${million(turn.at * ask.write)} written tokens a month.` : ''),
        curve_(r, ask.write, usd, million), grid([['', k => NAMES[k], 'main'], ['A month', k => usd(m[k]), 'num'], ['A million tokens written', k => usd(r.each[k]), 'num'], ['GPUs', k => k === 'token' ? 'None' : r.cards.toLocaleString(), 'num'], ['Your text', k => k === 'buy' ? 'Stays with you' : 'Is on someone else’s computer']], Object.keys(NAMES)),
        h('p', {}, ask.watts > 0 ? 'Estimated electricity for owned hardware is ' + n(r.cards * ask.watts * 730 / 1000) + ' kWh per month.' : 'No electricity use is budgeted. Enter watts to include power costs.'),
        r.months && r.best === 'buy' ? h('p', {}, `Against renting, they have paid for themselves after ${many(Math.ceil(r.months), 'month')}.`) : '',
        h('p', { class: 'dim' }, `Prices were read on ${day(d.prices.read)} at `, links.map((x, i) => [i ? ', ' : '', h('a', { href: x.source, target: '_blank', rel: 'noreferrer noopener' }, x.from.split(/[,:]/)[0])]), `. ${d.prices.buy[hardware] ? '' : 'No seller’s own page gave a price for buying this one, so enter your quote. '}The speed is ${planned ? 'half of what the hardware could do at the very most' : 'yours to enter'}, until you time a real server. The estimate assumes ${n(ask.watts)} W per GPU including its share of the server, for 730 hours. The default is 1.8 times rated GPU power. Nobody’s working time is counted unless you add it.`)));
    }
    (async () => {
      try { d = await api('/api/desk/ways'); if (!planned) planned = (await api('/api/desk/capacity', { ...START, ...saved('plan') }).catch(() => ({}))).rows; } catch (e) { return out.replaceChildren(h('p', { class: 'none bad' }, e.message)); }
      const name = ({ ...START, ...saved('plan') }).model.toLowerCase(), like = d.prices.token.find(t => name.includes(t.like)) || d.prices.token[0], first = d.hardware.find(c => c.id === planned?.filter(r => r.ok && d.prices.rent[r.id]).sort((a, b) => a.count * d.prices.rent[a.id].hour - b.count * d.prices.rent[b.id].hour)[0]?.id) || d.hardware[0];
      form.append(make('read', 'Read, million tokens a month', num(160), 'mid'), make('write', 'Written, million a month', num(20), 'mid'), make('busy', 'Busiest hour, times the average', num(3.7, 1), 'mid'), make('model', 'Token price of', { choices: [...d.prices.token.map(t => [t.model, `${t.model}, ${t.from}`]), ['', 'Another']], value: kept.model ?? like.model }, 'mid'),
        make('hardware', 'GPU', { choices: d.hardware.map(c => [c.id, c.name]), value: kept.hardware ?? first.id }, 'mid'), make('speed', 'Written a second, by a group', num('', .01), 'mid'), h('button', { class: 'do main' }, 'Compare'),
        h('details', { class: 'how' }, h('summary', {}, 'Prices and power'), h('div', { class: 'knobs' }, make('read_price', '$ a million read', num(like.read)), make('write_price', '$ a million written', num(like.write)), make('rent', '$ a GPU-hour', num(0)), make('price', '$ to buy a GPU', num('')), make('gpus', 'GPUs in a group', num(1, 1)), make('years', 'Years it is used', num(4, .5)), make('watts', 'W per GPU, with server', num(0)), make('power', '$ a kWh, cooled', num(d.prices.power.kwh)), make('care', '$ a month to run', num(0)))));
      if (kept.speed == null) built(); if (!inputs.price.value) put('price', 0); if (inputs.speed.value) go(); else out.replaceChildren(h('p', { class: 'none' }, 'Enter how many tokens a second a group writes. Time a real server shows it.'));
    })(); return [form, out];
  }
  /* Open models that came out lately, as their makers describe them, and whether this computer could run them */
  function newest() {
    const out = h('div', { class: 'scroll' }); (async () => {
      let d, here; try { [{ newest: d }, { here }] = await Promise.all([api('/api/desk/ways'), api('/api/desk/nodes')]); } catch (e) { return out.replaceChildren(h('p', { class: 'none bad' }, e.message)); }
      const gb = here.memory / 2 ** 30, fits = m => m.mac && here.metal?.length ? gb >= m.mac ? 'Yes' : `No, it has ${n(gb, 0)} GB` : 'No';
      out.replaceChildren(h('div', { class: 'lean' }, d.models.map(m => part(m.name, `${m.by}, ${m.score} points`, h('dl', { class: 'case' }, [['Good for', m.for], ['Runs on', m.runs], ['On this computer', fits(m)], ['Parameters', m.size], ['Licence', m.licence]].flatMap(([k, v]) => [h('dt', {}, k), h('dd', {}, h('b', {}, v))])), h('p', { class: 'acts' }, button('Plan hardware for it', () => { localStorage.setItem('plan', JSON.stringify({ ...saved('plan'), model: m.id })); front.open('plan'); }), ' ', h('a', { href: m.source, target: '_blank', rel: 'noreferrer noopener' }, 'Its page')))),
        h('p', { class: 'dim' }, `Read on ${day(d.read)} on the pages of the makers. The points are the Artificial Analysis Intelligence Index as the maker gives it. Nothing is downloaded from here.`)));
    })(); return [out];
  }
  // One pair of axes, both in steps of ten. Each line is named at its end, so nobody has to match colours.
  function curve_(r, write, usd, million) {
    const W = 720, H = 270, L = 62, R = 150, T = 14, B = 34, xs = r.line.map(p => p[0]), top = Math.log10(Math.max(...r.line.at(-1).slice(1))), low = Math.max(-1, Math.log10(Math.max(.1, Math.min(...r.line.flatMap(p => p.slice(1).filter(v => v > 0)))))), x = s => L + (Math.log10(s) + 2) / 4 * (W - L - R), y = v => T + (top - Math.log10(Math.max(v, 10 ** low))) / (top - low || 1) * (H - T - B);
    const box = drawn('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'What a month costs in each way, for more and less text' }), text = (at, words, more = {}) => drawn('text', { x: at[0], y: at[1], ...more }, words), short_ = v => v >= 1e6 ? `$${v / 1e6}M` : v >= 1e3 ? `$${v / 1e3}k` : `$${v}`;
    for (let e = Math.ceil(low); e <= top; e++) box.append(drawn('line', { x1: L, x2: W - R, y1: y(10 ** e), y2: y(10 ** e), class: 'rule' }), text([L - 8, y(10 ** e) + 4], short_(10 ** e), { 'text-anchor': 'end' }));
    for (const s of [.01, .1, 1, 10, 100]) box.append(text([x(s), H - 12], s === 1 ? 'Now' : Number((write * s).toPrecision(2)).toLocaleString(), { 'text-anchor': 'middle', class: s === 1 ? 'now' : '' })); box.append(drawn('line', { x1: x(1), x2: x(1), y1: T, y2: H - B, class: 'rule now' }));
    const ends = [['token', 'By the token', 1], ['rent', 'Rented', 2], ['buy', 'Bought', 3]].map(([k, name, i]) => { box.append(drawn('polyline', { points: r.line.map(p => `${x(p[0])},${y(p[i])}`).join(' '), class: k })); return { name, at: y(r.line.at(-1)[i]) }; }).sort((a, b) => a.at - b.at); ends.forEach((e, i) => { if (i) e.at = Math.max(e.at, ends[i - 1].at + 17); box.append(text([W - R + 10, e.at + 4], e.name, { class: 'name' })); });
    const said = h('p', { class: 'dim' }, 'Million tokens written a month, along the bottom. Both sides go in steps of ten.'), usual = said.textContent, hair = drawn('line', { y1: T, y2: H - B, class: 'hair', visibility: 'hidden' }); box.append(hair);
    box.onpointermove = e => { const b = box.getBoundingClientRect(), s = 10 ** (((e.clientX - b.left) / b.width * W - L) / (W - L - R) * 4 - 2), p = r.line.reduce((a, q) => Math.abs(Math.log(q[0] / s)) < Math.abs(Math.log(a[0] / s)) ? q : a); hair.setAttribute('x1', x(p[0])); hair.setAttribute('x2', x(p[0])); hair.setAttribute('visibility', 'visible'); said.textContent = `${million(p[0] * write)} written: by the token ${usd(p[1])}, rented ${usd(p[2])}, bought ${usd(p[3])} a month.`; }; box.onpointerleave = () => { hair.setAttribute('visibility', 'hidden'); said.textContent = usual; };
    return h('figure', {}, box, said);
  }
  function fleet() {
    const out = h('div', { class: 'body' }); out.append(h('p', { class: 'none' }, 'Reading this computer…'));
    const facts = d => [['System', d.system], d.chip && ['Chip', d.chip], ['CPU cores', d.cores], ['Memory', d.memory ? `${n(d.memory / 2 ** 30, 0)} GiB` : '–'], d.numa > 1 && ['NUMA nodes', d.numa], ...(d.metal || []).map(m => ['Graphics', `${m.name}, ${n(m.free / 2 ** 30)} GiB free for models`]), d.rdma.length && ['RDMA', d.rdma.join(', ')], ...d.slurm.map(s => ['Slurm', s])].filter(Boolean);
    const card = d => [grid([['', r => r[0], 'dim'], ['', r => r[1], 'main']], facts(d)), d.gpus.length ? grid([['GPU', g => `${g.index}  ${g.name}`, 'main'], ['Used', g => `${g['utilization.gpu'] ?? '–'}%`, 'num'], ['Memory, MiB', g => `${g['memory.used']} of ${g['memory.total']}`, 'num'], ['°C', g => g['temperature.gpu'] ?? '–', 'num'], ['Power, W', g => `${g['power.draw'] ?? '–'} of ${g['power.limit'] ?? '–'}`, 'num'], ['MHz', g => g['clocks.sm'] ?? '–', 'num'], ['PCIe', g => `${g['pcie.link.gen.current']} ×${g['pcie.link.width.current']}`], ['ECC errors', g => g['ecc.errors.uncorrected.volatile.total'] ?? '–', 'num'], ['MIG', g => g['mig.mode.current'] ?? '–'], ['Driver', g => g.driver_version]], d.gpus) : null, d.links ? h('pre', { class: 'none' }, d.links) : null].filter(Boolean);
    api('/api/desk/nodes').then(d => { out.replaceChildren(h('h3', { class: 'part' }, 'This computer'), ...card(d.here), h('h3', { class: 'part' }, 'From your SSH config'), d.ssh.length ? h('div', {}, d.ssh.map(name => { const box = h('div'); return h('div', {}, h('div', { class: 'todo' }, h('code', {}, name), button('Read', async () => { box.replaceChildren(h('p', { class: 'none' }, 'Connecting…')); try { box.replaceChildren(...card(await api('/api/desk/nodes', { host: name }))); } catch (e) { box.replaceChildren(h('p', { class: 'none bad' }, e.message)); } })), box); })) : h('p', { class: 'dim' }, 'No machines are named in ~/.ssh/config. Add one there and it shows up here. Nothing is connected to until you press Read.')); }).catch(e => out.replaceChildren(h('p', { class: 'none bad' }, e.message)));
    return [out];
  }
  // The answer first: the fitting hardware that draws the least power, for the load that was last planned.
  const START = { model: 'Qwen/Qwen3-32B', prompt: 4096, output: 512, concurrency: 32, ttft_ms: 500, itl_ms: 25, weights: 'published', kv: 'bf16', utilization: .9, reserve_gb: 2, watts: 1200 };
  const chapters = here => front.chapters([['plan', 'Plan hardware', 'Any model, any load', '', planner, true, true], ['ways', 'Tokens, rent or buy', 'What a month costs in each way', '', ways, true, true], ['readings', 'Meter readings', 'Check electricity or water use against a limit', '', readings, true, true], ['newest', 'New open models', 'Three from December', '', newest, true, true], ['test', 'Time a real server', 'Every token, from a server that runs', '', tester, true, true], ['machines', 'Machines', here ? [here.chip || here.system, here.memory && `${n(here.memory / 2 ** 30, 0)} GiB`].filter(Boolean).join(', ') : 'This computer and your servers', '', fleet, true]]);
  async function answer() {
    const ask = { ...START, ...saved('plan') }, name = ask.model.split('/').pop();
    try { const { rows } = await api('/api/desk/capacity', ask); planned = rows; const fits = rows.filter(r => r.ok && r.watts && r.spare >= 0).sort((a, b) => a.watts - b.watts), best = fits[0]; if (!best) throw Error(`Nothing we know holds ${name} for ${ask.concurrency} at once with these targets.`);
      front.say(`${best.count} × ${best.name} runs ${name}.`, `That is enough for ${many(ask.concurrency, 'request')} at once. Its rated GPU power is ${n(best.watts / 1000)} kW, the least of the ${fits.length} that fit, and no first word can come sooner than ${n(best.ttft_ms, 0)} ms.`, button('Change the load', () => front.open('plan'), 'main'), button('What would it cost?', () => front.open('ways'), ''), button('Time a real server', () => front.open('test'), '')); } catch (e) { front.say('What does your model need?', e.message, button('Plan hardware', () => front.open('plan'), 'main')); }
  }
  front.picture('/art/servers.jpg'); front.say('What does your model need?', 'Reading the plan…'); chapters(); answer(); api('/api/desk/nodes').then(d => chapters(d.here)).catch(() => {}); addEventListener('focus', answer);
  w.closed = () => { clearTimeout(timer); removeEventListener('focus', answer); };
  return { show: front.root, go: k => { if (k.ways) { localStorage.setItem('ways', JSON.stringify({ ...saved('ways'), ...k.ways })); return front.open('ways'); } if (k.test) localStorage.setItem('test', JSON.stringify({ ...saved('test'), url: 'http://127.0.0.1:11434/v1', model: k.test })); const to = k.test ? 'test' : k; if (front.at !== to) front.open(to); } };
}
