'use strict';
/* Take rows out of one window and drop them on something that can use them. The kernel is asked before anything can be dropped. */
const TAKERS = { assistant: ['Ask about it', 'assistant'], flows: ['Use it in a workflow', 'flows'], agents: ['Give it to an agent', 'agent'], bases: ['Make a table of it', 'bases'] };
const cellsAt = r => [...r.cells].filter((c, i) => !c.matches('.acts,.pic,.row,[data-secret=apart]') && (r.parentNode.tagName !== 'TBODY' || i || !/^$/.test(r.closest('table').tHead?.rows[0]?.cells[0]?.innerText.trim() ?? 'x')) && !(r.parentNode.tagName === 'THEAD' && !i && !c.innerText.trim()) && !r.closest('table').tBodies[0]?.rows[0]?.cells[i]?.matches('.acts,.pic'));
const inCell = c => { const small = c.querySelector('small'), more = small ? small.innerText.trim().replace(/\s+/g, ' ') : '', all = c.innerText.trim().replace(/\s+/g, ' '); return [more && all.endsWith(more) ? all.slice(0, -more.length).trim() : all, more && all.endsWith(more) ? more : '']; };
function lifted(table, rows, from) {
  if (table.closest('div[data-secret=apart]')) return toast('It shows a column that is kept from AI, so it can’t be handed on.', true);
  const heads = table.tHead ? cellsAt(table.tHead.rows[0]).map(c => c.innerText.trim()) : [], pairs = rows.map(r => cellsAt(r).map(inCell)).filter(r => r.some(c => c[0])); if (!pairs.length) return null;
  // A second line in a cell is a column of its own.
  const two = pairs[0].map((_, i) => pairs.some(r => r[i]?.[1])), columns = pairs[0].flatMap((_, i) => { const name = heads[i] || `Column ${i + 1}`; return two[i] ? [name, `${name} details`] : [name]; }), all = pairs.map(r => r.flatMap((c, i) => two[i] ? c : [c[0]])), one = APPS[from].name;
  // Rows that no assistant on another computer may read, whichever window shows them. The kernel then treats them like a private window's.
  return { from, source: table.closest('[data-secret]') ? 'private' : from, columns, rows: all, name: all.length === 1 ? all[0].filter(Boolean).slice(0, 2).join(', ').slice(0, 48) : `${all.length.toLocaleString()} rows of ${one}` };
}
const tabbed = (d, most = 11000) => { const lines = [d.columns, ...d.rows].map(r => r.map(c => c.replace(/\t/g, ' ')).join('\t')); let text = '', n = 0; for (const l of lines) { if (text.length + l.length > most) break; text += `${l}\n`; n++; } return n < lines.length ? `${text}(The first ${n - 1} of ${d.rows.length} rows)` : text.trim(); };
const sheeted = d => [d.columns, ...d.rows].map(r => r.map(c => /[",\n]/.test(c) ? `"${c.replace(/"/g, '""')}"` : c).join(',')).join('\n');
const mayTake = (from, text) => api('/api/desk/carry', { from, text, model: localStorage.getItem('model') });
async function give(to, d) {
  try {
    const said = (await mayTake(d.source, tabbed(d)))[to]; if (!said.ok) return toast(said.why, true);
    if (to !== 'bases') return launch(to, { take: d });
    const made = await api('/api/desk/bases', { do: 'create', name: `${APPS[d.from].name}, ${new Date().toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}`.replace(/:/g, '.'), table: APPS[d.from].name, csv: sheeted(d) });
    launch('bases', { id: made.id, table: made.tables?.[0]?.name || APPS[d.from].name }); toast('It is a table of your own now. The original didn’t change.');
  } catch (e) { toast(e.message, true); }
}
const givings = row => { const from = [...open.values()].find(w => w.el.contains(row))?.id, table = row.closest('table'); return !from ? [] : Object.entries(TAKERS).map(([to, [name]]) => [name, () => { const d = lifted(table, [row], from); if (d) give(to, d); }]); };
addEventListener('pointerdown', e => {
  if (e.button || e.pointerType === 'touch') return; const at = e.target.closest('tbody tr, thead tr'), w = at && [...open.values()].find(w => w.el.contains(at)); if (!w || e.target.closest('button,input,select,a,label,textarea,summary')) return;
  const table = at.closest('table'), rows = at.parentNode.tagName === 'THEAD' ? [...table.tBodies].flatMap(b => [...b.rows]) : [at], x = e.clientX, y = e.clientY; let chip, shelf, d, over;
  const move = m => {
    if (!chip) {
      if (Math.hypot(m.clientX - x, m.clientY - y) < 8) return; d = lifted(table, rows, w.id); if (!d) return end(); getSelection().removeAllRanges(); document.body.classList.add('carrying');
      chip = h('div', { class: 'carried' }, h('b', {}, d.name)); const boxes = Object.entries(TAKERS).map(([to, [name, art]]) => h('div', { class: 'taker', 'data-to': to }, h('img', { src: `/art/icons/${art}.webp`, alt: '' }), h('b', {}, name), h('small', {}, 'Asking the kernel…')));
      shelf = h('div', { class: 'shelf' }, boxes); $('world').append(shelf, chip);
      mayTake(d.source).then(said => boxes.forEach(b => { const s = said[b.dataset.to]; b.classList.toggle('no', !s.ok); b.classList.toggle('yes', s.ok); b.querySelector('small').textContent = s.why; }), err => { toast(err.message, true); end(); });
    }
    m.preventDefault(); chip.style.transform = `translate(${m.clientX + 12}px,${m.clientY + 12}px)`; const to = document.elementFromPoint(m.clientX, m.clientY)?.closest('.taker'); if (to !== over) { over?.classList.remove('over'); over = to; over?.classList.add('over'); }
  };
  const end = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', drop); removeEventListener('pointercancel', end); removeEventListener('keydown', key, true); chip?.remove(); shelf?.remove(); document.body.classList.remove('carrying'); };
  const drop = () => { const to = over; end(); if (to?.classList.contains('yes')) give(to.dataset.to, d); else if (to?.classList.contains('no')) toast(to.querySelector('small').textContent, true); }, key = k => { if (k.key === 'Escape' && chip) { k.preventDefault(); k.stopPropagation(); end(); } };
  addEventListener('pointermove', move); addEventListener('pointerup', drop); addEventListener('pointercancel', end); addEventListener('keydown', key, true);
});
