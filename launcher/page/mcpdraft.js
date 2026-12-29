'use strict';
/* A narrow, testable MCP builder: an inert local snapshot, not an arbitrary executable. */
function mcpDraftWindow(w) {
  const name = h('input', { value: 'get_shipping_policy', maxLength: 64, spellcheck: false });
  const description = h('input', { value: 'Return the approved shipping policy snapshot.', maxLength: 250 });
  const data = h('textarea', { rows: 9, maxLength: 100000, spellcheck: false,
    value: '{\n  "policy": "Review shipping dates before promising delivery."\n}' });
  const format = h('select', {}, h('option', { value: 'json' }, 'General JSON'), h('option', { value: 'openbb-daily' }, 'OpenBB · Daily prices'));
  const info = h('div', { class: 'dim' });
  const drafts = { 'openbb-daily': ['get_daily_prices', 'Return historical prices from a user-supplied snapshot. No live quotes.',
    JSON.stringify({ provider: 'sample', symbol: 'DEMO', currency: 'USD', results: [
      { date: '2026-12-10', open: 20, high: 24, low: 19, close: 22, volume: 800 },
      { date: '2026-12-11', open: 22, high: 25, low: 21, close: 24, volume: 920 }] }, null, 2)] };
  // The comparison stays in this view. No cost fields enter the MCP payload or the download.
  const labels = ['Current annual license', 'Annual data provider', 'Annual operations', 'One-time integration'];
  const costs = labels.map(() => h('input', { type: 'text', inputMode: 'decimal', maxLength: 15,
    autocomplete: 'off', spellcheck: false, oninput: estimate }));
  const answer = h('p', { role: 'status', 'aria-atomic': 'true' });
  const comparison = h('details', { hidden: true }, h('summary', {}, 'Compare first-year costs'),
    h('p', {}, 'This tool reads one historical daily snapshot. It provides no real-time feed, terminal chat or data entitlements. Check provider rights, coverage and integration needs first.'),
    h('p', {}, 'Assume the current license can be fully retired. Use one currency, a decimal point and no separators. Enter 0 for any cost that does not apply.'),
    h('div', { class: 'pilot-fields' }, costs.map((field, i) => h('label', {}, labels[i], field))), answer,
    h('p', { class: 'dim' }, 'This scenario uses your figures only. Costs stay in this window. Building the tool downloads nothing automatically.'),
    h('a', { class: 'plain', href: 'https://docs.openbb.co/python/installation/', target: '_blank', rel: 'noopener noreferrer' },
      'Open the official OpenBB installation guide'));
  function estimate() {
    const entries = costs.map(field => field.value.trim());
    // Work in integer hundredths. Even the sum of three 12-digit amounts is safe.
    const invalid = entries.map(value => value !== '' && !/^\d{1,12}(?:\.\d{1,2})?$/.test(value));
    costs.forEach((field, i) => field.setAttribute('aria-invalid', String(invalid[i])));
    if (invalid.some(Boolean)) {
      answer.textContent = 'Enter non-negative amounts with up to two decimal places. Use at most 12 whole digits.';
      return;
    }
    if (entries.includes('')) {
      answer.textContent = 'Enter all four costs to compare.';
      return;
    }
    const [license, provider, operations, setup] = entries.map(value => {
      const [whole, fraction = ''] = value.split('.');
      return Number(whole) * 100 + Number(fraction.padEnd(2, '0'));
    });
    const total = provider + operations + setup, net = license - total;
    const money = cents => (Math.abs(cents) / 100).toFixed(2);
    const summary = net > 0 ? 'Potential first-year savings of ' + money(net) :
      net < 0 ? 'Additional first-year cost of ' + money(net) : 'First-year costs are equal';
    answer.textContent = summary + '. Estimated replacement cost is ' + money(total) + ' in year one.';
  }
  estimate();
  let current = 'json';
  const result = h('div', { 'aria-live': 'polite' });
  let version = 0;
  for (const field of [name, description, data]) field.addEventListener('input', () => {
    version++; result.replaceChildren();
  });
  format.onchange = () => {
    drafts[current] = [name.value, description.value, data.value];
    current = format.value;
    comparison.hidden = current !== 'openbb-daily';
    [name.value, description.value, data.value] = drafts[current];
    version++; result.replaceChildren();
    info.textContent = current === 'json' ? '' : 'The sample is fictional. Replace the JSON with one daily series. Include the provider, symbol, currency and results. Only dates, open, high, low, close and volume are kept per row. No account or network connection is used.';
  };
  const run = h('button', { type: 'button', class: 'do main', onclick: async () => {
    const request = version;
    const snapshot = { format: current, name: name.value, description: description.value, data: data.value };
    run.disabled = true; result.textContent = 'Generating and testing locally…';
    try {
      const report = await api('/api/desk/mcp-draft', snapshot);
      if (request !== version) return;
      const p = report.prices;
      const preview = p ? [h('h2', {}, p.symbol + ' · ' + p.currency),
        h('p', {}, p.provider + ' · ' + p.rows.length + ' daily observations · ' + p.first + ' to ' + p.last),
        h('p', { class: 'dim' }, 'Static snapshot. Prices and source labels are supplied by you. Check usage rights before sharing.'),
        h('details', {}, h('summary', {}, 'Review normalized prices'),
          grid([['Date', r => r.date, 'main'], ...['open', 'high', 'low', 'close', 'volume'].map(k => [k[0].toUpperCase() + k.slice(1), r => String(r[k] ?? '—'), 'num'])], p.rows))] : [];
      result.replaceChildren(...preview, h('h2', {}, 'Local protocol checks passed'), h('ul', {}, report.checks.map(c => h('li', {}, c))),
        h('button', { type: 'button', class: 'do', onclick: () => save(snapshot.name + '.py', report.source) }, 'Download the tested server'),
        h('details', {}, h('summary', {}, 'Review generated Python'), h('pre', {}, report.source)),
        h('p', { class: 'dim' }, 'The downloaded code includes your snapshot. Keep it private if it contains internal data. Review and connect it through the gate yourself; nothing was installed or published.'));
    } catch (e) { if (request === version) result.textContent = e.message; }
    finally { run.disabled = false; }
  } }, 'Build and test');
  return { show: h('div', { class: 'body report pilot-workspace' }, h('h1', {}, 'Build a read-only MCP tool'),
    h('p', {}, 'Use approved data only. The download contains the full snapshot. Local checks block common credential patterns but can miss sensitive data.'),
    h('label', {}, 'Source format', format), info, comparison, h('label', {}, 'Tool name', name), h('label', {}, 'What it returns', description), h('label', {}, 'JSON data (use a non-sensitive example first)', data), run, result),
    update: () => {} };
}
