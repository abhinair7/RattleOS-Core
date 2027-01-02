'use strict';
/* What one tap brings: at most eight large tiles, as in a car, while Mello steps aside for them. A tile is a question that somebody asks with a finger.
   Mello answers it aloud in one sentence, and no list opens. Everything that can be set lies behind the last one. */
const TILES = [  // The drawer that it needs, its name, its lines, and what it asks: when something waits there, and else.
  ['order', 'Orders', 'M4 8l8-4 8 4v8l-8 4-8-4zM4 8l8 4 8-4M12 12v8', 'Which orders can ship?'],
  ['invoice', 'Money', 'M3 7h18v10H3zM12 9.500a2.500 2.500 0 1 0 0 5 2.500 2.500 0 0 0 0-5zM6 12h.01M18 12h.01', 'Who owes us money?'],
  ['product', 'Stock', 'M4 4v16M20 4v16M4 9.500h16M4 17h16M7 9.500V6h4v3.500M13 17v-4h4v4', 'What is running low?'],
  ['customer', 'Customers', 'M4.500 10.500V20h15v-9.500M3 10.500L5 4h14l2 6.500zM10 20v-5.500h4V20', 'Who are our best customers?'],
  ['machine', 'Machines', 'M10.500 3h3l.5 2.300 1.900.8 2-1.200 2.100 2.100-1.200 2 .8 1.900 2.300.6v3l-2.300.5-.8 1.900 1.200 2-2.100 2.100-2-1.200-1.900.8-.5 2.300h-3l-.5-2.300-1.900-.8-2 1.200-2.100-2.100 1.200-2-.8-1.900-2.300-.5v-3l2.300-.6.8-1.900-1.200-2 2.100-2.100 2 1.200 1.900-.8zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z', 'Which machines are stopped?', 'Which machine stops most?'],
  ['purchase', 'Purchases', 'M3 4.500h2.500L8 15.500h9.500l2-8H6.200M9.500 19.500h.01M16.500 19.500h.01', 'Which supplier is late?', 'What should we order next?'],
  ['person', 'People', 'M12 11a3.500 3.500 0 1 0 0-7 3.500 3.500 0 0 0 0 7zM5 20c.6-4 3.400-6 7-6s6.400 2 7 6', 'Who is off next week?'],
];
const ALL = 'M5 5h5v5H5zM14 5h5v5h-5zM5 14h5v5H5zM14 14h5v5h-5z';
// Only for what this company has, and what waits there is the small number on it.
const tilesOf = drawers => TILES.flatMap(([id, name, path, ask, else_]) => { const d = drawers.find(d => d.id === id); if (!d || !d.count) return []; const waits = parseInt(d.waits, 10) || 0; return [{ name, path, waits, ask: waits || !else_ ? ask : else_ }]; });
const tray8 = h('nav', { id: 'tiles', hidden: true, 'aria-label': 'What do you want to know?', onkeydown: e => {
  const all = [...tray8.children], at = all.indexOf(document.activeElement), wide = getComputedStyle(tray8).gridTemplateColumns.split(' ').length, to = { ArrowRight: at + 1, ArrowLeft: at - 1, ArrowDown: at + wide, ArrowUp: at - wide }[e.key]; if (to !== undefined && all[to]) { e.preventDefault(); all[to].focus(); }
} });
function tiled(on) {
  aside8.setAttribute('aria-expanded', on); aside8.title = on ? 'Hide the tiles' : 'Show the tiles'; aside8.setAttribute('aria-label', aside8.title); document.body.classList.toggle('tiled', on); sight.steps = on ? 1 : 0; move(); if (tray8.hidden === !on) return; if (!tray8.isConnected) talk.today.after(tray8); tray8.hidden = !on; if (!on) return need.focus({ preventScroll: true });
  const one = ({ name, path, waits }, go) => h('button', { type: 'button', 'aria-label': waits ? `${name}, ${waits} waiting` : name, onclick: go }, h('i', {}, icon(path), waits > 0 && h('small', {}, waits)), h('span', {}, name));
  tray8.replaceChildren(...tilesOf(office.rooms.flatMap(r => r.drawers)).map(t => one(t, () => { tiled(false); tell(t.ask, 'say'); })), one({ name: 'Everything', path: ALL }, () => { tiled(false); talk.door.click(); })); tray8.firstChild.focus({ preventScroll: true });
}
const aside8 = h('button', { type: 'button', id: 'side', 'aria-expanded': 'false', 'aria-label': 'Show the tiles', title: 'Show the tiles', onclick: () => tiled(tray8.hidden) }, icon(ALL));
document.body?.append(aside8);
addEventListener('keydown', e => { if (e.key === 'Escape' && !tray8.hidden) { e.preventDefault(); tiled(false); } }, true);
document.addEventListener('pointerdown', e => { if (!tray8.hidden && !e.target.closest('#tiles,#home,#side,#front form')) tiled(false); });

/* Whoever opens it is welcomed by voice, with the one thing that needs them. A browser is silent until somebody touches the page, so before that the
   voice of the computer itself says it. Where there is none, it says so at the first touch. */
const arrival = { due: true, last: 0 }; document.addEventListener('visibilitychange', () => { if (!document.hidden && Date.now() - arrival.last > 4 * 36e5) arrival.due = true; });
const greeting = (words, hour) => `Good ${hour < 12 ? 'morning' : hour < 18 ? 'afternoon' : 'evening'}. ${words.replace(/^Good \w+\.\s*/, '')}`.trim();
async function welcome(words) {
  if (!arrival.due || !words || document.hidden || !alone() || hear.on || talk.turns.children.length) return; Object.assign(arrival, { due: false, last: Date.now() }); if (!spoken.on || sessionStorage.getItem('welcomed')) return; sessionStorage.setItem('welcomed', '1');
  const text = greeting(words, new Date().getHours()); if (navigator.userActivation?.hasBeenActive) return speak(text);
  const hush = () => { arrival.hushed = true; api('/api/desk/aloud', {}).catch(() => {}); }, touch = ['pointerdown', 'keydown']; touch.forEach(k => addEventListener(k, hush, { once: true, capture: true }));
  nod(); mood('speak'); const beat_ = setInterval(() => { sight.word = 1; }, 190), said = await api('/api/desk/aloud', { text }).then(a => a.said, () => false); clearInterval(beat_); touch.forEach(k => removeEventListener(k, hush, true)); if (sight.mood === 'speak') mood('rest');
  if (!said && !arrival.hushed) addEventListener('pointerdown', () => { if (!talk.turns.children.length && !hear.on) speak(text); }, { once: true });
}
const QUIET_ = /^(?:please )?(?:be quiet|do ?n.?t (?:talk|speak)(?: to me)?|stop (?:talking|speaking)(?: to me)?|no voice|mute|voice off)(?: please)?$/, ALOUD_ = /^(?:please )?(?:(?:talk|speak)(?: to me)?(?: again)?|unmute|voice on)(?: please)?$/;
// "Be quiet" holds until somebody says otherwise. It gives the sentence to answer with, or nothing.
function voiced(text) { const t = plainly(text), on = ALOUD_.test(t); if (!on && !QUIET_.test(t)) return ''; localStorage.setItem('speak', on ? 'on' : 'off'); label(); if (!on) window.speechSynthesis?.cancel(); return on ? 'Gladly. I’ll speak again.' : 'All right. From now on I only write.'; }
