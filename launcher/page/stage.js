'use strict';
/* A window that is one real object. The object carries the data, one line says what it means, one button does the obvious thing, and
   each chapter opens a drawer with the detail. `build` gets the studio and gives back the object. Without 3D graphics the words and
   the drawers work as before. A window without `build` shows a photograph instead, with `picture`, and `row` puts things under it. */
function standing(w, { label, view, aside, build }) {
  const place = h('div', { class: 'stage3', role: 'group', 'aria-label': label }), words = h('header', { 'aria-live': 'polite' }), chapters = h('nav', { 'aria-label': 'Detail' }), inside = h('div', { class: 'body report' }), title = h('h2', {}), shutter = h('button', { class: 'plain', type: 'button', onclick: () => open('') }, 'Close');
  const drawer = h('section', { class: 'drawer', hidden: true, onkeydown: e => { if (e.key === 'Escape') { e.stopPropagation(); open(''); } } }, h('div', { class: 'drawer-top' }, title, shutter), inside), under = h('div', { class: 'plinth' }), root = h('div', { class: 'standing' }, place, words, chapters, drawer);
  // In a narrow window the camera steps back, so that the object leaves room for the words.
  const seat = ([to, from]) => { const k = Math.min(1.6, Math.max(1, 1.3 / (place.clientWidth / Math.max(1, place.clientHeight) || 1.3), 1080 / (place.clientWidth || 1080))); return [to, from.map((v, i) => to[i] + (v - to[i]) * k)]; };
  // Without 3D graphics the first chapter takes the object's place.
  const flat = () => { root.classList.add('bare'); if (!at && all.length) open(all[0].id); };
  let show, model, all = [], at = '', told, wish = '';
  const ready = (async () => { if (!build) return root.classList.add('photo'); try { const { Studio } = await import('/three/studio.js'); if (!w.el.isConnected) return; show = new Studio(place, { ...view[2], from: seat(view)[1], at: view[0] }); model = await build(show); show.onlost = flat; show.back = () => show.fly(...seat(at ? aside : view)); return model; } catch (e) { console.warn(e); flat(); } })();
  // In a low window the list scrolls instead of running into the words.
  const fit = new ResizeObserver(() => { chapters.style.maxHeight = `${Math.max(96, chapters.offsetTop + chapters.offsetHeight - words.offsetTop - words.offsetHeight - 16)}px`; }); fit.observe(root); fit.observe(words);
  w.closed = () => { fit.disconnect(); show?.end(); };
  function fillIn() { const c = all.find(x => x.id === at); if (!c || c.stay && told === at) return; title.textContent = c.title; drawer.classList.toggle('wide', !!c.wide); const y = inside.scrollTop; inside.replaceChildren(...[c.draw()].flat(4).filter(x => x != null && x !== false && x !== true && x !== '')); const same = inside.querySelector('h2,h3'); if (same?.firstChild?.textContent === c.title) same.remove(); inside.scrollTop = told === at ? y : 0; told = at; }
  // Sent here from elsewhere. What is open already stays open, and what isn't there yet opens once it is.
  function turn(id) {
    if (id && id === at) { told = ''; fillIn(); } else if (id && !all.some(c => c.id === id)) wish = id; else open(id);
  }
  function open(id) {
    wish = '';
    const from = at; at = all.some(c => c.id === id) && id !== at ? id : ''; drawer.hidden = !at; root.classList.toggle('opened', !!at); for (const b of chapters.children) b.setAttribute('aria-expanded', String(b.dataset.id === at));
    if (at) { fillIn(); shutter.focus({ preventScroll: true }); } else { told = ''; chapters.querySelector(`[data-id="${from}"]`)?.focus({ preventScroll: true }); } if (show && !!from !== !!at) show.fly(...seat(at ? aside : view), 900);
  }
  return {
    root, ready, open: turn, get at() { return at; }, get show() { return show; }, get model() { return model; },
    say(head, text, ...acts) { words.replaceChildren(h('h1', {}, head), text ? h('p', {}, text) : '', h('div', { class: 'acts' }, acts)); },
    picture(src, alt) { root.classList.toggle('object', /\/(objects|goods|materials)\//.test(src)); const now = place.lastChild; if (now?.getAttribute('src') === src) return; const next = h('img', { src, alt: alt || '', class: /\/(objects|goods|materials)\//.test(src) ? 'thing-shot' : '', draggable: false }); place.append(next); next.decode().catch(() => {}).then(() => { next.classList.add('on'); setTimeout(() => { while (place.firstChild !== next && next.isConnected) place.firstChild.remove(); }, 700); }); },
    row(...things) { if (!under.isConnected) root.insertBefore(under, drawer); under.replaceChildren(...things.flat()); root.classList.toggle('rowed', !!under.children.length); },
    // The things to pick from, in place of chapters: [id, title, what it comes to, kind]. Picking one changes the picture and the words.
    choices(list, picked, go, ...more) { const had = document.activeElement?.closest?.('.standing nav') === chapters && document.activeElement.dataset.id; chapters.className = 'choices'; chapters.replaceChildren(...list.map(([id, title, note, kind]) => h('button', { type: 'button', 'data-id': id, 'aria-pressed': String(id === picked), onclick: () => go(id) }, h('b', {}, title), h('span', { class: kind || '' }, note))), ...more.filter(Boolean)); if (had) chapters.querySelector(`[data-id="${had}"]`)?.focus({ preventScroll: true }); },
    // What hangs on what: photographs in a line, each one a step on from the last.
    chain(nodes, apart) { this.row(nodes.map(({ src, name, note, kind, go, is }) => h('button', { type: 'button', ...is, onclick: e => is ? pointAt(aim(e.currentTarget)) : go() }, h('img', { src, alt: '', draggable: false }), h('b', {}, name), h('span', { class: kind || '' }, note)))); under.classList.add('chain'); under.classList.toggle('apart', !!apart); },
    // [id, title, what it comes to, whether it needs someone, draw, whether what was drawn stays until the drawer closes, whether it needs the width]
    chapters(list) { all = list.filter(Boolean).map(([id, title, note, kind, draw, stay, wide]) => ({ id, title, note, kind, draw, stay, wide })); chapters.className = all.length > 6 ? 'choices' : ''; const had = document.activeElement?.closest?.('.standing nav') === chapters && document.activeElement.dataset.id; chapters.replaceChildren(...all.map(c => h('button', { type: 'button', 'data-id': c.id, 'aria-expanded': String(c.id === at), onclick: () => open(c.id) }, h('b', {}, c.title), h('span', { class: c.kind || '' }, c.note)))); if (had) chapters.querySelector(`[data-id="${had}"]`)?.focus({ preventScroll: true }); const sent = wish; if (all.length) wish = ''; if (at && !all.some(c => c.id === at)) open(''); else fillIn(); if (sent && sent !== at && all.some(c => c.id === sent)) open(sent); },
  };
}

/* A window that begins with a question. The answer is typed large, and the lines under it are answers that others gave. */
function question({ src, head, text, hint, label, go, does, more = [], picks = [], note, max = 4000 }) {
  const box = go && h('textarea', { rows: 1, maxLength: max, placeholder: hint, 'aria-label': label || head, onkeydown: e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } } }), form = go && h('form', { onsubmit: e => { e.preventDefault(); const said = box.value.trim(); if (said) go(said); else box.focus(); } }, box, h('div', { class: 'acts' }, does, more), note);
  const lines = picks.map(([name, about, pick, shots]) => h('button', { type: 'button', onclick: pick }, shots && h('span', { class: 'shots', 'aria-hidden': 'true' }, shots.map(s => h('img', { src: s, alt: '' }))), h('b', {}, name), about && h('small', {}, about))), root = h('div', { class: `question ${/\/objects\//.test(src) ? 'object' : ''}` }, src && h('img', { class: 'backdrop', src, alt: '', draggable: false }), h('header', {}, h('h1', {}, head), text && h('p', {}, text)), form || '', h('nav', { 'aria-label': 'Or start from one of these' }, lines));
  return { root, box };
}
