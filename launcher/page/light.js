'use strict';
/* Mello is a light with a seat at the table. The room is a bright, modern meeting room, out of focus, and the light hovers over the table, which
   mirrors it. It looks around while nothing happens, comes closer to whoever speaks, and its surface moves with its words. When it thinks, the room
   goes dim. For each specialist that it really asks, a smaller light takes a seat, and they speak in turn. When it knows, they are one again and the room
   is bright. Nothing is a film or a picture. Each frame is worked out here, there is one Mello, and each canvas is only a place where it can be seen. */
const still = matchMedia('(prefers-reduced-motion: reduce)'), TURN = Math.PI * 2;
// How high it hovers, how near it comes, how far it parts, how bright it is, and how dim the room gets.
const MOODS = { rest: { high: 0, near: 0, apart: 0, glow: .85, dusk: 0 }, listen: { high: .02, near: .75, apart: 0, glow: 1.1, dusk: 0 }, think: { high: .1, near: -.7, apart: 1, glow: .7, dusk: 1 }, work: { high: .06, near: -.4, apart: 1, glow: .75, dusk: .6 }, speak: { high: .03, near: .4, apart: 0, glow: 1.05, dusk: 0 }, wait: { high: 0, near: .35, apart: 0, glow: 1, dusk: 0 } };
const SEATS = [[-2.2, -1.4], [2.2, -1.4], [-2.2, -3.5], [2.2, -3.5]];
const sight = { mood: 'rest', since: 0, until: 0, word: 0, loud: 0, dip: 0, running: false, sound: new Uint8Array(256), places: new Set(), at: [0, 0, 0], glow: .85, apart: 0, heard: 0, dusk: 1, wave: 0, gaze: [0, 0], to: [0, 0], away: 0, tone: null, fine: 1, slow: 0 };

