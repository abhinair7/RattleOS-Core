'use strict';
/* Helps while somebody writes, on the sites that they allowed. It reads only the large field in which they type, never a password, a card or a line of a
   form, and only when it names an order or an invoice. A thin line stands under what the records say otherwise. One click changes it, and nothing
   changes without that click. What it shows is out of the page's reach. */
if (!globalThis.mellobell) {
  globalThis.mellobell = true;
  const TELLS = /\b(?:order|invoice)\b[^.!?\n]{0,14}\d/i, BLOCK = /^(?:P|DIV|LI|UL|OL|TR|TABLE|H[1-6]|PRE|BR|HR)$/, left = new Set();
  const host = document.createElement('div'), root = host.attachShadow({ mode: 'closed' }), look_ = new CSSStyleSheet();
  look_.replaceSync(`
    :host { all: initial; position: fixed; inset: 0; pointer-events: none; z-index: 2147483647 }
    * { box-sizing: border-box; font: 14px/1.45 system-ui }
    .line { position: fixed; height: 8px; border-bottom: 2px solid #b3530a; pointer-events: auto; cursor: pointer }
    .mark { position: fixed; min-width: 22px; height: 22px; padding: 0 6px; border: 0; border-radius: 11px; background: #b3530a; color: #fff; font-weight: 600; font-size: 12px; pointer-events: auto; cursor: pointer }
    .card { position: fixed; width: 290px; padding: 13px 15px; border-radius: 9px; background: #fff; color: #1b1b1b; box-shadow: 0 4px 22px #0004; pointer-events: auto }
    .card p { margin: 0 0 11px }
    .card button { padding: 6px 11px; border: 1px solid #bbb; border-radius: 6px; background: none; color: inherit; cursor: pointer }
    .card .main { border-color: #b3530a; background: #b3530a; color: #fff; margin-right: 7px }
    button:focus-visible { outline: 3px solid #2b6cb0; outline-offset: 2px }
    .twin { position: fixed; visibility: hidden; white-space: pre-wrap; overflow-wrap: break-word; overflow: hidden }
    @media (prefers-color-scheme: dark) { .card { background: #26262a; color: #f2f2f2 } .card button { border-color: #666 } .line { border-color: #f0a35e } }`);
  root.adoptedStyleSheets = [look_];
  const make = (tag, props = {}, ...inside) => { const e = Object.assign(document.createElement(tag), props); e.append(...inside); return e; }, key = x => `${x.was} ${x.say}`;
  let field = null, found = [], timer = 0, turn = 0, open = null, drawn = 0;

  const plain = e => e instanceof HTMLTextAreaElement, mine = e => { const x = e?.closest?.('textarea, [contenteditable]:not([contenteditable="false"])'); if (!x || plain(x)) return x || null; let top = x; while (top.parentElement?.isContentEditable) top = top.parentElement; return top; };
  // The text of a rich field, with the place of each piece. What is quoted from somebody else isn't theirs to correct.
  function pieces(e) {
    let text = ''; const parts = [];
    (function walk(node) { for (const n of node.childNodes) {
      if (n.nodeType === 3) { parts.push({ node: n, at: text.length }); text += n.data.replace(/\u00a0/g, ' '); }
      else if (n.nodeType === 1 && n.tagName !== 'BLOCKQUOTE' && n.contentEditable !== 'false') { const block = BLOCK.test(n.tagName); if (block && text && !text.endsWith('\n')) text += '\n'; walk(n); if (block && !text.endsWith('\n')) text += '\n'; }
    } })(e);
    return { text, parts };
  }
  const read = e => plain(e) ? e.value : pieces(e).text;
  function range(e, x, twin) {
    const r = document.createRange();
    if (plain(e)) { r.setStart(twin.firstChild, x.at); r.setEnd(twin.firstChild, x.to); return r; }
    const { parts } = pieces(e), at = (n, end) => { const p = parts.filter(p => end ? p.at < n : p.at <= n).pop(); return p && n - p.at <= p.node.length ? [p.node, n - p.at] : null; }, a = at(x.at, false), b = at(x.to, true);
    if (!a || !b) return null; r.setStart(...a); r.setEnd(...b); return r;
  }
  // A textarea doesn't say where its words stand, so the same text in the same shape says it.
  function twin(e) {
    const s = getComputedStyle(e), box = e.getBoundingClientRect(), t = make('div', { className: 'twin' }, `${e.value}\u200b`);
    for (const k of ['font', 'letterSpacing', 'wordSpacing', 'lineHeight', 'textIndent', 'textTransform', 'textAlign', 'direction', 'tabSize', 'padding', 'borderStyle', 'borderWidth']) t.style[k] = s[k];
    Object.assign(t.style, { left: `${box.left}px`, top: `${box.top - e.scrollTop}px`, width: `${e.clientWidth + parseFloat(s.borderLeftWidth) + parseFloat(s.borderRightWidth)}px` }); return t;
  }
  function draw() {
    drawn = 0; root.replaceChildren(); if (!field?.isConnected || !found.length) return host.remove();
    if (!host.isConnected) document.documentElement.append(host);
    const box = field.getBoundingClientRect(), t = plain(field) ? twin(field) : null; if (t) root.append(t); let place = null;
    for (const x of found) for (const r of range(field, x, t)?.getClientRects() || []) {
      if (r.bottom > box.bottom + 2 || r.top < box.top - 2 || !r.width) continue;
      const line = make('div', { className: 'line', title: x.say, onclick: e => e.isTrusted && show(x) }); Object.assign(line.style, { left: `${r.left}px`, top: `${r.bottom - 7}px`, width: `${r.width}px` }); root.append(line); if (x === open) place ||= r;
    }
    const mark = make('button', { className: 'mark', type: 'button', ariaLabel: `Mellobell: ${found.length} to look at`, onclick: e => e.isTrusted && show(open ? null : found[0]) }, String(found.length));
    Object.assign(mark.style, { left: `${Math.min(box.right, innerWidth) - 32}px`, top: `${Math.min(box.bottom, innerHeight) - 32}px` }); root.append(mark);
    if (open) card(open, place || box);
  }
  function card(x, by) {
    const next = found[found.indexOf(x) + 1] || null, gone = () => { found = found.filter(y => y !== x); show(next); };
    const c = make('div', { className: 'card', role: 'dialog', ariaLabel: 'Mellobell' }, make('p', {}, x.say), ...(x.now ? [make('button', { className: 'main', type: 'button', onclick: e => { if (e.isTrusted && put(x)) gone(); } }, x.was.startsWith('??') ? `Put in ${x.now}` : `Change to ${x.now}`)] : []), make('button', { type: 'button', onclick: e => { if (e.isTrusted) { left.add(key(x)); gone(); } } }, 'Leave it'));
    root.append(c); const high = c.offsetHeight, low = by.bottom + 8 + high < innerHeight; Object.assign(c.style, { left: `${Math.max(8, Math.min(by.left, innerWidth - 298))}px`, top: `${Math.max(8, low ? by.bottom + 8 : by.top - 8 - high)}px` });
  }
  function show(x) { open = x; draw(); }
  // The change goes in as if it were typed, so the page notices it and undo takes it back.
  function put(x) {
    if (read(field).slice(x.at, x.to) !== x.was) return false; field.focus();
    if (plain(field)) field.setSelectionRange(x.at, x.to); else { const r = range(field, x), s = getSelection(); if (!r) return false; s.removeAllRanges(); s.addRange(r); }
    return document.execCommand('insertText', false, x.now);
  }
  async function look() {
    const now = ++turn, e = field, text = e ? read(e).slice(0, 5000) : ''; let said = {};
    if (TELLS.test(text)) try { said = await chrome.runtime.sendMessage({ do: 'write', text }) || {}; } catch { /* The extension was renewed or Mellobell is closed. Then it just stays quiet. */ }
    if (now !== turn || e !== field || text !== read(e).slice(0, 5000)) return;
    found = (said.things || []).filter(x => !left.has(key(x))); open = null; draw();
  }
  addEventListener('input', e => { const f = e.isTrusted && mine(e.composedPath()[0]); if (!f) return; if (field !== f) { field = f; open = null; } found = []; draw(); clearTimeout(timer); timer = setTimeout(look, 500); }, true);
  addEventListener('keydown', e => { if (e.isTrusted && e.key === 'Escape' && open) { e.stopPropagation(); show(null); } }, true);
  root.addEventListener('mousedown', e => e.preventDefault());  // The cursor stays where they write.
  for (const what of ['scroll', 'resize']) addEventListener(what, () => { if (found.length && !drawn) drawn = requestAnimationFrame(draw); }, { capture: true, passive: true });
}
