'use strict';
/* Mello: thirty fine gold lines around a calm light. It has no face, and it is polite all the same. It rests quietly and is there for whoever sits in
   front of it. It looks down at what somebody writes, opens and grows still while they speak, and draws in while it thinks. Each specialist that it
   really asks stands beside it as a smaller one, and whoever speaks is joined to it by a thread. It moves with its own words, and bows at a yes. It is
   worked out anew for every picture, so it never repeats like a film. There is one, and each canvas is only a place where it can be seen. */
const still = matchMedia('(prefers-reduced-motion: reduce)'), TURN = Math.PI * 2, TONES = [1, 1.2, 1.5, 2, 2.74];
// How wide it is, how far its lines open, how fast they turn, how bright its light is, how much it stirs, and how far it leans towards you.
const MOODS = { rest: { wide: 1, gap: 0, turn: .06, core: .5, stir: .8, lean: 0 }, listen: { wide: 1.16, gap: 0, turn: .03, core: .85, stir: .4, lean: .10 }, think: { wide: .84, gap: 1, turn: 1.1, core: 1, stir: 1, lean: 0 }, work: { wide: .9, gap: .7, turn: .8, core: .9, stir: 1, lean: 0 }, speak: { wide: 1.05, gap: 0, turn: .1, core: 1, stir: .8, lean: .05 }, wait: { wide: 1.08, gap: 0, turn: .02, core: .9, stir: .45, lean: .14 } };
const SEATS = [[1, .22], [-1, .22], [.84, -.78], [-.84, -.78]];  // To its right and left, and the next two a little higher.
const sight = { mood: 'rest', since: 0, until: 0, word: 0, loud: 0, dip: 0, running: false, sound: new Uint8Array(256), places: new Set(), now: { ...MOODS.rest, wide: .55 }, here: 0, heard: 0, apart: 0, spin: 0, gaze: [0, 0], to: [0, 0], away: 0, rim: [0, 0, 0, 0, 0], tone: null, steps: 0, aside: 0 };