// One small step in time.
function step(s, dt, loud = 0) {
  const m = MOODS[s.mood] || MOODS.rest, left = s.mood === 'wait' ? Math.min(1, Math.max(0, (s.until - performance.now()) / 120000)) : 1, ease = k => 1 - Math.exp(-dt * k), t = s.age = (s.age || 0) + dt;
  s.loud += (loud - s.loud) * ease(16); s.word *= Math.exp(-dt * 7); s.dip *= Math.exp(-dt * 6); s.wave += dt * (.25 + s.loud * 2.2 + s.apart * .5); s.glow += (m.glow * (.5 + .5 * left) - s.glow) * ease(4);
  const parts = s.heard ? m.apart : 0; s.apart += (parts - s.apart) * ease(parts > s.apart ? 2.4 : 4.2); s.dusk += (m.dusk - s.dusk) * ease(m.dusk > s.dusk ? 1.8 : 3); s.gaze = s.gaze.map((g, i) => g + (s.to[i] - g) * ease(4));
  // While it waits for a yes it sinks towards the table little by little.
  [s.gaze[0] * .16 * (1 - s.apart) + .02 * Math.sin(t * .5), m.high - (1 - left) * .1 - s.dip * .08 + .022 * Math.sin(t * .85) + s.loud * .03, m.near].forEach((to, i) => { s.at[i] += (to - s.at[i]) * ease(3.6); });
}
// Where each of the smaller lights is, and how bright: one for each specialist that was asked, and they speak in turn.
const around = s => SEATS.flatMap(([x, z], i) => {
  const a = i < s.heard ? Math.min(1, Math.max(0, s.apart * 1.35 - i * .07)) : 0, b = a * a * (3 - 2 * a), turn = Math.max(0, Math.cos((s.age || 0) * 1.7 - i * TURN / (s.heard || 1))) ** 3, to = [x, .02, z];
  return [...to.map((v, n) => s.at[n] + (v - s.at[n]) * b + (n === 1 ? Math.sin(b * Math.PI) * .22 + .03 * turn : 0)), a * (.34 + .8 * turn)];
});
// Where the light hovers: always above the words.
function stands(face, wide, high) {
  if (face.classList.contains('small') || high < 260) return { x: wide / 2, y: high / 2, r: Math.min(wide, high) * .92 };
  return wide < 820 && face.dataset.middle === undefined ? { x: wide / 2, y: high * .2, r: Math.min(wide * .42, high * .19) } : { x: wide / 2, y: high * .33, r: Math.min(wide * .22, high * .27) };
}
const LENS = `#version 300 es
precision highp float; uniform vec2 size, mid; uniform float r, t, glow, day, dusk, scene, loud, wave, apart; uniform vec3 at; uniform vec2 gaze; uniform vec4 others[4]; out vec4 seen;
const float TABLE = -.50, FAR = 4.4; const vec3 WARM = vec3(1., .70, .30); float hour;  // How much day there is in the room now. The table under the words stays bright.
float hash(vec2 p) { return fract(sin(dot(p, vec2(41.3, 289.1))) * 43758.5453); }
float box(vec2 p, vec2 half_, float round_) { vec2 e = abs(p) - half_ + round_; return length(max(e, 0.)) + min(max(e.x, e.y), 0.) - round_; }
// The room, by direction, far out of focus: a glass front with slim posts, and at night the lights of the town.
vec3 room(vec3 d, float soft) {
  float x = d.x / max(-d.z, .3) * FAR, y = d.y / max(-d.z, .3) * FAR, u = abs(fract(x / 1.5) - .5) * 1.5; vec3 wall = mix(vec3(.018, .023, .038), vec3(.60, .63, .665), hour);
  vec3 c = mix(mix(vec3(.050, .068, .112), vec3(.022, .030, .054), smoothstep(-.1, 1.7, y)), mix(vec3(.955, .962, .965), vec3(.800, .832, .868), smoothstep(-.1, 1.9, y)), hour); c = mix(c, wall, .30 * smoothstep(.6, 4., abs(x + .9)));
  if (day < .5) for (float k = 0.; k < 2.; k++) { vec2 g = vec2(x, y) * (2.3 + k * 1.9) + k * 5., id = floor(g), o = (vec2(hash(id), hash(id + 3.)) - .5) * .5; float h = hash(id + 7.); c += mix(vec3(.45, .65, 1.), vec3(1., .74, .45), step(.4, hash(id + 11.))) * smoothstep(.20, .11, length(fract(g) - .5 - o)) * step(.60, h) * (.05 + .13 * h * h) * smoothstep(1.3, .1, y) * smoothstep(-.25, .1, y); }
  c = mix(c, wall, .72 * smoothstep(.05 + soft, .05 - soft * .8, u)); return mix(c, wall, .75 * smoothstep(.04 + soft, .04 - soft * .7, abs(y - 1.18)));
}
// The light itself: smooth, white where it looks, amber at its edge. Its surface moves with its words.
vec4 orb(vec3 o, vec3 d, vec3 l, float size_, float strength) {
  vec3 to = l - o, side = to - d * dot(to, d); float miss = length(side), a = atan(side.y, side.x), R = size_ * (1. + loud * .012 * (sin(a * 3. + wave * 5.) + .7 * sin(a * 5. - wave * 7.))); if (miss >= R) return vec4(0.);
  float z = sqrt(R * R - miss * miss), k = z / R; vec3 n = normalize(o + d * (dot(to, d) - z) - l), look = normalize(vec3(gaze.x * .62, -gaze.y * .45 + .06, 1.)); float eye = pow(clamp(dot(n, look), 0., 1.), 6.), tide = .06 * sin(n.x * 3. + n.y * 4. + wave * 2.);
  vec3 c = mix(vec3(.93, .50, .13), vec3(1., .775, .36), smoothstep(.0, .7, k + tide)); c = mix(c, vec3(1., .90, .64), smoothstep(.55, 1., k + tide) * .7); c = mix(c, vec3(1., .992, .955), clamp(eye * 1.1, 0., 1.)); return vec4(c * min(1.05, .84 + .2 * strength), smoothstep(0., .30 + 1.2 / (r * size_), k));
}
// What shines in the air around a light.
float halo(vec3 o, vec3 d, vec3 l, float size_) { vec3 to = l - o; float miss = max(length(to - d * max(dot(to, d), 0.)) - size_ * .8, 0.); return .60 * exp(-miss * 7.) + .13 * exp(-miss * 1.9); }
void main() {
  hour = day * (1. - dusk * .84); float night = 1. - hour; vec2 p = (vec2(gl_FragCoord.x, size.y - gl_FragCoord.y) - mid) / r * vec2(1., -1.); vec3 ro = vec3(0., .20, FAR), rd = normalize(vec3(p, 0.) - ro), c = vec3(1., .74, .36), l = at; float R = .30 * (1. - .20 * apart), solid = 0., shine = 0.;
  if (scene > .5) {
    c = room(rd, .13); vec3 deep = mix(vec3(.010, .013, .022), vec3(.49, .515, .55), hour); if (rd.y < 0.) c = mix(c, deep, smoothstep(0., -.10, rd.y));
    // Chairs, from the far end to the near one, a little out of focus.
    if (abs(rd.y + .02) < .16) for (int i = 4; i >= 0; i--) { vec3 s = i == 4 ? vec3(0., 0., -6.1) : vec3(i % 2 == 0 ? -2.62 : 2.62, 0., i < 2 ? -1.6 : -3.7); float way = (s.z - ro.z) / rd.z; vec2 q = (ro + rd * way).xy - s.xy; float blur = .060 + .016 * abs(s.z), turn = i == 4 ? .50 : .27, back = box(q - vec2(0., -.46), vec2(turn - .05 * q.y, .62), .20); vec3 cloth = mix(vec3(.024, .030, .046), vec3(.560, .588, .622), hour) * (.9 + .5 * smoothstep(-.5, .3, q.y));
      vec3 lit = vec3(0.); if (apart > .01) for (int n = 0; n < 4; n++) { vec3 b = others[n].xyz - vec3(q + s.xy, s.z); lit += WARM * others[n].w * .10 / (.25 + dot(b, b)); } c = mix(c, cloth + lit * (.25 + .5 * night), smoothstep(blur, -blur, back)); }
    float reach = (TABLE - ro.y) / rd.y; vec3 q = ro + rd * reach;
    if (rd.y < 0.) {
      // The table: a long white top with round ends that mirrors what is over it.
      float edge = box(q.xz + vec2(0., .9), vec2(2.25, 4.7), 1.5), blur = .006 + min(fwidth(edge), .5); vec3 m = reflect(rd, vec3(0., 1., 0.)); float fres = .06 + .62 * pow(1. - abs(rd.y), 6.);
      vec3 top = mix(mix(vec3(.034, .041, .062), vec3(.870, .884, .900), hour), mix(vec3(.018, .023, .038), vec3(.988, .986, .980), day), smoothstep(-2.4, 1.1, q.z)); top = mix(top, room(m, .34), fres);
      float lit = 0., mirror = 0.; for (int i = apart > .01 ? 0 : 4; i < 5; i++) { vec4 s = i < 4 ? others[i] : vec4(l, glow * 2.2); vec3 b = s.xyz - q, to = s.xyz - q; lit += s.w * .075 / (.12 + dot(b, b)); float miss = length(to - m * max(dot(to, m), 0.)); mirror += s.w * (i < 4 ? .30 * exp(-miss * miss * 26.) : .24 * exp(-miss * miss * 8.)); }
      vec3 dark = 1. - (1. - top) * exp(-WARM * (lit * 1.25 + mirror * 1.3)), bright = top * mix(vec3(1.), vec3(1.01, .93, .74), clamp(lit * .55 + mirror * 1.1, 0., 1.)); top = mix(dark, bright, hour);
      vec3 rim = mix(vec3(.12, .15, .21), vec3(1.), hour) + WARM * lit * night; c = mix(c, deep * .82, smoothstep(blur + .09, -blur + .05, edge)); c = mix(c, top, smoothstep(blur, -blur, edge)); c = mix(c, rim, .45 * smoothstep(blur * 1.5 + .010, 0., abs(edge + .012)));
    }
  }
  // Light can only tint a bright room. In a dim one it adds.
  shine = halo(ro, rd, l, R) * glow; if (apart > .01) for (int i = 0; i < 4; i++) shine += halo(ro, rd, others[i].xyz, .085) * others[i].w * .7; vec2 off = p - l.xy * FAR / (FAR - l.z); shine += .22 * glow * exp(-abs(off.y) * 42.) * exp(-abs(off.x) * 1.5) * (.35 + .65 * night);
  vec3 add = 1. - (1. - c) * (1. - clamp(vec3(1., .72, .36) * shine, 0., 1.)); c = mix(add, mix(c, vec3(1., .925, .775), clamp(shine * .95, 0., .92)), hour);
  for (int pass = 0; pass < 3; pass++) if (pass == 1) { vec4 one = orb(ro, rd, l, R, glow); c = mix(c, one.rgb, one.a); solid = max(solid, one.a); } else if (apart > .01) for (int i = 3; i >= 0; i--) if (others[i].w > .01 && (others[i].z > l.z) == (pass == 2)) { vec4 s = orb(ro, rd, others[i].xyz, .10 * smoothstep(0., .3, others[i].w) + .01, .55 + others[i].w); c = mix(c, s.rgb, s.a); solid = max(solid, s.a); }
  if (scene > .5) { vec2 u = gl_FragCoord.xy / size - .5; c *= 1. - dot(u, u) * mix(.40, .06, day); c += (hash(gl_FragCoord.xy + fract(t) * 61.) - .5) * .010; seen = vec4(c, 1.); }
  else { float a = max(solid, clamp(shine * smoothstep(.55, .34, length(p)), 0., 1.) * mix(.8, .4, day)); seen = vec4(clamp(c, 0., 1.) * a, a); }
}`;
// One lens for all places. Where a browser has none, a plain round light takes its place.
const film = { ready: false };
function lens() {
  if (film.ready) return film.gl; film.ready = true; const face = film.face = document.createElement('canvas'), gl = face.getContext('webgl2', { alpha: true, premultipliedAlpha: true, antialias: false, powerPreference: 'low-power' }); if (!gl) return null;
  const made = gl.createProgram(); for (const [kind, text] of [[gl.VERTEX_SHADER, '#version 300 es\nin vec2 p; void main() { gl_Position = vec4(p, 0., 1.); }'], [gl.FRAGMENT_SHADER, LENS]]) { const part = gl.createShader(kind); gl.shaderSource(part, text); gl.compileShader(part); if (!gl.getShaderParameter(part, gl.COMPILE_STATUS)) { film.why = gl.getShaderInfoLog(part); return null; } gl.attachShader(made, part); }
  gl.linkProgram(made); if (!gl.getProgramParameter(made, gl.LINK_STATUS)) return null; gl.useProgram(made); gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW); gl.enableVertexAttribArray(gl.getAttribLocation(made, 'p')); gl.vertexAttribPointer(gl.getAttribLocation(made, 'p'), 2, gl.FLOAT, false, 0, 0);
  film.at = n => gl.getUniformLocation(made, n); film.names = Object.fromEntries('size mid r t glow day dusk scene loud wave apart at gaze others'.split(' ').map(n => [n, film.at(n)])); face.addEventListener('webglcontextlost', () => { film.ready = false; }); return film.gl = gl;
}

