'use strict';
/* A narrow, testable MCP builder: an inert local snapshot, not an arbitrary executable. */
function mcpDraftWindow(w) {
  const name = h('input', { value: 'get_shipping_policy', maxLength: 64, spellcheck: false });
  const description = h('input', { value: 'Return the approved shipping policy snapshot.', maxLength: 250 });
  const data = h('textarea', { rows: 9, maxLength: 100000, spellcheck: false,
    value: '{\n  "policy": "Review shipping dates before promising delivery."\n}' });
  const result = h('div', { 'aria-live': 'polite' });
  let version = 0;
  for (const field of [name, description, data]) field.addEventListener('input', () => {
    version++; result.replaceChildren();
  });
  const run = h('button', { type: 'button', class: 'do main', onclick: async () => {
    const request = version;
    const snapshot = { name: name.value, description: description.value, data: data.value };
    run.disabled = true; result.textContent = 'Generating and testing locally…';
    try {
      const report = await api('/api/desk/mcp-draft', snapshot);
      if (request !== version) return;
      result.replaceChildren(h('h2', {}, 'Local protocol checks passed'), h('ul', {}, report.checks.map(c => h('li', {}, c))),
        h('button', { type: 'button', class: 'do', onclick: () => save(snapshot.name + '.py', report.source) }, 'Download the tested server'),
        h('details', {}, h('summary', {}, 'Review generated Python'), h('pre', {}, report.source)),
        h('p', { class: 'dim' }, 'The downloaded code includes your snapshot. Keep it private if it contains internal data. Review and connect it through the gate yourself; nothing was installed or published.'));
    } catch (e) { if (request === version) result.textContent = e.message; }
    finally { run.disabled = false; }
  } }, 'Build and test');
  return { show: h('div', { class: 'body report pilot-workspace' }, h('h1', {}, 'Build a read-only MCP tool'),
    h('p', {}, 'Use approved data only. The download contains the full snapshot. Local checks block common credential patterns but can miss sensitive data.'),
    h('label', {}, 'Tool name', name), h('label', {}, 'What it returns', description), h('label', {}, 'JSON data (use a non-sensitive example first)', data), run, result),
    update: () => {} };
}