// Who of those it asked speaks right now, from 0 to 1. They take turns.
const turnOf = (s, i, t) => s.heard < 2 ? .55 + .45 * Math.sin(t * 1.7) : Math.max(0, Math.cos(t * 1.5 - i * TURN / s.heard)) ** 2;
const seat = (i, r, x) => [SEATS[i][0] * Math.min(r * 2.15, (x - r * .42) / Math.abs(SEATS[i][0])), SEATS[i][1] * r];
// One small step in time.
function step(s, dt, loud = 0) {
  const goal = MOODS[s.mood] || MOODS.rest, ease = k => 1 - Math.exp(-dt * k); for (const k in s.now) s.now[k] += (goal[k] - s.now[k]) * ease(5);
  s.loud += (loud - s.loud) * ease(18); s.word *= Math.exp(-dt * 7); s.dip = Math.max(0, s.dip - dt * 1.25); s.spin += dt * s.now.turn; s.here += (1 - s.here) * ease(2.2); s.aside += (s.steps - s.aside) * ease(6);
  const asks = s.heard ? goal.gap : 0; s.apart += (asks - s.apart) * ease(asks > s.apart ? 2.4 : 5);
  const gain = s.mood === 'speak' ? .17 : s.mood === 'listen' ? .11 : 0; s.rim = s.rim.map((e, k) => { const to = s.loud * gain * (1 - k * .13); return to > e ? e + (to - e) * ease(30) : e * Math.exp(-dt * (1.1 + k * .45)); });
  s.gaze = s.gaze.map((g, i) => g + (s.to[i] - g) * ease(4.5));
}
// Where it stands: always in the middle above the words, and higher in a narrow place. For the tiles it steps up and back, to make room.
function stands(face, wide, high) {
  if (face.classList.contains('small')) return { x: wide / 2, y: high / 2, r: Math.min(wide, high) * .33 };
  const up = sight.aside, near = wide < 820 && face.dataset.middle === undefined; return near ? { x: wide / 2, y: high * (.22 - .08 * up), r: Math.min(wide * .22, high * .115) * (1 - .35 * up) } : { x: wide / 2, y: high * (.34 - .17 * up), r: Math.min(wide * .16, high * .205) * (1 - .45 * up) };
}
const INKS = [[255, 244, 217], [255, 196, 92], [206, 142, 62], [104, 146, 220]];  // Cream, gold, brass and dusk: nothing else in here is gold but what one can press next.
const BRIGHT = [[240, 178, 62], [216, 150, 38], [190, 130, 36], [158, 112, 44]];  // On a bright screen light can't shine, so it is drawn darker.
const ink = (u, a, inks = INKS) => { const x = u * 3, i = Math.min(2, x | 0), f = x - i; return `rgba(${inks[i].map((v, k) => Math.round(v + (inks[i + 1][k] - v) * f)).join()},${a})`; };
const drift = (a, t, u) => .055 * Math.sin(2 * a + t * .42 - u * 3.4) + .045 * Math.sin(3 * a - t * .6 + u * 5) + .03 * Math.sin(5 * a + t * .8 - u * 7) + .05 * Math.sin(t * 1.15 - u * 4.2);
const bend = (s, a, t) => s.rim.reduce((sum, e, k) => sum + e * Math.cos((k + 2) * a + k * 1.7 + t * .3) * Math.cos(6.2 * TONES[k] * t), 0);
function glowing(pen, x, y, r, day, strong = 1) {
  const glow = pen.createRadialGradient(x, y, 0, x, y, r), at = (stop, c, a) => glow.addColorStop(stop, `rgba(${c},${a * strong})`);
  if (day) { at(0, '255,252,242', 1); at(.3, '255,214,122', 1); at(.62, '255,196,92', .55); } else { at(0, '255,246,224', 1); at(.32, '255,226,160', .85); } at(1, '244,185,90', 0); pen.fillStyle = glow; pen.beginPath(); pen.arc(x, y, r, 0, TURN); pen.fill();
}