function light(pen, s, { x, y, r }, t, day, scene) {
  const wide = pen.canvas.width, high = pen.canvas.height, gl = lens(), k = Math.min(1, Math.sqrt(7e5 / (wide * high))) * s.fine, w = Math.max(1, Math.round(wide * k)), h = Math.max(1, Math.round(high * k)), sharp = wide / (pen.canvas.clientWidth || wide), n = film.names;
  if (!gl) { const g = pen.createRadialGradient(x, y, 0, x, y, r); g.addColorStop(0, '#fff6dc'); g.addColorStop(.3, '#ffd98a'); g.addColorStop(1, 'rgba(244,185,90,0)'); pen.fillStyle = g; pen.beginPath(); pen.arc(x, y, r, 0, TURN); pen.fill(); return; }
  if (film.face.width !== w || film.face.height !== h) { film.face.width = w; film.face.height = h; } gl.viewport(0, 0, w, h); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
  gl.uniform2f(n.size, w, h); gl.uniform2f(n.mid, x * sharp * k, y * sharp * k); gl.uniform1f(n.r, r * sharp * k); gl.uniform1f(n.t, t % 1000); gl.uniform1f(n.glow, s.glow + s.loud * .35); gl.uniform1f(n.day, day ? 1 : 0); gl.uniform1f(n.dusk, s.dusk); gl.uniform1f(n.scene, scene ? 1 : 0); gl.uniform1f(n.loud, s.loud); gl.uniform1f(n.wave, s.wave); gl.uniform1f(n.apart, s.apart); gl.uniform4fv(n.others, around(s)); gl.uniform3f(n.at, ...s.at); gl.uniform2f(n.gaze, ...s.gaze); gl.drawArrays(gl.TRIANGLES, 0, 3);
  pen.save(); pen.setTransform(1, 0, 0, 1, 0, 0); pen.imageSmoothingQuality = 'high'; pen.drawImage(film.face, 0, 0, w, h, 0, 0, wide, high); pen.restore();
}
function draw(now) {
  // While it rests or thinks, half the pictures are enough. The rest of the graphics chip belongs to the model.
  if (sight.mood !== 'speak' && sight.mood !== 'listen' && now - sight.last < 28) return requestAnimationFrame(draw);
  const gone = (now - (sight.last || now)) / 1000, dt = Math.min(.05, gone); for (const c of sight.places) if (!c.isConnected && c.was) sight.places.delete(c); const seen = [...sight.places].filter(c => c.isConnected && c.clientWidth); sight.last = now;
  // A slow computer gets a coarser picture instead of a jerky one.
  if (gone > .05 && gone < .5) { if (++sight.slow > 45 && sight.fine > .5) { sight.fine *= .8; sight.slow = 0; } } else if (sight.slow) sight.slow -= .5;
  const scope = sight.scope?.(); let loud = 0; if (scope) { scope.getByteFrequencyData(sight.sound); for (let i = 2; i < 60; i++) loud += sight.sound[i] / 58 / 255; }
  if (sight.mood === 'speak') loud = sight.word * .8;
  if ((sight.away -= dt) < 0) { const a = Math.random() * TURN, far = Math.random() < .5 ? .8 : .2; sight.to = [Math.cos(a) * far, Math.sin(a) * far]; sight.away = 1.8 + Math.random() * 3; }
  if (still.matches) { const m = MOODS[sight.mood] || MOODS.rest; Object.assign(sight, { at: [0, m.high, m.near], glow: m.glow, dusk: m.dusk, apart: sight.heard ? m.apart : 0, gaze: [0, 0], loud: 0 }); } else step(sight, dt, Math.min(1, loud));
  document.body.classList.toggle('dusk', sight.dusk > .4 && seen.some(c => c.id === 'sky'));
  for (const face of seen) {
    const wide = face.clientWidth, high = face.clientHeight, sharp = Math.min(2, devicePixelRatio || 1), pen = face.getContext('2d'); face.was = true;
    if (face.width !== Math.round(wide * sharp) || face.height !== Math.round(high * sharp)) { face.width = Math.round(wide * sharp); face.height = Math.round(high * sharp); }
    pen.setTransform(sharp, 0, 0, sharp, 0, 0); pen.clearRect(0, 0, wide, high); light(pen, sight, stands(face, wide, high), still.matches ? 2 : now / 1000, face.closest('[data-theme]')?.dataset.theme === 'light', face.id === 'sky' || face.parentElement.id === 'hello');
  }
  // It lives as long as somebody can see it. Whoever asked their computer for less motion gets a still one.
  if (seen.length && !(still.matches && sight.mood !== 'wait')) requestAnimationFrame(draw); else sight.running = false;
}
const move = () => { if (!sight.running) { sight.running = true; sight.last = 0; requestAnimationFrame(draw); } };
function mood(name, until = 0) { Object.assign(sight, { mood: name, until, since: performance.now() }); move(); }
function nod() { sight.dip = 1; move(); }
function done() { ring(.6); }

