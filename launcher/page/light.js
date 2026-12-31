'use strict';
/* Mellobell's living light: thirty rings that breathe and look around. It widens while somebody talks, its rim opens and turns while it works, and it
   swings with its own voice as the rim of a bell does, in five patterns at once, each with its own tone. It is worked out anew for every picture, so
   it never repeats like a film. There is one, and each canvas is only a place where it can be seen. */
const still = matchMedia('(prefers-reduced-motion: reduce)'), TURN = Math.PI * 2, TONES = [1, 1.2, 1.5, 2, 2.74];
const MOODS = { rest: { wide: 1, gap: 0, turn: .12, core: .5 }, listen: { wide: 1.2, gap: 0, turn: .05, core: .8 }, think: { wide: .84, gap: 1, turn: 2.1, core: 1 }, speak: { wide: 1.05, gap: 0, turn: .2, core: 1 }, wait: { wide: 1.08, gap: 0, turn: .03, core: .9 } };
const sight = { mood: 'rest', since: 0, until: 0, word: 0, loud: 0, dip: 0, running: false, sound: new Uint8Array(256), places: new Set(), now: { ...MOODS.rest }, spin: 0, gaze: [0, 0], to: [0, 0], away: 0, rim: [0, 0, 0, 0, 0], rings: [], tone: null };

// One small step in time.
function step(s, dt, loud = 0) {
  const goal = MOODS[s.mood] || MOODS.rest, pull = Math.min(1, dt * 7); for (const k in s.now) s.now[k] += (goal[k] - s.now[k]) * pull;
  s.loud += (loud - s.loud) * Math.min(1, dt * 18); s.word *= Math.exp(-dt * 7); s.dip *= Math.exp(-dt * 6); s.spin += dt * s.now.turn;
  const gain = s.mood === 'speak' ? .17 : s.mood === 'listen' ? .11 : 0; s.rim = s.rim.map((e, k) => { const to = s.loud * gain * (1 - k * .13); return to > e ? e + (to - e) * Math.min(1, dt * 30) : e * Math.exp(-dt * (1.1 + k * .45)); });
  s.gaze = s.gaze.map((g, i) => g + (s.to[i] - g) * Math.min(1, dt * 4.5));
}
// Where it stands: always in the middle above the words, and higher in a narrow place. So it doesn't move when another screen opens.
function stands(face, wide, high) {
  if (face.classList.contains('small')) return { x: wide / 2, y: high / 2, r: Math.min(wide, high) * .33 };
  return wide < 820 && face.dataset.middle === undefined ? { x: wide / 2, y: high * .22, r: Math.min(wide * .22, high * .115), far: true } : { x: wide / 2, y: high * .34, r: Math.min(wide * .16, high * .205), far: true };
}
const INKS = [[255, 244, 217], [255, 196, 92], [206, 142, 62], [104, 146, 220]];  // Cream, bell gold, brass and dusk: nothing else in here is gold but what one can press next.
const BRIGHT = [[240, 178, 62], [216, 150, 38], [190, 130, 36], [158, 112, 44]];  // On a bright screen light can't shine, so it is drawn darker.
const ink = (u, a, inks = INKS) => { const x = u * 3, i = Math.min(2, x | 0), f = x - i; return `rgba(${inks[i].map((v, k) => Math.round(v + (inks[i + 1][k] - v) * f)).join()},${a})`; };
const drift = (a, t, u) => .055 * Math.sin(2 * a + t * .55 - u * 3.4) + .045 * Math.sin(3 * a - t * .8 + u * 5) + .03 * Math.sin(5 * a + t * 1.1 - u * 7) + .05 * Math.sin(t * 1.35 - u * 4.2);
const bend = (s, a, t) => s.rim.reduce((sum, e, k) => sum + e * Math.cos((k + 2) * a + k * 1.7 + t * .3) * Math.cos(6.2 * TONES[k] * t), 0);

