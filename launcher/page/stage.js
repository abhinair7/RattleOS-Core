'use strict';
/* A window that is one real object. The object carries the data, one line says what it means, one button does the obvious thing, and
   each chapter opens a drawer with the detail. `build` gets the studio and gives back the object. Without 3D graphics the words and
   the drawers work as before. A window without `build` shows a photograph instead, with `picture`, and `row` puts things under it. */
/* The pictures in art/stage: how large each is, around what a ring is drawn (x, y and its radius, in pixels) and where the light inside
   falls (its middle and its reach, in percent). */
const ON_STAGE = { mill: [1277, 916, [676, 262, 168], [52.5, 40, 29, 37]], lathe: [1340, 883, [482, 320, 136], [47, 37, 25, 34]], laser: [1361, 885, [790, 224, 116], [57, 32, 34, 30]], clean: [945, 826, [628, 226, 124], [62, 26, 34, 30]], oven: [1348, 821, [766, 284, 188], [54, 40, 26, 36]], tester: [1109, 882, [252, 324, 122], [28, 38, 30, 42]], printer: [1213, 904, [642, 322, 150], [53, 38, 19, 27]] };
const drawn = (tag, props, ...inside) => { const e = document.createElementNS(SVG, tag); for (const k in props) e.setAttribute(k, props[k]); e.append(...inside); return e; };
// A ring around the part that wears: how long it has run, on a dial where every earlier one that failed left a mark.
function dial(picture, { now, marks = [], tag }) {
  const [wide, high, [cx, cy, r]] = ON_STAGE[picture], most = Math.max(now, ...marks, 1) * 1.15, step = 10 ** Math.floor(Math.log10(most / 8)), each = [1, 2, 5, 10].map(k => k * step).find(k => most / k <= 24), whole = Math.ceil(most / each) * each;
  const at = (v, q) => { const t = v / whole * 2 * Math.PI - Math.PI / 2; return [cx + q * Math.cos(t), cy + q * Math.sin(t)]; }, spoke = (v, a, b, kind) => drawn('path', { class: kind, d: `M${at(v, a)}L${at(v, b)}` }), [x, y] = at(now, r), [tx, ty] = at(now, r + 20), left = tx < cx;
  return [drawn('svg', { class: 'dial', viewBox: `0 0 ${wide} ${high}`, 'aria-hidden': 'true' }, drawn('circle', { cx, cy, r }), ...Array.from({ length: Math.round(whole / each) }, (_, i) => spoke(i * each, r, r + (i % 5 ? 7 : 14), 'tick')), drawn('path', { class: 'run', pathLength: 1, d: `M${at(0, r)}A${r} ${r} 0 ${now / whole > .5 ? 1 : 0} 1 ${x} ${y}` }), ...marks.map(v => spoke(v, r - 17, r - 4, 'fell'))),
    h('p', { class: `dial-tag ${left ? 'left' : ''}`, style: `left:${tx / wide * 100}%;top:${ty / high * 100}%` }, h('b', {}, tag[0]), tag[1])];
}
function standing(w, { label, view, aside, build, span }) {
  const place = h('div', { class: 'stage3', role: 'group', 'aria-label': label }), words = h('header', { 'aria-live': 'polite' }), chapters = h('nav', { 'aria-label': 'Detail' }), inside = h('div', { class: 'body report' }), title = h('h2', {}), shutter = h('button', { class: 'plain', type: 'button', onclick: () => open('') }, 'Close');
  const drawer = h('section', { class: 'drawer', hidden: true, onkeydown: e => { if (e.key === 'Escape') { e.stopPropagation(); open(''); } } }, h('div', { class: 'drawer-top' }, title, shutter), inside), under = h('div', { class: 'plinth' }), root = h('div', { class: 'standing' }, place, words, chapters, drawer);
  // In a narrow window the camera steps back, so that the object leaves room for the words.
  const step = ([to, from]) => { const k = Math.min(1.6, Math.max(1, 1.3 / (place.clientWidth / Math.max(1, place.clientHeight) || 1.3), 1080 / (place.clientWidth || 1080))); return [to, from.map((v, i) => to[i] + (v - to[i]) * k)]; };
  // `span` says how large the object is: its left, right, lower and upper end. Then the camera stands where it fills the room that is left:
  // beside the words, between them and the list in a narrow window, or beside an open chapter.
  const fill = ([to, from]) => {
    const W = place.clientWidth || 1180, H = place.clientHeight || 760, [l, r, b, t] = span, long = Math.hypot(...from.map((v, i) => v - to[i])), end = e => e.offsetLeft + e.offsetWidth;
    const rooms = at && W - drawer.offsetWidth > 200 ? [[16, W - drawer.offsetWidth - 16, 48, H - 16]] : [[Math.max(end(words), end(chapters)) + 20, W - 24, 48, H - 24], [16, W - 16, words.offsetTop + words.offsetHeight + 12, chapters.offsetTop - 12]];
    const [p, x, y] = rooms.map(([x0, x1, y0, y1]) => [Math.max(4, Math.min((x1 - x0) / (r - l), (y1 - y0) / (t - b))), (x0 + x1) / 2, (y0 + y1) / 2]).sort((a, b) => b[0] - a[0])[0], far = H / p / 2 / Math.tan(view[2].fov * Math.PI / 360), goal = [(l + r) / 2 + (W / 2 - x) / p, (b + t) / 2 + (y - H / 2) / p, 0];
    if (show) show.controls.maxDistance = Math.max(view[2].far, far * 1.4); return [goal, goal.map((v, i) => v + (from[i] - to[i]) / long * far)];
  };
  const seat = pair => span ? fill(pair) : step(pair), resting = () => seat(at ? aside : view); let moved, stood = '';
  // The camera follows when the room changes, unless a person has moved it.
  const follow = () => { if (!span || !show || moved || !show.controls.enabled) return; const now = resting(), said = now.flat().map(v => v.toFixed(1)).join(); if (said === stood) return; stood = said; show.fly(...now, 1); };
  // Without 3D graphics the first chapter takes the object's place.
  const flat = () => { root.classList.add('bare'); if (!at && all.length) open(all[0].id); };
  let show, model, all = [], at = '', told, wish = '';
  const ready = (async () => { if (!build) return root.classList.add('photo'); try { const { Studio } = await import('/three/studio.js'); if (!w.el.isConnected) return; const [to, from] = resting(); show = new Studio(place, { ...view[2], from, at: to }); show.controls.addEventListener('start', () => { moved = true; }); model = await build(show); show.onlost = flat; show.back = () => { moved = false; show.fly(...resting()); }; follow(); return model; } catch (e) { console.warn(e); flat(); } })();
  // In a low window the list scrolls instead of running into the words.
  const fit = new ResizeObserver(() => { chapters.style.maxHeight = `${Math.max(96, chapters.offsetTop + chapters.offsetHeight - words.offsetTop - words.offsetHeight - 16)}px`; follow(); }); fit.observe(root); fit.observe(words);
  w.closed = () => { fit.disconnect(); show?.end(); };
  function fillIn() { const c = all.find(x => x.id === at); if (!c || c.stay && told === at) return; title.textContent = c.title; drawer.classList.toggle('wide', !!c.wide); const y = inside.scrollTop; inside.replaceChildren(...[c.draw()].flat(4).filter(x => x != null && x !== false && x !== true && x !== '')); const same = inside.querySelector('h2,h3'); if (same?.firstChild?.textContent === c.title) same.remove(); inside.scrollTop = told === at ? y : 0; told = at; }
  // Sent here from elsewhere. What is open already stays open, and what isn't there yet opens once it is.
  function turn(id) {
    if (id && id === at) { told = ''; fillIn(); } else if (id && !all.some(c => c.id === id)) wish = id; else open(id);
  }
  function open(id) {
    wish = '';
    const from = at; at = all.some(c => c.id === id) && id !== at ? id : ''; drawer.hidden = !at; root.classList.toggle('opened', !!at); for (const b of chapters.children) b.setAttribute('aria-expanded', String(b.dataset.id === at));
    if (at) { fillIn(); shutter.focus({ preventScroll: true }); } else { told = ''; chapters.querySelector(`[data-id="${from}"]`)?.focus({ preventScroll: true }); } if (show && !!from !== !!at) { moved = false; show.fly(...resting(), 900); }
  }
  return {
    root, ready, open: turn, get at() { return at; }, get show() { return show; }, get model() { return model; },
    say(head, text, ...acts) { words.replaceChildren(h('h1', {}, head), text ? h('p', {}, text) : '', h('div', { class: 'acts' }, acts)); },
    picture(src, alt) { root.classList.toggle('object', /\/(objects|goods|materials)\//.test(src)); const now = place.lastChild; if (now?.getAttribute('src') === src) return; const next = h('img', { src, alt: alt || '', class: /\/(objects|goods|materials)\//.test(src) ? 'thing-shot' : '', draggable: false }); place.append(next); next.decode().catch(() => {}).then(() => { next.classList.add('on'); setTimeout(() => { while (place.firstChild !== next && next.isConnected) place.firstChild.remove(); }, 700); }); },
    /* The front of a window as a scene. The thing that needs somebody stands in the hall, with its name behind it, as large as fits.
       The light in it is on while it runs. `line` says what it means, and what is in the drawers is listed below, always in the same place. */
    scene({ word, line, acts = [], picture, thing: held, lit, ring, alt }) {
      root.classList.add('photo', 'staged'); const [wide, high,, light] = held ? [1000, 1000, null, [50, 50, 90, 90]] : ON_STAGE[picture], key = `${held || picture} ${word}`;
      let unit = place.querySelector('.unit:not(.gone)'), name = place.querySelector('.giant');
      if (unit?.dataset.key !== key) {
        const shot = kind => h('img', { src: held ? thing(held) : `/art/stage/${picture}.webp`, class: kind, width: wide, height: high, alt: kind === 'dark' ? alt || word : '', draggable: false }), pen = document.createElement('canvas').getContext('2d'), old = unit;
        // A long name of several words takes two lines, so that it stays large. A number stays beside its word.
        const cut = word.length > 9 ? word.search(/ [^\s\d]\S*$/) : -1, lines = cut > 0 ? [word.slice(0, cut), word.slice(cut + 1)] : [word];
        name = h('div', { class: 'giant', 'aria-hidden': 'true' }, lines.join('\n')); unit = h('div', { class: held ? 'unit held' : 'unit', 'data-key': key }, shot('dark'), shot('lit'), h('div', { class: 'over' })); unit.style.setProperty('--light', `ellipse ${light[2]}% ${light[3]}% at ${light[0]}% ${light[1]}%`);
        old?.remove(); place.replaceChildren(name, unit); pen.font = `600 100px ${getComputedStyle(name).fontFamily}`; root.style.setProperty('--em', Math.max(1, ...lines.map(l => pen.measureText(l).width / 100 - .05 * l.length)).toFixed(3)); root.style.setProperty('--lines', lines.length);
        unit.firstChild.decode().catch(() => {}).then(() => unit.classList.add('here'));
      }
      unit.classList.toggle('lit', !!lit); const drew = JSON.stringify(ring || ''); if (unit.dataset.ring !== drew) { unit.dataset.ring = drew; unit.lastChild.replaceChildren(...ring ? dial(picture, ring) : []); }
      words.replaceChildren(h('h1', { class: 'unseen' }, word), h('p', {}, line), h('div', { class: 'acts' }, acts));
    },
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