// Two soft, clear tones, a fifth apart, the second a moment later. Whoever turned spoken answers off hears nothing.
function ring(hard) {
  move(); if (localStorage.getItem('speak') === 'off' || !navigator.userActivation?.hasBeenActive) return;
  const air = sight.tone ||= new AudioContext(), out = new GainNode(air, { gain: .07 * hard }), at = air.currentTime; air.resume?.(); out.connect(air.destination);
  for (const [pitch, after] of [[440, 0], [660, .09]]) { const tone = new OscillatorNode(air, { frequency: pitch }), g = new GainNode(air, { gain: 0 }), on = at + after; g.gain.setValueAtTime(0, on); g.gain.linearRampToValueAtTime(1, on + .02); g.gain.exponentialRampToValueAtTime(.001, on + .7); tone.connect(g).connect(out); tone.start(on); tone.stop(on + .7); }
}

// What floats around it lies nearer or farther: when the pointer moves, the near things move more.
function deep(root) { root.addEventListener('pointermove', e => { if (still.matches || e.pointerType === 'touch') return; const b = root.getBoundingClientRect(); root.style.setProperty('--px', ((e.clientX - b.left) / b.width - .5).toFixed(3)); root.style.setProperty('--py', ((e.clientY - b.top) / b.height - .5).toFixed(3)); }); return root; }

// A place to see it. It looks at the pointer, and answers with a tone when it is tapped.
function lit(face = document.createElement('canvas')) {
  face.classList.add('light'); face.setAttribute('aria-hidden', 'true');
  const at = e => { const b = face.getBoundingClientRect(), p = stands(face, b.width, b.height), x = e.clientX - b.left - p.x, y = e.clientY - b.top - p.y; return { x, y, r: p.r, far: Math.hypot(x, y) }; };
  face.addEventListener('pointermove', e => { const p = at(e), n = Math.max(p.r * 1.6, p.far); sight.to = [p.x / n, p.y / n]; sight.away = 2; face.style.cursor = p.far < p.r ? 'pointer' : ''; });
  face.addEventListener('pointerdown', e => { if (at(e).far < at(e).r) ring(1); });
  sight.places.add(face); new ResizeObserver(move).observe(face); move(); return face;
}
