/* A meter for AI, built like the one that counts electricity in a house. The wheels show what this month has cost and how much was read
   and written. The disc turns while a model works, and stands still when none does. Beside it are the two controls that a person needs
   every day: the red button that stops all AI, and the dial that says where spending has to stop. The lit ring around the dial is what
   is spent already, so when it reaches the pointer, nothing more is. */
import { T, stuff, drawn } from './studio.js';
import { RoundedBoxGeometry } from './RoundedBoxGeometry.js';
import { turned, metals, kit, socket, bottom, TAU } from './metal.js';
import { stopper } from './panel.js';

const PITCH = 1.6, R = PITCH * 10 / TAU, ARC = .72, WIDE = 1.16, GAP = .06, FONT = '-apple-system,"Segoe UI",sans-serif', SPOTS = 11, SWEEP = Math.PI * 1.5, FROM = Math.PI * 1.25;

export function meter(studio, { beside = 12.6 } = {}) {
  const all = new T.Group(), light = !studio.dark, { chrome, steel, black, hollow, rings, brushed, wear, brass } = metals(light), { add, many } = kit(all); studio.scene.add(all); studio.floor.visible = false;
  const ink = (map, color = light ? 0x0d0d0c : 0xe4e0d8) => new T.MeshPhysicalMaterial({ color, metalness: 0, roughness: .6, transparent: true, depthWrite: false, map });
  const print = (w, h, paint, scale = 150) => { const map = drawn(Math.round(w * scale), Math.round(h * scale), (x, a, b) => { x.clearRect(0, 0, a, b); x.translate(a / 2, b / 2); x.scale(scale, -scale); x.fillStyle = x.strokeStyle = '#fff'; paint(x); }); return new T.Mesh(new T.PlaneGeometry(w, h), ink(map)); };
  // Letters upright, although the drawing counts upwards.
  const say = (x, text, at, y, size, weight = 450, align = 'center') => { x.save(); x.translate(at, y); x.scale(1 / 100, -1 / 100); x.font = `${weight} ${size * 100}px ${FONT}`; x.textAlign = align; x.textBaseline = 'middle'; x.fillText(text, 0, 0); x.restore(); };

  // The wall that everything is mounted on. It is larger than the picture.
  const wall = add(new RoundedBoxGeometry(150, 90, .5, 4, .14).translate(beside / 2, 0, -.25), stuff(light ? { color: 0xe6e8e4, metalness: 0, roughness: .92, envMapIntensity: 1.5, bumpMap: wear, bumpScale: .1 } : { color: 0x2b2b2b, metalness: .75, roughness: .5, roughnessMap: wear, bumpMap: wear, bumpScale: .15 })); wall.userData = {};

  // The housing: a cast ring on the wall, the ring that holds the glass, and what stands behind the works.
  add(turned([[6.2, 1.0], [7.35, 1.0], [7.75, .62], [7.8, 0]], .1), black); add(turned([[6.28, .9], [6.36, 1.86], [6.95, 1.9], [7.16, 1.62], [7.2, .9]], .09), steel); add(new T.CircleGeometry(6.4, 128), stuff({ color: 0x1c1d1e, metalness: .85, roughness: .55, roughnessMap: wear }), all, false).position.z = .72;
  { const list = [.25, .75, 1.25, 1.75].map(k => new T.Matrix4().makeScale(.8, .8, .8).setPosition(7.48 * Math.cos(k * Math.PI), 7.48 * Math.sin(k * Math.PI), .72)); many(socket(), steel, list); many(bottom(), hollow, list); }

  // The plate with the two counters. Its windows are cut out, so that the wheels lie behind it and its edge throws a shadow on them.
  const plate = new T.Shape(), low = -1.28, r = 5.72, side = Math.acos(low / r) - Math.PI / 2; plate.absarc(0, 0, r, -side, Math.PI + side, false); plate.closePath();
  const rows = [{ y: 2.94, whole: 4, after: 2 }, { y: .42, whole: 7, after: 0 }], span = q => { const n = q.whole + q.after; return n * (WIDE + GAP) + (q.after ? .26 : 0) + (Math.ceil(q.whole / 3) - 1) * .14; };
  for (const q of rows) { const w = span(q) / 2 + .1, v = .78, hole = new T.Path(); hole.moveTo(-w, q.y - v); hole.lineTo(-w, q.y + v); hole.lineTo(w, q.y + v); hole.lineTo(w, q.y - v); hole.closePath(); plate.holes.push(hole); }
  const cut = new T.ExtrudeGeometry(plate, { depth: .1, bevelEnabled: true, bevelSize: .035, bevelThickness: .035, bevelSegments: 2, curveSegments: 96 }), lay = geo => { const p = geo.attributes.position, uv = geo.attributes.uv; for (let i = 0; i < p.count; i++) uv.setXY(i, p.getX(i) / 9, p.getY(i) / 3); return geo; };
  const metal = stuff({ color: light ? 0xd6d5d1 : 0xb9b8b4, metalness: .55, roughness: .52, bumpMap: brushed, bumpScale: .08, roughnessMap: wear }), FACE = 3.62; add(lay(cut), metal).position.z = FACE; add(new T.PlaneGeometry(10.4, 5.2), stuff({ color: 0x070707, roughness: 1 }), all, false).position.set(0, 1.4, 1.2);
  let unit = ''; const text = new T.Group(); all.add(text); function lettering(name) { if (name === unit) return; unit = name; for (const m of [...text.children]) { m.material.map.dispose(); m.material.dispose(); m.geometry.dispose(); text.remove(m); }
    const p = print(11.4, 7.2, x => { x.translate(0, -2.2); say(x, 'Mellobell', 0, 4.62, .56, 550); say(x, '$', -span(rows[0]) / 2 - .5, rows[0].y, .95, 450); say(x, 'Dollars this month', 0, 1.7, .5); say(x, name, 0, -.82, .5); }); p.material.color.setHex(0x131311); p.position.set(0, 2.2, FACE + .137); text.add(p); studio.wake(); }

  // A wheel shows ten figures. Only its front is there, and the figures move over it.
  const figures = (paper, color) => drawn(2560, 256, (x, w, h) => { x.fillStyle = paper; x.fillRect(0, 0, w, h); const shade = x.createLinearGradient(0, 0, 0, h); shade.addColorStop(0, 'rgba(255,255,255,.16)'); shade.addColorStop(.035, 'rgba(255,255,255,0)'); shade.addColorStop(.965, 'rgba(0,0,0,0)'); shade.addColorStop(1, 'rgba(0,0,0,.35)'); x.fillStyle = shade; x.fillRect(0, 0, w, h); x.fillStyle = color; x.font = `500 212px ${FONT}`; x.textAlign = 'center'; x.textBaseline = 'middle'; for (let i = 0; i < 10; i++) { x.save(); x.translate((i + .5) * w / 10, h / 2); x.rotate(Math.PI / 2); x.fillText(i, 0, 14); x.restore(); } }, true);
  const prints = [figures('#141413', '#f2efe8'), figures('#e9e6de', '#1a1917')], front = new T.CylinderGeometry(R, R, WIDE, 40, 1, true, -ARC / 2, ARC).rotateZ(Math.PI / 2), counters = rows.map((q, k) => {
    const g = new T.Group(), n = q.whole + q.after, wheels = []; g.userData = { id: k ? 'tokens' : 'cost', name: k ? 'Read and written this month' : 'What this month has cost' }; all.add(g); let x = -span(q) / 2;
    for (let i = 0; i < n; i++) { if (i && i < q.whole && (q.whole - i) % 3 === 0) x += .14; if (i === q.whole) x += .26; const map = prints[i >= q.whole ? 1 : 0].clone(); map.repeat.set(ARC / TAU, 1); map.needsUpdate = true; const m = add(front, stuff({ map, roughness: .62, metalness: 0, clearcoat: .15 }), g, false); m.position.set(x + WIDE / 2, q.y, FACE - .1 - R); x += WIDE + GAP; wheels.push({ map, off: Math.sin(i * 7.3 + k * 2.1) * .035 }); }
    if (q.after) add(new T.CylinderGeometry(.085, .085, .06, 24).rotateX(Math.PI / 2), chrome, g, false).position.set(-span(q) / 2 + q.whole * (WIDE + GAP) + .14 + .1, q.y - .5, FACE - .02);
    return { wheels, now: 0, want: 0, from: 0, t: 1 }; });
  // As in a car: a wheel moves on while the one after it goes from nine to nought.
  function roll(c) { const n = c.wheels.length; let carry = c.now % 1; for (let i = n - 1; i >= 0; i--) { const unit = 10 ** (n - 1 - i), figure = Math.floor(c.now / unit) % 10, at = figure + carry; const w = c.wheels[i]; w.map.offset.x = (at + .5 + w.off) / 10 - ARC / TAU / 2; carry = figure === 9 ? carry : 0; } }

  // The disc: aluminium, thin, with a dark mark on its rim and the two holes that keep it from creeping when nothing runs.
  const disc = new T.Group(), DISC = 4.86, Y = -2.5; disc.position.set(0, Y, .92); disc.userData = { id: 'disc', name: '' }; all.add(disc); { const spokes = stuff({ color: 0xc9cbcc, metalness: 1, roughness: .3, anisotropy: .8, bumpMap: rings, bumpScale: .1, roughnessMap: wear }), g = turned([[0, .1], [DISC - .02, .1], [DISC, .08], [DISC, -.08], [DISC - .02, -.1], [0, -.1]], .015, 256).rotateX(-Math.PI / 2); add(g, spokes, disc);
    const rim = drawn(4096, 32, (x, w, h) => { x.fillStyle = '#c4c6c7'; x.fillRect(0, 0, w, h); x.fillStyle = '#2a2a29'; for (let i = 0; i < 100; i++) x.fillRect(i * w / 100, i % 5 ? h * .5 : 0, i % 5 ? 5 : 9, h); x.fillStyle = '#0c0c0c'; x.fillRect(0, 0, w * .05, h); }, true); add(new T.CylinderGeometry(DISC + .004, DISC + .004, .15, 256, 1, true), stuff({ map: rim, metalness: .4, roughness: .45 }), disc, false);
    for (const k of [0, Math.PI]) { const o = add(new T.CylinderGeometry(.2, .2, .012, 32), hollow, disc, false); o.position.set(3.9 * Math.cos(k), .105, 3.9 * Math.sin(k)); } add(new T.CylinderGeometry(.13, .13, 3.1, 32), chrome, disc).position.y = .4; add(turned([[0, .34], [.42, .34], [.46, .3], [.46, 0]], .03, 48).rotateX(-Math.PI / 2), brass, disc).position.y = .1; }
  // The magnets that brake it, one on each side, and the posts that carry the plate.
  const cast = stuff({ color: 0x4a4c4e, metalness: .85, roughness: .62, roughnessMap: wear, bumpMap: wear, bumpScale: .5 }); for (const s of [-1, 1]) { const g = new T.Group(); g.position.set(s * 4.72, Y, 1.9); all.add(g); add(new RoundedBoxGeometry(1.5, .82, 1.7, 4, .12), cast, g).position.y = .66; add(new RoundedBoxGeometry(1.5, .82, 1.7, 4, .12), cast, g).position.y = -.66; add(new RoundedBoxGeometry(.5, 2.1, 1.7, 4, .1), cast, g).position.x = s * .62; add(new T.CylinderGeometry(.17, .17, 2.8, 32).rotateX(Math.PI / 2), steel, all).position.set(s * 4.75, -.86, 2.3); }
  // Below the disc it says what one turn stands for.
  { const p = new T.Shape(), top = -3.72, a = Math.asin(-top / r); p.absarc(0, 0, r, -Math.PI + a, -a, false); p.closePath(); add(lay(new T.ExtrudeGeometry(p, { depth: .1, bevelEnabled: true, bevelSize: .035, bevelThickness: .035, bevelSegments: 2, curveSegments: 64 })), metal).position.z = FACE - .5; const t = print(7, 1, x => say(x, 'It turns while a model works', 0, 0, .44)); t.material.color.setHex(0x131311); t.position.set(0, -4.34, FACE - .36); all.add(t); }

  // The glass adds what it mirrors to what is behind it, as clear glass does. It mirrors the soft boxes of the studio and not the lamps in them,
  // which stand somewhere else in each shot and would leave a dot for every one.
  const glass = new T.MeshPhysicalMaterial({ color: 0x000000, metalness: 0, roughness: .06, specularIntensity: 1, envMapIntensity: light ? .4 : .55, transparent: true, blending: T.AdditiveBlending, depthWrite: false });
  glass.onBeforeCompile = s => { s.fragmentShader = s.fragmentShader.replace('#include <lights_fragment_end>', '#include <lights_fragment_end>\nreflectedLight.directSpecular=vec3(0.);'); };
  const jar = add(turned([[0, 6.5], [4.6, 6.3], [6.05, 5.35], [6.3, 4.2], [6.32, 1.2]], .9, 192), glass, all, false); jar.receiveShadow = false; jar.raycast = () => {}; jar.renderOrder = 5;
  // A wire with a lead seal, as the electricity board puts on: what was counted can't be changed by hand.
  { const seal = new T.Group(); seal.position.set(4.95, -5.42, 1.3); seal.userData = { id: 'seal', name: 'What was counted can’t be changed in Mellobell' }; all.add(seal); add(new T.TubeGeometry(new T.CatmullRomCurve3([[-.55, .55, .3], [-.1, .28, .62], [.12, -.35, .5], [.02, -.95, .34], [-.2, -.4, .28], [-.62, .3, .12]].map(p => new T.Vector3(...p))), 60, .035, 10), chrome, seal); const lead = add(turned([[0, .2], [.44, .2], [.5, .14], [.5, 0]], .04, 64), stuff({ color: 0x77797b, metalness: .8, roughness: .55, roughnessMap: wear, bumpMap: wear, bumpScale: .4 }), seal); lead.position.set(.02, -1.3, .3); lead.rotation.x = -.1; }

  // The dial for the limit, with its numbers let into the wall and the lit ring for what is spent.
  const knob = new T.Group(), KY = -4.35; knob.position.set(beside, KY, 0); knob.userData = { id: 'limit', name: 'Turn it to set where spending stops' }; all.add(knob); const spin = new T.Group(); knob.add(spin); { add(turned([[1.7, .16], [2.2, .16], [2.28, .08], [2.28, 0]], .03), steel, knob); const s = new T.Shape(), teeth = 60; for (let i = 0; i <= teeth * 4; i++) { const a = i / teeth / 4 * TAU, q = 1.74 + [0, .075, .075, 0][i % 4]; s[i ? 'lineTo' : 'moveTo'](q * Math.cos(a), q * Math.sin(a)); }
    const grip = new T.ExtrudeGeometry(s, { depth: 1.34, bevelEnabled: true, bevelSize: .06, bevelThickness: .08, bevelSegments: 3 }); add(grip, black, spin).position.z = .22; add(turned([[0, 1.72], [1.46, 1.72], [1.56, 1.64], [1.58, 1.5]], .03), steel, spin); const line = stuff({ color: 0xf2efe8, roughness: .5 }); add(new RoundedBoxGeometry(.15, .92, .05, 2, .02).translate(0, 1.02, 1.735), line, spin, false); add(new RoundedBoxGeometry(.13, .1, 1.3, 2, .03).translate(0, 1.8, .95), line, spin, false); }
  add(new T.RingGeometry(2.42, 2.66, 128), stuff({ color: 0x050505, roughness: .7 }), knob, false).position.z = .012; const glow = stuff({ color: 0x000000, roughness: .6, emissive: 0xffe3b8, emissiveIntensity: 1.35 }), track = add(new T.RingGeometry(2.45, 2.63, 128, 1, 0, .001), glow, knob, false); track.position.z = .02;
  const place = i => FROM - SWEEP * i / (SPOTS - 1), numbers = new T.Group(); knob.add(numbers); let marks = [];
  function engrave(list) { marks = list; for (const m of [...numbers.children]) { m.material.map?.dispose(); m.material.dispose(); m.geometry.dispose(); numbers.remove(m); } const ticks = print(8.6, 8.6, x => { list.forEach((v, i) => { const a = place(i); x.lineWidth = .055; x.beginPath(); x.moveTo(2.82 * Math.cos(a), 2.82 * Math.sin(a)); x.lineTo(3.06 * Math.cos(a), 3.06 * Math.sin(a)); x.stroke(); }); }, 120); ticks.position.z = .012; numbers.add(ticks);
    list.forEach((v, i) => { const a = place(i), last = v == null, label = last ? 'No limit' : v.toLocaleString('en-US'), w = last ? 2.1 : Math.max(1.5, label.length * .36), q = last ? 3.95 : 3.24 + label.length * .15 * Math.abs(Math.cos(a)) + .27 * Math.abs(Math.sin(a)), m = print(w, .8, x => say(x, label, 0, 0, .54)); m.position.set(q * Math.cos(a) + (last ? .35 : 0), q * Math.sin(a) - (last ? .1 : 0), .012); m.userData = { id: `at ${i}`, name: last ? 'No limit' : `Stop at $${label} a month` }; numbers.add(m); }); studio.wake(); }
  { const t = print(6, .9, x => say(x, 'Limit in dollars', 0, 0, .56)); t.position.set(beside, KY - 3.95, .012); all.add(t); }
  const button = stopper(all, light, { steel, wear, size: 74 }); button.group.position.set(beside, 5.35, 0);

  const calm = matchMedia('(prefers-reduced-motion:reduce)').matches; let turn = { now: 0, want: 0, speed: 0 }, held = false, busy = 0, since = 0, rate = 0;
  const settle = () => { spin.rotation.z = place(turn.now) - Math.PI / 2; }; settle(); counters.forEach(roll);
  studio.each.push((dt, t) => {
    let moving = button.move(dt); const s = Math.min(dt, .04);
    for (const c of counters) if (c.t < 1) { c.t = calm ? 1 : Math.min(1, c.t + s / 1.5); const e = 1 - (1 - c.t) ** 4; c.now = c.t === 1 ? c.want : c.from + (c.want - c.from) * e; roll(c); moving = true; }
    if (Math.abs(turn.want - turn.now) > .0008 || Math.abs(turn.speed) > .004) { if (calm || held) { turn.now = turn.want; turn.speed = 0; } else for (let left = s; left > 0; left -= .004) { const q = Math.min(left, .004); turn.speed += ((turn.want - turn.now) * 620 - turn.speed * 34) * q; turn.now += turn.speed * q; } settle(); moving = true; }
    return moving;
  });
  // While a model works, the disc moves on eight times a second and no faster, since every picture takes a little of the graphics chip that the model may be using.
  const pace = setInterval(() => { rate += ((busy ? 1 : 0) - rate) * (busy ? .5 : .22); if (rate < .02 || calm || !studio.live || document.hidden) return; disc.rotation.y -= rate * .085 * Math.min(3, .7 + busy * .3); studio.wake(); }, 125);
  return {
    all, knob, get marks() { return marks; },
    end() { clearInterval(pace); },
    // What stands on the counters: dollars, and tokens in the unit that fits on seven wheels.
    show(cost, tokens) { const unitOf = tokens < 1e7 ? [1, 'Tokens this month'] : tokens < 1e10 ? [1e3, 'Thousand tokens this month'] : [1e6, 'Million tokens this month']; lettering(unitOf[1]); [Math.min(999_999, Math.round(cost * 100)), Math.min(9_999_999, Math.floor(tokens / unitOf[0]))].forEach((v, i) => { const c = counters[i]; if (c.want === v) return; c.from = c.now; c.want = v; c.t = 0; }); studio.wake(); },
    // How many calls run, and what to say about them.
    works(n, said) { busy = n; disc.userData.name = said || ''; },
    stop(on) { button.on(on); studio.wake(); },
    scale(list) { if (list.join() !== marks.join()) engrave(list); },
    // Where the pointer stands, as a place among the marks. `by` is true while a hand is on it.
    limit(i, by) { turn.want = i; held = !!by; studio.wake(); },
    spent(i, near) { const a = SWEEP * Math.max(0, Math.min(SPOTS - 1, i)) / (SPOTS - 1); track.geometry.dispose(); track.geometry = new T.RingGeometry(2.45, 2.63, 160, 1, FROM - a, Math.max(.0005, a)); glow.emissive.setHex(near ? 0xff5a14 : 0xffe3b8); studio.wake(); },
    // The place among the marks where a point on the wall lies, seen from the middle of the dial.
    at(point) { const p = knob.worldToLocal(point.clone()); let a = FROM - Math.atan2(p.y, p.x); a = (a % TAU + TAU) % TAU; if (a > SWEEP) a = a - SWEEP < (TAU - SWEEP) / 2 ? SWEEP : 0; return a / SWEEP * (SPOTS - 1); } };
}
