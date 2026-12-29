'use strict';
/* Resolve a sender list locally. Never silently shrink a requested report to the people found. */
function mailReportWindow(w) {
  const raw = h('textarea', { rows: 5, maxLength: 1000000, spellcheck: false, autocomplete: 'off',
    placeholder: 'sender,date,subject,findings\nanalyst@example.com,2026-12-01,Weekly update,Inventory discrepancy resolved' });
  const today = new Date(), month = h('input', { type: 'month', value: String(today.getFullYear()) + '-' + String(today.getMonth() + 1).padStart(2, '0') });
  const currentMonth = month.value, chosen = h('div', {}), result = h('div', { 'aria-live': 'polite' });
  let version = 0, snapshot = '', selections = [], requested = [], available = null, saved = [];
  const selected = () => selections.filter(s => s.checked).map(s => s.value);
  const generate = h('button', { type: 'button', class: 'do main', disabled: true, onclick: create }, 'Create consolidated report');
  const inspect = h('button', { type: 'button', class: 'do', onclick: findSenders }, 'Find senders');
  const upload = h('input', { type: 'file', multiple: true, accept: '.eml,.csv,text/csv,message/rfc822', onchange: readFiles });
  function clearResult() {
    version++; result.replaceChildren();
    generate.disabled = !snapshot || !selected().length;
  }
  function reset() {
    snapshot = ''; selections = []; available = null; chosen.replaceChildren(); clearResult();
  }
  raw.addEventListener('input', () => { upload.value = ''; reset(); });
  month.addEventListener('input', clearResult);
  async function readFiles() {
    const files = [...upload.files];
    if (!files.length) return;
    reset(); raw.value = '';
    const request = version;
    try {
      if (files.length > 100 || files.reduce((n, f) => n + f.size, 0) > 1000000) throw Error('Select up to 100 messages under 1 MB combined.');
      result.textContent = 'Reading selected files locally…';
      let csv;
      if (files.length === 1 && /\.csv$/i.test(files[0].name)) {
        csv = new TextDecoder('utf-8', { fatal: true }).decode(await files[0].arrayBuffer());
      } else {
        if (!files.every(f => /\.eml$/i.test(f.name))) throw Error('Choose one CSV or a set of .eml files.');
        const messages = await Promise.all(files.map(async f => {
          const bytes = new Uint8Array(await f.arrayBuffer());
          let binary = '';
          for (let i = 0; i < bytes.length; i += 8192) binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
          return btoa(binary);
        }));
        if (request !== version) return;
        csv = (await api('/api/desk/mail-import', { messages })).csv;
      }
      if (request !== version) return;
      raw.value = csv;
      await findSenders();
    } catch (err) {
      if (request === version) { upload.value = ''; result.textContent = err.message; }
    }
  }
  async function findSenders() {
    reset();
    const request = version, csv = raw.value;
    try {
      const [data, remembered] = await Promise.all([api('/api/desk/mail-inspect', { csv }), api('/api/desk/mail-preferences')]);
      if (request !== version || raw.value !== csv) return;
      snapshot = csv; available = data; saved = remembered.senders; showPeople();
    } catch (err) { if (request === version) result.textContent = err.message; }
  }
  function showPeople() {
    const wanted = new Set(requested.length ? requested : saved);
    const imported = new Set(available.senders);
    selections = [...new Set([...wanted, ...imported])].map(s =>
      h('input', { type: 'checkbox', value: s, checked: wanted.has(s), onchange: clearResult }));
    chosen.replaceChildren(h('h2', {}, 'Whose reports should be included?'),
      h('p', { class: 'dim' }, available.rows + ' rows. ' + (wanted.size ? 'Check the selected addresses, including any missing from this import.' : 'Choose the people whose findings you need.')),
      ...selections.map(s => h('label', { class: 'tick' }, s, s.value, !imported.has(s.value) && ' — absent from import')),
      h('button', { type: 'button', class: 'plain', onclick: oops(async () => {
        const senders = selected();
        if (!senders.length) return toast('Select the senders you want to remember.');
        await api('/api/desk/mail-preferences', { senders }); saved = senders; toast('Saved sender addresses only on this computer.');
      }) }, 'Remember this sender selection'),
      h('button', { type: 'button', class: 'plain', onclick: oops(async () => {
        await api('/api/desk/mail-preferences', { senders: [] }); saved = []; toast('Forgot the saved sender addresses.');
      }) }, 'Forget saved senders'));
    clearResult();
  }
  async function create() {
    if (raw.value !== snapshot) { reset(); return; }
    const input = { csv: snapshot, month: month.value, senders: selected() };
    if (!input.senders.length) { result.textContent = 'Select at least one sender.'; return; }
    const request = ++version;
    generate.disabled = true; result.textContent = 'Consolidating selected messages…';
    try {
      const r = await api('/api/desk/mail-report', input);
      if (request !== version || month.value !== input.month || raw.value !== snapshot) return;
      const coverage = (r.groups.length - r.missing_senders.length) + ' of ' + r.groups.length + ' senders have messages';
      const missing = r.missing_senders.length ? 'No messages this month from ' + r.missing_senders.join(', ') + '.' : '';
      const partial = !!missing || r.missing_findings > 0;
      const counts = r.matched + ' messages · ' + r.duplicates + ' duplicate rows · ' + r.missing_findings + ' without findings';
      const lines = [(partial ? 'Partial report' : 'Monthly findings') + ' — ' + r.month, coverage, missing, counts, r.scope];
      for (const g of r.groups) {
        lines.push('', g.sender);
        if (!g.messages.length) lines.push('No matching messages.');
        for (const m of g.messages) lines.push(`[CSV row ${m.row}] ${m.timestamp} | ${m.subject}\n${m.findings || 'No findings recorded.'}`);
      }
      result.replaceChildren(h('h2', {}, (partial ? 'Partial findings — ' : 'Consolidated findings — ') + r.month),
        h('p', {}, coverage), missing && h('p', { role: 'status' }, missing + ' Check the files and month before summarizing.'),
        h('p', {}, counts), h('p', { class: 'dim' }, r.scope),
        ...r.groups.map(g => h('details', { open: r.groups.length <= 3 }, h('summary', {}, `${g.sender} — ${g.messages.length} messages`),
          ...g.messages.map(m => h('div', {}, h('h3', {}, m.subject || 'No subject'), h('p', { class: 'dim' }, `${m.timestamp} · CSV row ${m.row}`), h('p', { style: 'white-space:pre-wrap' }, m.findings || 'No findings recorded.'))))),
        !!r.matched && h('button', { type: 'button', class: 'do', onclick: () => {
          if (request === version) save((partial ? 'partial-findings-' : 'monthly-findings-') + r.month + '.txt', lines.join('\n'));
        } }, partial ? 'Save partial report' : 'Save consolidated report'),
        r.matched === r.missing_findings
          ? h('p', { role: 'status' }, r.matched ? 'No findings to summarize. Include message bodies in the export.' : 'No messages matched. Check the month and selected senders.')
          : !missing && h('button', { type: 'button', class: 'do', onclick: oops(async () => {
            if (request !== version) return;
            await api('/api/desk/mail-synthesize', input);
            if (request === version) launch('agents');
          }) }, 'Draft executive synthesis with a local model'),
        !missing && r.matched > r.missing_findings && h('p', { class: 'dim' }, 'Optional synthesis uses selected rows on a local model. Verify every citation. No tools or email sending.'));
    } catch (err) { if (request === version) result.textContent = err.message; }
    finally { if (request === version) generate.disabled = false; }
  }
  return {show: h('div', { class: 'body report pilot-workspace' }, h('h1', {}, 'Monthly findings from email'),
    h('p', {}, 'Choose one CSV or up to 100 saved .eml messages under 1 MB combined. RattleOS reads plain text locally and ignores attachments. Sender headers are unverified.'),
    h('label', {}, 'Email files or CSV', upload), h('label', {}, 'Or paste CSV', raw), inspect,
    h('label', {}, 'Reporting month', month), chosen, generate, result), update: () => {}, go: g => {
      if (g?.find !== 'monthly') return;
      requested = Array.isArray(g.senders) ? g.senders : [];
      month.value = currentMonth;
      if (g.period === 'last') {
        const prior = new Date(today.getFullYear(), today.getMonth() - 1, 1);
        month.value = prior.getFullYear() + '-' + String(prior.getMonth() + 1).padStart(2, '0');
      } else if (/^\d{4}-(?:0[1-9]|1[0-2])$/.test(g.period || '')) month.value = g.period;
      if (available) showPeople(); else clearResult();
    }};
}
