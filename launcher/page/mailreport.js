'use strict';
/* A local monthly evidence report from selected senders, never an email connection. */
function mailReportWindow(w) {
  const raw = h('textarea', { rows: 7, maxLength: 1000000, spellcheck: false,
    placeholder: 'sender,date,subject,findings\nanalyst@example.com,2026-12-01,Weekly update,Inventory discrepancy resolved' });
  const today = new Date(), month = h('input', { type: 'month', value: String(today.getFullYear()) + '-' + String(today.getMonth() + 1).padStart(2, '0') });
  const upload = h('input', { type: 'file', accept: '.csv,text/csv', onchange: async e => {
    try { if (e.target.files[0]?.size > 1000000) throw Error('Choose a CSV under 1 MB.');
      if (e.target.files[0]) { raw.value = await e.target.files[0].text(); reset(); }
    } catch (err) { toast(err.message, true); }
  } });
  const currentMonth = month.value;
  const chosen = h('div', {}), result = h('div', { 'aria-live': 'polite' });
  let snapshot = '', selections = [], requested = [];
  const generate = h('button', { type: 'button', class: 'do main', disabled: true, onclick: async () => {
    if (raw.value !== snapshot) { reset(); return; }
    const input = { csv: snapshot, month: month.value, senders: selections.filter(s => s.checked).map(s => s.value) };
    if (!input.senders.length) { result.textContent = 'Select at least one sender.'; return; }
    generate.disabled = true; result.textContent = 'Consolidating selected messages…';
    try {
      const r = await api('/api/desk/mail-report', input);
      if (snapshot !== input.csv || month.value !== input.month || JSON.stringify(selections.filter(s => s.checked).map(s => s.value)) !== JSON.stringify(input.senders)) return;
      const lines = ['Monthly findings — ' + r.month, r.scope, `${r.matched} unique messages, ${r.duplicates} exact duplicates omitted, ${r.missing_findings} without findings.`];
      for (const g of r.groups) {
        lines.push('', g.sender);
        if (!g.messages.length) lines.push('No matching messages.');
        for (const m of g.messages) lines.push(`[CSV row ${m.row}] ${m.timestamp} | ${m.subject}\n${m.findings || 'No findings recorded.'}`);
      }
      result.replaceChildren(h('h2', {}, 'Consolidated findings — ' + r.month),
        h('p', {}, `${r.matched} messages · ${r.duplicates} duplicate rows · ${r.missing_findings} without findings`),
        h('p', { class: 'dim' }, r.scope),
        ...r.groups.map(g => h('details', { open: true }, h('summary', {}, `${g.sender} — ${g.messages.length} messages`),
          ...g.messages.map(m => h('div', {}, h('h3', {}, m.subject || 'No subject'), h('p', { class: 'dim' }, `${m.timestamp} · CSV row ${m.row}`), h('p', { style: 'white-space:pre-wrap' }, m.findings || 'No findings recorded.'))))),
        h('button', { type: 'button', class: 'do', onclick: () => save('monthly-findings-' + r.month + '.txt', lines.join('\n')) }, 'Save consolidated report'),
        r.matched === r.missing_findings
          ? h('p', { role: 'status' }, r.matched ? 'No findings to summarize. Include message bodies in the export.' : 'No messages matched. Check the month and selected senders.')
          : h('button', { type: 'button', class: 'do', onclick: oops(async () => {
          await api('/api/desk/mail-synthesize', input);
          launch('agents');
        }) }, 'Draft executive synthesis with a local model'),
        h('p', { class: 'dim' }, 'Optional synthesis uses only these rows, on a local model, without tools or email sending. Verify every citation against the consolidated report.'));
    } catch (err) { result.textContent = err.message; } finally { generate.disabled = !snapshot; }
  } }, 'Create consolidated report');
  function reset() { snapshot = ''; selections = []; chosen.replaceChildren(); result.replaceChildren(); generate.disabled = true; }
  raw.addEventListener('input', reset); month.addEventListener('change', () => result.replaceChildren());
  const inspect = h('button', { type: 'button', class: 'do', onclick: async () => {
    reset(); const csv = raw.value;
    try {
      const [data, remembered] = await Promise.all([api('/api/desk/mail-inspect', { csv }), api('/api/desk/mail-preferences')]);
      if (raw.value !== csv) return;
      snapshot = csv; selections = data.senders.map(s => h('input', { type: 'checkbox', value: s, checked: (requested.length ? requested : remembered.senders).includes(s), onchange: () => result.replaceChildren() }));
      chosen.replaceChildren(h('h2', {}, 'Whose reports should be included?'),
        h('p', { class: 'dim' }, `${data.rows} imported rows. ${requested.length ? 'Requested senders are selected where present; review before running.' : remembered.senders.length ? 'Remembered senders are selected where present; review before running.' : 'Nothing selected by default.'}`),
        ...selections.map(s => h('label', { class: 'tick' }, s, s.value)),
        h('button', { type: 'button', class: 'plain', onclick: oops(async () => {
          const senders = selections.filter(s => s.checked).map(s => s.value);
          if (!senders.length) return toast('Select the senders you want to remember.');
          await api('/api/desk/mail-preferences', { senders }); toast('Saved sender addresses only on this computer.');
        }) }, 'Remember this sender selection'),
        h('button', { type: 'button', class: 'plain', onclick: oops(async () => {
          await api('/api/desk/mail-preferences', { senders: [] }); toast('Forgot the saved sender addresses.');
        }) }, 'Forget saved senders'));
      generate.disabled = !selections.length;
    } catch (err) { result.textContent = err.message; }
  } }, 'Find senders');
  return {show: h('div', { class: 'body report pilot-workspace' }, h('h1', {}, 'Monthly findings from email'),
    h('p', {}, 'Bring an email export with sender, date, subject and body (or findings). Choose the month and people; RattleOS creates a source-linked report without opening an inbox or sending anything.'),
    h('label', {}, 'CSV file', upload), h('label', {}, 'Or paste CSV', raw), inspect,
    h('label', {}, 'Reporting month', month), chosen, generate, result), update: () => {}, go: g => {
      if (g?.find !== 'monthly') return;
      requested = Array.isArray(g.senders) ? g.senders : [];
      month.value = currentMonth;
      if (g.period === 'last') {
        const prior = new Date(today.getFullYear(), today.getMonth() - 1, 1);
        month.value = prior.getFullYear() + '-' + String(prior.getMonth() + 1).padStart(2, '0');
      } else if (/^\d{4}-(?:0[1-9]|1[0-2])$/.test(g.period || '')) month.value = g.period;
      selections.forEach(s => { s.checked = requested.includes(s.value); });
      result.replaceChildren();
    }};
}
