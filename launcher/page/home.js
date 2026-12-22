'use strict';
/* The desktop itself: four jobs in large type. The one in view changes the scene behind them. */
const JOBS = [
  ['agent', 'Set up an agent', 'Describe a problem, pick what it may read and change, and watch it work. The Rattle kernel decides every step.', 'hall', () => launch('agents')],
  ['train', 'Train a model', 'Predict stops, delays or demand from your own records, and see how often it is right.', 'listen', () => launch('bases', { at: 'train' })],
  ['app', 'Make an app', 'Give your team a page to look things up and enter them. It works in a minute, and the code is yours.', 'day', () => launch('bases', { at: 'app' })],
  ['base', 'Open a database', 'Keep track of anything, with undo, backups, an API and exports to SQL or Parquet.', 'servers', () => launch('bases', { at: 'new' })],
];
let scene;
function stageTo(id) {
  const job = JOBS.find(j => j[0] === id); if (scene === id || !job) return; scene = id;
  document.body.dataset.scene = job[3]; for (const e of $('scenes').children) e.classList.toggle('on', e.dataset.scene === job[3]);
  for (const b of $('jobs').children) b.setAttribute('aria-current', String(b.dataset.job === id));
}
function home() {
  $('scenes').replaceChildren(...JOBS.map(([, , , art]) => h('i', { 'data-scene': art, style: `background-image:url(/art/${art}.jpg)` })));
  $('jobs').replaceChildren(...JOBS.map(([id, name, about, , go]) => h('button', { 'data-job': id, onmouseenter: () => stageTo(id), onfocus: () => stageTo(id), onclick: go }, h('b', {}, name), h('span', {}, h('em', {}, about))))); scene = null; stageTo('agent');
}
// The picture answers the pointer a little, as a view through a window does.
if (!calm) addEventListener('pointermove', e => { if (e.target.closest?.('.win')) return; const s = $('scenes').style; s.setProperty('--x', (e.clientX / innerWidth - .5) * -14 + 'px'); s.setProperty('--y', (e.clientY / innerHeight - .5) * -8 + 'px'); }, { passive: true });