function light(pen, s, { x, y, r, far }, t, day) {
  const inks = day ? BRIGHT : INKS; pen.save(); pen.globalCompositeOperation = day ? 'source-over' : 'lighter'; pen.lineWidth = Math.max(1, r / 95); y += s.dip * r * .16;
  s.rings.forEach(w => { const p = (performance.now() - w.at) / 1500; if (p < 1) { pen.strokeStyle = ink(.3, (1 - p) ** 2 * .6 * w.hard, inks); pen.beginPath(); pen.arc(x, y, r * (.9 + p * 2.4), 0, TURN); pen.stroke(); } });
  // What a bell sends out, far into the screen and very quiet.
  if (far) for (let k = 0; k < 6; k++) { const out = (k + t * .07) % 6; pen.strokeStyle = ink(.62 + out * .06, Math.sin(Math.PI * out / 6) * (day ? .3 : .22), inks); pen.beginPath(); pen.arc(x, y, r * (1.3 + out * .7), 0, TURN); pen.stroke(); }
  for (let j = 0; j < 30; j++) {
    const u = j / 29, from = s.spin * (j % 2 ? -1 : 1) * (1 + j * .03) + j * .4, part = TURN * (1 - s.now.gap * (.42 + .28 * Math.sin(j * 1.7))); pen.beginPath();
    for (let i = 0; i <= 90; i++) { const a = from + part * i / 90, far = r * s.now.wide * (.2 + .8 * u) * (1 + drift(a, t, u) * (.5 + u)) + bend(s, a, t) * r * (.15 + u * u); pen.lineTo(x + s.gaze[0] * (1 - u) * r * .42 + Math.cos(a) * far, y + s.gaze[1] * (1 - u) * r * .36 + Math.sin(a) * far); }
    pen.strokeStyle = ink(u, .34 + .3 * Math.sin(t * 1.35 - u * 4.2) ** 2 + s.loud * .2, inks); pen.stroke();
  }
  const core = r * (.13 + .05 * s.now.core + s.loud * .1 + .012 * Math.sin(t * 1.6)) * 2.4, cx = x + s.gaze[0] * r * .42, cy = y + s.gaze[1] * r * .36, glow = pen.createRadialGradient(cx, cy, 0, cx, cy, core);
  if (day) { glow.addColorStop(0, 'rgba(255,252,242,1)'); glow.addColorStop(.3, 'rgba(255,214,122,1)'); glow.addColorStop(.62, 'rgba(255,196,92,.55)'); } else { glow.addColorStop(0, 'rgba(255,246,224,1)'); glow.addColorStop(.32, 'rgba(255,226,160,.85)'); }
  glow.addColorStop(1, 'rgba(244,185,90,0)'); pen.fillStyle = glow; pen.beginPath(); pen.arc(cx, cy, core, 0, TURN); pen.fill(); pen.restore();
  if (s.mood === 'wait') { const left = Math.max(0, (s.until - performance.now()) / 120000); pen.strokeStyle = '#ffc45c'; pen.lineWidth = Math.max(2, r / 48); pen.beginPath(); pen.arc(x, y, r * 1.36, -Math.PI / 2, -Math.PI / 2 + TURN * left); pen.stroke(); }
}
function draw(now) {
  const dt = Math.min(.05, (now - (sight.last || now)) / 1000); for (const c of sight.places) if (!c.isConnected && c.was) sight.places.delete(c); const seen = [...sight.places].filter(c => c.isConnected && c.clientWidth); sight.last = now;
  const scope = sight.scope?.(); let loud = 0; if (scope) { scope.getByteFrequencyData(sight.sound); for (let i = 2; i < 60; i++) loud += sight.sound[i] / 58 / 255; }
  if (sight.mood === 'speak') loud = sight.word * .8;
  if ((sight.away -= dt) < 0) { const a = Math.random() * TURN, far = Math.random() < .5 ? .8 : .2; sight.to = [Math.cos(a) * far, Math.sin(a) * far]; sight.away = 1.4 + Math.random() * 2.2; }
  if (still.matches) Object.assign(sight, { now: { ...MOODS[sight.mood] || MOODS.rest }, gaze: [0, 0], dip: 0 }); else step(sight, dt, Math.min(1, loud));
  for (const face of seen) {
    const wide = face.clientWidth, high = face.clientHeight, sharp = Math.min(2, devicePixelRatio || 1), pen = face.getContext('2d'); face.was = true;
    if (face.width !== Math.round(wide * sharp) || face.height !== Math.round(high * sharp)) { face.width = Math.round(wide * sharp); face.height = Math.round(high * sharp); }
    pen.setTransform(sharp, 0, 0, sharp, 0, 0); pen.clearRect(0, 0, wide, high); light(pen, sight, stands(face, wide, high), still.matches ? 2 : now / 1000, face.closest('[data-theme]')?.dataset.theme === 'light');
  }
  sight.rings = sight.rings.filter(w => performance.now() - w.at < 1500);
  // It lives as long as somebody can see it. Whoever asked their computer for less motion gets a still one.
  if (seen.length && !(still.matches && sight.mood !== 'wait')) requestAnimationFrame(draw); else sight.running = false;
}
const move = () => { if (!sight.running) { sight.running = true; sight.last = 0; requestAnimationFrame(draw); } };
function mood(name, until = 0) { Object.assign(sight, { mood: name, until, since: performance.now() }); move(); }
function nod() { sight.dip = 1; move(); }
function done() { ring(.6); }

