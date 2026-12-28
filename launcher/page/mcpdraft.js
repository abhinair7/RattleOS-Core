'use strict';
/* A narrow, testable MCP builder: an inert local snapshot, not an arbitrary executable. */
function mcpDraftWindow(w) {
  const name = h('input', { value: 'get_shipping_policy', maxLength: 64, spellcheck: false });
  const description = h('input', { value: 'Return the approved shipping policy snapshot.', maxLength: 250 });
  const data = h('textarea', { rows: 9, maxLength: 100000, spellcheck: false,
    value: '{\n  "policy": "Review shipping dates before promising delivery."\n}' });
  const result = h('div', { 'aria-live': 'polite' });
  const run = h('button', { type: 'button', class: 'do main', onclick: async () => {
    const snapshot = { name: name.value, description: description.value, data: data.value };
    run.disabled = true; result.textContent = 'Generating and testing locally…';
    try {
      const report = await api('/api/desk/mcp-draft', snapshot);
      result.replaceChildren(h('h2', {}, 'Local protocol checks passed'), h('ul', {}, report.checks.map(c => h('li', {}, c))),
        h('button', { type: 'button', class: 'do', onclick: () => save(snapshot.name + '.py', report.source) }, 'Download the tested server'),
        h('details', {}, h('summary', {}, 'Review generated Python'), h('pre', {}, report.source)),
        h('p', { class: 'dim' }, 'The downloaded code includes your snapshot. Keep it private if it contains internal data. Review and connect it through the gate yourself; nothing was installed or published.'));
    } catch (e) { result.textContent = e.message; }
    finally { run.disabled = false; }
  } }, 'Build and test');
  return { show: h('div', { class: 'body report pilot-workspace' }, h('h1', {}, 'Build a read-only MCP tool'),
    h('p', {}, 'Start with an approved JSON snapshot. The server runs locally over standard input/output and exposes only one read operation; no network, credentials, shell access or record changes.'),
    h('label', {}, 'Tool name', name), h('label', {}, 'What it returns', description), h('label', {}, 'JSON data (use a non-sensitive example first)', data), run, result),
    update: () => {} };
}
