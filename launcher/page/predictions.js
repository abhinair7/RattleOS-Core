'use strict';
/* One table, one decision. Inspect what would have happened before showing the next estimate. */
function predictionWindow() {
  const raw = h('textarea', { rows: 5, maxLength: 1000000, spellcheck: false, autocomplete: 'off' });
  const form = h('div', {}), report = h('section', { 'aria-live': 'polite' });
  const file = h('input', { type: 'file', accept: '.csv,text/csv', onchange: async () => {
    if (!file.files.length) return;
    clear(); raw.value = '';
    const request = version;
    try {
      if (file.files[0].size > 1000000) throw Error('Choose a CSV up to 1 MB.');
      const csv = new TextDecoder('utf-8', { fatal: true }).decode(await file.files[0].arrayBuffer());
      if (version === request) { raw.value = csv; await inspect(); }
    } catch (e) { if (version === request) report.textContent = e.message; }
  } });
  const audit = h('section', { 'aria-live': 'polite' });
  const exports = h('input', { type: 'file', multiple: true, accept: '.csv,text/csv', onchange: () => auditTables(false) });
  let version = 0;
  async function auditTables(example) {
    if (raw.value && !window.confirm('Replace the current table and clear its results?')) { exports.value = ''; return; }
    clear(); file.value = ''; raw.value = '';
    if (example) exports.value = '';
    const request = version;
    audit.textContent = 'Checking the parts, counts, orders and sales…';
    try {
      const body = example ? { example } : { tables: {} };
      if (!example) {
        const files = [...exports.files];
        if (files.length !== 4 || files.reduce((size, f) => size + f.size, 0) > 1000000)
          throw Error('Choose the four named CSVs together, up to 1 MB in total.');
        for (const f of files) {
          if (!/^(parts|inventory|purchase_orders|sales)\.csv$/i.test(f.name)) throw Error('Check the four file names.');
          body.tables[f.name.toLowerCase().slice(0, -4)] = new TextDecoder('utf-8', { fatal: true }).decode(await f.arrayBuffer());
        }
      }
      if (request !== version) return;
      const r = await api('/api/desk/erp-check', body);
      if (request !== version) return;
      const part = h('select', {}, r.eligible.map(x => h('option', { value: x.part_id }, x.sku + ' · ' + x.description + ' · ' + x.days + ' days')));
      const next = action('Use daily sales for this part', async () => {
        if (version !== request) return;
        next.disabled = true; part.disabled = true;
        try {
          const chosen = await api('/api/desk/erp-check', { ...body, part_id: part.value });
          if (version !== request) return;
          raw.value = chosen.csv;
          await inspect(null, (example ? 'Fictional · ' : '') + part.selectedOptions[0].textContent);
        } catch (e) { if (version === request) report.textContent = e.message; }
        finally { next.disabled = false; part.disabled = false; }
      });
      audit.replaceChildren(h('h2', {}, (example ? 'Fictional ERP · ' : '') + r.issues.length + ' issues across ' + r.records + ' records'),
        h('p', {}, r.eligible.length + ' parts have a complete daily series and pass these checks. ' + r.excluded + ' set aside. Missing sales days stay unknown.'),
        h('details', {}, h('summary', {}, 'What needs attention?'),
          grid([['Source', x => x.table], ['Record', x => x.key], ['Check', x => x.reason]], r.issues.slice(0, 40)),
          r.issues.length > 40 && h('p', {}, 'Showing the first 40. Save the audit for all results.')),
        action('Save audit', () => save('erp-review.json', JSON.stringify(r, null, 2))),
        r.eligible.length ? h('div', {}, h('label', {}, 'Eligible part', part), next) : h('p', {}, 'Resolve the source records and check again.'));
    } catch (e) { if (request === version) audit.textContent = e.message; }
  }
  function clear() { version++; audit.replaceChildren(); form.replaceChildren(); report.replaceChildren(); }
  raw.oninput = () => { file.value = ''; clear(); };
  const action = (label, fn) => h('button', { type: 'button', class: 'do', onclick: fn }, label);
  const metric = n => Number(n.toPrecision(4)).toLocaleString(undefined, { maximumSignificantDigits: 4 });
  async function inspect(example, source) {
    if (example && raw.value && !window.confirm('Replace this table with a fictional example?')) return;
    clear(); exports.value = ''; const request = version;
    try {
      const d = await api('/api/desk/predict-inspect', example ? { example } : { csv: raw.value });
      if (request !== version) return;
      if (example) { file.value = ''; raw.value = d.csv; }
      const pick = value => h('select', {}, h('option', { value: '' }, 'Choose a column'),
        d.columns.map(c => h('option', { value: c, selected: value === c }, c)));
      const task = h('select', {}, h('option', { value: 'forecast' }, 'Forecast the next period'),
        h('option', { value: 'risk', selected: d.task === 'risk' }, 'Estimate a 0 or 1 outcome'));
      const day = pick(d.date), target = pick(d.target), inputs = h('fieldset', {});
      const local = h('input', { type: 'checkbox' }), choice = h('div', {}), description = h('p', { class: 'dim' });
      const run = action('Compare on past records', compare);
      run.classList.add('main');
      const numeric = (value, min, step) => h('input', { type: 'number', value, min, step, oninput: invalidate });
      const delay = numeric('0', 0, 1), reviews = numeric(example === 'risk' ? '1' : '', 1, 1);
      const tolerance = numeric(example === 'forecast' ? '2' : '', 0, 'any');
      const constraints = h('div', { class: 'pilot-fields' });
      let fields;
      function invalidate() { version++; report.replaceChildren(); run.disabled = false; }
      function update() {
        invalidate(); local.checked = false;
        const risk = task.value === 'risk';
        constraints.replaceChildren(...(risk ? [h('label', {}, 'Days until the outcome is known', delay),
          h('label', {}, 'Reviews per day (optional)', reviews)] : [h('label', {}, 'Acceptable error in the same units (optional)', tolerance)]));
        description.textContent = risk ? 'Leave future outcomes blank. Pick only inputs known at the time. The delay excludes results still pending.' :
          'Use one measurement per period. Rattle infers the next date and tests each prediction against past results.';
        fields = d.columns.filter(c => risk && c !== day.value && c !== target.value).map(c =>
          h('input', { type: 'checkbox', value: c, checked: example === 'risk' && c === 'backlog', onchange: invalidate }));
        inputs.hidden = !risk;
        inputs.replaceChildren(h('legend', {}, 'Known before the outcome'), ...fields.map(f => h('label', { class: 'tick' }, f, f.value)),
          d.candidates.length > 0 ? h('p', { class: 'dim' }, 'Numeric candidates to check · ' + d.candidates.join(', ') + '. Confirm when each was measured.') : '');
        const model = risk ? 'TabICL, logistic regression and boosted trees' : 'Chronos-Bolt Tiny';
        choice.replaceChildren(d.installed.includes(task.value) ? h('label', { class: 'tick' }, local, 'Also compare local ' + model + ' on CPU') :
          h('p', { class: 'dim' }, 'Built-in methods only. ' + model + ' is optional and is not configured here.'));
      }
      for (const field of [task, day, target]) field.onchange = update;
      local.onchange = invalidate;
      update();
      form.replaceChildren(h('h2', {}, (source ? source + ' · ' : example ? 'Fictional example · ' : '') + d.rows + ' records'),
        h('details', { open: !example && !source }, h('summary', {}, 'What can we trust? · Check the columns'),
        h('div', { class: 'pilot-fields' }, h('label', {}, 'Prediction type', task), h('label', {}, 'As-of date', day), h('label', {}, 'Outcome column', target)),
        description, inputs, choice), h('h3', {}, 'What if?'), constraints, run);
      if (example || source) await compare();
      async function compare() {
        const current = ++version;
        const body = { task: task.value, date: day.value, target: target.value, features: fields.filter(f => f.checked).map(f => f.value),
          csv: raw.value, specialist: local.checked };
        if (task.value === 'risk') {
          if (!delay.value || !delay.validity.valid || !reviews.validity.valid) {
            report.textContent = 'Check the delay and review limits. Use whole days and reviews.'; return;
          }
          body.delay_days = Number(delay.value);
          if (reviews.value) body.reviews_per_day = Number(reviews.value);
        } else if (!tolerance.validity.valid) { report.textContent = 'Enter a non-negative tolerance.'; return; }
        else if (tolerance.value) body.tolerance = Number(tolerance.value);
        run.disabled = true; report.textContent = 'Testing on past records…';
        try {
          const r = await api('/api/desk/predict', body);
          if (current !== version) return;
          const risk = r.task === 'risk', p = r.predictions[0];
          const title = risk ? r.predictions.length + ' rows scored for review' : metric(p.estimate) + ' ' + r.target + ' for ' + p.date;
          const note = r.beat_baseline ? r.used + ' beat the baseline on the final test.' :
            'No improvement demonstrated. Showing the baseline for review.';
          const values = r.predictions.map(row => [row.row, row.date, row.estimate, ...(row.historical_error_band || [])].join(','));
          const csv = ['record,date,estimate' + (risk ? '' : ',lower,upper'), ...values].join('\n');
          const visible = risk ? [...r.predictions].sort((a, b) => b.estimate - a.estimate).slice(0, 20) : [];
          const impact = r.impact;
          const effect = !impact ? '' : risk ?
            impact.caught + ' caught, ' + impact.missed + ' missed. Reviewing ' + impact.reviews_per_day + ' per date in file order caught ' +
            impact.caught_in_file_order + '. The ranked list had ' + impact.false_alarms + ' false alarms.' :
            impact.outside + ' of ' + r.test_rows + ' test periods missed your tolerance, compared with ' + impact.baseline_outside + ' using the last value.';
          report.replaceChildren(h('h2', {}, title), effect && h('p', {}, effect), h('p', {}, note),
            ...r.warnings.map(w => h('p', { class: 'dim' }, w)),
            h('p', { class: 'dim' }, risk ? 'Highest estimates first, up to 20 rows. Scores are uncalibrated. Check each record before acting.' :
              'Typical error range ' + p.historical_error_band.map(metric).join(' to ') + '. Based on the 80th percentile of historical absolute errors. Future coverage is uncertain.'),
            risk ? grid([['CSV record', x => x.row], ['Date', x => x.date], ['Estimated risk', x => metric(100 * x.estimate) + '%']], visible) : '',
            h('details', {}, h('summary', {}, 'How do we know? · ' + r.metric),
            h('h3', {}, r.metric + ' · lower is better'),
            grid([['Method', x => x.name + (x.name === r.baseline ? ' (baseline)' : '')],
              ['Selection', x => metric(x.validation), 'num'], ['Final test', x => metric(x.test), 'num']], r.methods),
            h('p', { class: 'dim' }, r.train_rows + ' initial rows. Selection began ' + r.validation_start + ' with ' + r.validation_rows +
              ' rows. Final test began ' + r.test_start + ' with ' + r.test_rows + ' rows through ' + r.test_end + '.'),
            h('h3', {}, 'Did ' + r.selected + ' hold up over time?'),
            grid([['Test dates', x => x.start + ' to ' + x.end], ['Rows', x => x.count, 'num'],
              ['Selected', x => metric(x.score), 'num'], ['Baseline', x => metric(x.baseline), 'num']], r.diagnostics.periods),
            risk && h('details', {}, h('summary', {}, 'Did scores match outcomes?'),
              h('p', {}, 'Selected method on the final test. Small groups can be misleading. These checks do not adjust scores.'),
              grid([['Rows', x => x.count], ['Mean risk', x => metric(x.mean_score * 100) + '%'],
                ['Observed', x => metric(x.event_rate * 100) + '%']], r.diagnostics.calibration)),
            risk && h('p', {}, 'Available for fitting in each round · ' + r.fit_rows.join(', ') + '. Delay · ' + r.delay_days + ' days.')),
            h('p', {}, 'Review only. No business action was taken.'),
            action('Download predictions', () => { if (current === version) save('predictions.csv', csv); }),
            action('Save evaluation', () => { if (current === version) save('evaluation.json', JSON.stringify(r, null, 2)); }));
          report.scrollIntoView({ block: 'nearest' });
        } catch (err) { if (current === version) report.textContent = err.message; }
        finally { if (current === version) run.disabled = false; }
      }
    } catch (err) { if (request === version) report.textContent = err.message; }
  }
  return { show: h('div', { class: 'body report pilot-workspace' }, h('h1', {}, 'What should we prepare for?'),
    h('p', {}, 'Try a fictional decision or use at least 30 past dates. Keep private fields out. The comparison runs locally.'),
    action('Try weekly demand', () => inspect('forecast')), action('Try late orders', () => inspect('risk')),
    action('Check a messy ERP', () => auditTables(true)), motionLab(), mineralLab(),
    h('details', {}, h('summary', {}, 'Check my ERP exports'),
      h('label', {}, 'Select parts.csv, inventory.csv, purchase_orders.csv and sales.csv', exports)), audit,
    h('label', {}, 'Choose a forecast CSV', file), h('details', {}, h('summary', {}, 'Paste or review the table'),
      h('label', {}, 'Prediction CSV', raw), action('Find columns', () => inspect())), form, report), update: () => {} };
}