// The sound of a small bell: tones that aren't whole multiples of each other, and die away at their own pace. Whoever turned spoken answers off hears nothing.
function ring(hard) {
  sight.rings.push({ at: performance.now(), hard: .4 + hard * .6 }); sight.rim = sight.rim.map((e, k) => Math.max(e, hard * (.34 - k * .045))); move(); if (localStorage.getItem('speak') === 'off' || !navigator.userActivation?.hasBeenActive) return;
  const air = sight.tone ||= new AudioContext(), out = new GainNode(air, { gain: .07 * hard }), at = air.currentTime; air.resume?.(); out.connect(air.destination);
  for (const [times, part, long] of [[.5, .5, 1.9], [1, 1, 1.5], [1.2, .45, 1.1], [1.5, .3, .8], [2, .6, .6], [2.74, .22, .35]]) { const tone = new OscillatorNode(air, { frequency: 587 * times }), g = new GainNode(air, { gain: part }); g.gain.setValueAtTime(part, at); g.gain.exponentialRampToValueAtTime(.001, at + long); tone.connect(g).connect(out); tone.start(at); tone.stop(at + long); }
}

// What floats around it lies nearer or farther: when the pointer moves, the near things move more.
function deep(root) { root.addEventListener('pointermove', e => { if (still.matches || e.pointerType === 'touch') return; const b = root.getBoundingClientRect(); root.style.setProperty('--px', ((e.clientX - b.left) / b.width - .5).toFixed(3)); root.style.setProperty('--py', ((e.clientY - b.top) / b.height - .5).toFixed(3)); }); return root; }

// A place to see it. It looks at the pointer, and rings when it is tapped.
function lit(face = document.createElement('canvas')) {
  face.classList.add('light'); face.setAttribute('aria-hidden', 'true');
  const at = e => { const b = face.getBoundingClientRect(), p = stands(face, b.width, b.height), x = e.clientX - b.left - p.x, y = e.clientY - b.top - p.y; return { x, y, r: p.r, far: Math.hypot(x, y) }; };
  face.addEventListener('pointermove', e => { const p = at(e), n = Math.max(p.r * 1.6, p.far); sight.to = [p.x / n, p.y / n]; sight.away = 2; face.style.cursor = p.far < p.r ? 'pointer' : ''; });
  face.addEventListener('pointerdown', e => { if (at(e).far < at(e).r) ring(1); });
  sight.places.add(face); new ResizeObserver(move).observe(face); move(); return face;
}