function light(pen, s, { x, y, r }, t, day, small) {
  const inks = day ? BRIGHT : INKS, bow = Math.sin(Math.PI * s.dip), nowr = s.now, home = y; pen.save(); pen.globalCompositeOperation = day ? 'source-over' : 'lighter'; pen.lineWidth = Math.max(1, r / 95); pen.globalAlpha = s.here; y += r * (.17 * bow + nowr.lean);
  // Those it asked come out of it, and go back into it when it knows.
  if (!small && s.apart > .01) for (let i = 0; i < Math.min(4, s.heard); i++) {
    const a = Math.min(1, Math.max(0, s.apart * 1.3 - i * .08)), out = a * a * (3 - 2 * a), says = turnOf(s, i, t) * out, [dx, dy] = seat(i, r, x), px = x + dx * out, py = home + dy * out, size = r * .30 * out;
    pen.strokeStyle = ink(.45, .10 + .65 * says, inks); pen.beginPath(); for (let k = 0; k <= 40; k++) { const v = k / 40, hum = Math.sin(v * Math.PI) * says * r * .07 * Math.sin(v * 15 + t * 7); pen.lineTo(px + (x - px) * v, py + (y - py) * v + Math.sin(v * Math.PI) * r * .12 + hum); } pen.stroke();
    for (let j = 0; j < 10; j++) { const u = j / 9; pen.beginPath(); for (let k = 0; k <= 48; k++) { const b = TURN * k / 48, far = size * (.24 + .76 * u) * (1 + drift(b + i * 2, t * 1.2 + i * 9, u) * (.6 + u) + says * .05 * Math.sin(4 * b + t * 9)); pen.lineTo(px + Math.cos(b) * far, py + Math.sin(b) * far); } pen.strokeStyle = ink(u, (.26 + .5 * says) * out, inks); pen.stroke(); }
    glowing(pen, px, py, size * (.42 + .22 * says), day, (.45 + .55 * says) * out);
  }
  const lx = s.gaze[0], ly = s.gaze[1] + .55 * bow;
  for (let j = 0; j < 30; j++) {
    const u = j / 29, from = s.spin * (j % 2 ? -1 : 1) * (1 + j * .03) + j * .4, part = TURN * (1 - nowr.gap * (.42 + .28 * Math.sin(j * 1.7))); pen.beginPath();
    for (let i = 0; i <= 90; i++) { const a = from + part * i / 90, far = r * nowr.wide * (.2 + .8 * u) * (1 + drift(a, t, u) * (.5 + u) * nowr.stir * 1.2) + bend(s, a, t) * r * (.15 + u * u), low = Math.max(0, -Math.sin(a)) * bow * u * .16; pen.lineTo(x + lx * (1 - u) * r * .42 + Math.cos(a) * far, y + ly * (1 - u) * r * .36 + Math.sin(a) * far * (1 - low)); }
    pen.strokeStyle = ink(u, .34 + .3 * Math.sin(t * 1.15 - u * 4.2) ** 2 + s.loud * .2, inks); pen.stroke();
  }
  glowing(pen, x + lx * r * .42, y + ly * r * .36, r * (.13 + .05 * nowr.core + s.loud * .1 + .010 * Math.sin(t * 1.15)) * 2.4, day); pen.restore();
}
// Where it looks: at you, nearly always. While it thinks it looks at whoever speaks, or down.
function looks(s, t, dt) {
  if ((s.away -= dt) > 0) return; const asks = s.mood === 'think' || s.mood === 'work';
  if (asks && s.heard) { let who = 0; for (let i = 1; i < s.heard; i++) if (turnOf(s, i, t) > turnOf(s, who, t)) who = i; s.to = [SEATS[who][0] * .9, SEATS[who][1] * .7]; s.away = .12; return; }
  s.to = asks ? [Math.random() * .6 - .3, .55] : [Math.random() * .24 - .12, Math.random() * .2 - .1]; s.away = 2.4 + Math.random() * 3;
}
function draw(now) {
  // While it rests, half the pictures are enough.
  if (/rest|wait/.test(sight.mood) && now - sight.last < 28) return requestAnimationFrame(draw);
  const dt = Math.min(.05, (now - (sight.last || now)) / 1000), t = still.matches ? 2 : now / 1000; for (const c of sight.places) if (!c.isConnected && c.was) sight.places.delete(c); const seen = [...sight.places].filter(c => c.isConnected && c.clientWidth); sight.last = now;
  const scope = sight.scope?.(); let loud = 0; if (scope) { scope.getByteFrequencyData(sight.sound); for (let i = 2; i < 60; i++) loud += sight.sound[i] / 58 / 255; }
  if (sight.mood === 'speak') loud = sight.word * .8;
  looks(sight, t, dt); if (sight.mood === 'wait' && !sight.until && now - sight.since > 90000) mood('rest');  // It doesn't press anybody.
  if (still.matches) Object.assign(sight, { now: { ...MOODS[sight.mood] || MOODS.rest }, gaze: [0, 0], dip: 0, here: 1, aside: sight.steps, apart: sight.heard ? (MOODS[sight.mood] || MOODS.rest).gap : 0 }); else step(sight, dt, Math.min(1, loud));
  for (const face of seen) {
    const wide = face.clientWidth, high = face.clientHeight, sharp = Math.min(2, devicePixelRatio || 1), pen = face.getContext('2d'); face.was = true;
    if (face.width !== Math.round(wide * sharp) || face.height !== Math.round(high * sharp)) { face.width = Math.round(wide * sharp); face.height = Math.round(high * sharp); }
    pen.setTransform(sharp, 0, 0, sharp, 0, 0); pen.clearRect(0, 0, wide, high); light(pen, sight, stands(face, wide, high), t, face.closest('[data-theme]')?.dataset.theme === 'light', face.classList.contains('small'));
  }
  // It lives as long as somebody can see it. Whoever asked their computer for less motion gets a still one.
  if (seen.length && !(still.matches && sight.mood !== 'wait')) requestAnimationFrame(draw); else sight.running = false;
}
const move = () => { if (!sight.running) { sight.running = true; sight.last = 0; requestAnimationFrame(draw); } };
function mood(name, until = 0) { Object.assign(sight, { mood: name, until, since: performance.now(), away: 0 }); move(); }
function nod() { sight.dip = 1; move(); }
function done() { ring(.6); }
// It looks at what somebody writes, and up again when they stop.
let hush = 0, chatter = 0;
addEventListener('input', e => { if (e.target.closest?.('textarea,input:not([type=checkbox]):not([type=radio])')) { if (/rest|wait/.test(sight.mood)) mood('listen'); sight.to = [0, .95]; sight.away = 1.1; clearTimeout(hush); hush = setTimeout(() => { if (sight.mood === 'listen') mood('rest'); }, 1400); } });
// It says a reply without a sound: it moves word by word for about as long as the words take to read.
function speaks(words) { clearTimeout(hush); clearInterval(chatter); let n = Math.min(words, 60) / 3 + 5; mood('speak'); chatter = setInterval(() => { sight.word = 1; if (--n > 0) return; clearInterval(chatter); if (sight.mood === 'speak') mood('rest'); }, 190); }

// Two soft, clear tones, a fifth apart, the second a moment later. Whoever turned spoken answers off hears nothing.
function ring(hard) {
  sight.rim = sight.rim.map((e, k) => Math.max(e, hard * (.16 - k * .022))); move(); if (localStorage.getItem('speak') === 'off' || !navigator.userActivation?.hasBeenActive) return;
  const air = sight.tone ||= new AudioContext(), out = new GainNode(air, { gain: .07 * hard }), at = air.currentTime; air.resume?.(); out.connect(air.destination);
  for (const [pitch, after] of [[440, 0], [660, .09]]) { const tone = new OscillatorNode(air, { frequency: pitch }), g = new GainNode(air, { gain: 0 }), on = at + after; g.gain.setValueAtTime(0, on); g.gain.linearRampToValueAtTime(1, on + .02); g.gain.exponentialRampToValueAtTime(.001, on + .7); tone.connect(g).connect(out); tone.start(on); tone.stop(on + .7); }
}

// What floats around it lies nearer or farther: when the pointer moves, the near things move more.
function deep(root) { root.addEventListener('pointermove', e => { if (still.matches || e.pointerType === 'touch') return; const b = root.getBoundingClientRect(); root.style.setProperty('--px', ((e.clientX - b.left) / b.width - .5).toFixed(3)); root.style.setProperty('--py', ((e.clientY - b.top) / b.height - .5).toFixed(3)); }); return root; }

// A place to see it. It notices a hand that comes near, and answers with a tone when it is tapped.
function lit(face = document.createElement('canvas')) {
  face.classList.add('light'); face.setAttribute('aria-hidden', 'true');
  const at = e => { const b = face.getBoundingClientRect(), p = stands(face, b.width, b.height), x = e.clientX - b.left - p.x, y = e.clientY - b.top - p.y; return { x, y, r: p.r, far: Math.hypot(x, y) }; };
  face.addEventListener('pointermove', e => { const p = at(e), near = p.far < p.r * 2.4; if (near) { sight.to = [p.x / p.r / 3, p.y / p.r / 3]; sight.away = 1; } face.style.cursor = p.far < p.r ? 'pointer' : ''; });
  face.addEventListener('pointerdown', e => { if (at(e).far < at(e).r) ring(1); });
  sight.places.add(face); new ResizeObserver(move).observe(face); move(); return face;
}
