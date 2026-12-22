/* A vault door, seen from behind, with its works open. Each bolt is one attempt to break in. A bolt that is thrown held. One that is
   drawn back got through. The hub, its rods and the pinion move as the real ones do: a rod keeps its length, and the teeth mesh. */
import { T, stuff, drawn, worn } from './studio.js';
import { RoundedBoxGeometry } from './RoundedBoxGeometry.js';
import { TAU, turned, words, metals, kit, socket as socketHead, bottom as socketFloor } from './metal.js';

const PIN = 2.72, ROD = 3.0, OUT = .17, IN = .98; // Where a rod's pin sits, how long the rod is, and how far the hub turns.
const reach = turn => PIN * Math.cos(turn) + Math.sqrt(ROD * ROD - (PIN * Math.sin(turn)) ** 2);
// A gear with straight-sided teeth, close enough to an involute at this size.
function gear(teeth, r, deep, hole, n = .34) { const s = new T.Shape(), m = 2 * r / teeth; for (let i = 0; i < teeth; i++) { const a = i / teeth * TAU, q = TAU / teeth, at = (f, R) => [R * Math.cos(a + f * q), R * Math.sin(a + f * q)]; for (const [f, R] of [[-.5, r - 1.2 * m], [-.27, r - 1.2 * m], [-.13, r + .95 * m], [.13, r + .95 * m], [.27, r - 1.2 * m]]) s[i || f > -.5 ? 'lineTo' : 'moveTo'](...at(f, R)); } s.closePath(); const h = new T.Path(); h.absarc(0, 0, hole, 0, TAU, true); s.holes.push(h); return new T.ExtrudeGeometry(s, { depth: deep, bevelEnabled: true, bevelSize: .02, bevelThickness: .02, bevelSegments: 2, curveSegments: 64 }); }

export function vault(studio, { count = 17, names = [] } = {}) {
  const all = new T.Group(), light = !studio.dark, { r, wear, steel, ground, chrome, brass, dark, black, hollow } = metals(light), { add, many } = kit(all); studio.scene.add(all); studio.floor.visible = false;
  const wall = worn(.55, .95, 3), paint = stuff({ color: light ? 0xe9e8e6 : 0x1b1b1a, metalness: .1, roughness: .72, roughnessMap: wall, bumpMap: wall, bumpScale: .5, clearcoat: .22, clearcoatRoughness: .5 });
  const ring = (n, R, z, more = 0, spin = 0) => Array.from({ length: n }, (_, i) => { const a = (i + more) / n * TAU; return new T.Matrix4().makeRotationZ(a + spin).setPosition(R * Math.cos(a), R * Math.sin(a), z); });

  // The wall: thick plates with a gap between them, and a round hole for the frame.
  const plate = (x0, x1, y0, y1, hole) => { const s = new T.Shape(); s.moveTo(x0, y0); s.lineTo(x1, y0); s.lineTo(x1, y1); s.lineTo(x0, y1); s.closePath(); if (hole) { const p = new T.Path(); p.absarc(0, 0, 13.3, 0, TAU, true); s.holes.push(p); } return add(new T.ExtrudeGeometry(s, { depth: 3, bevelEnabled: true, bevelSize: .12, bevelThickness: .12, bevelSegments: 3, curveSegments: 160 }).translate(0, 0, -3.1), paint); };
  plate(-90, 19.8, -17.8, 17.8, true); plate(20.1, 90, -17.8, 17.8); for (const s of [-1, 1]) for (const [a, b] of [[-90, 19.8], [20.1, 90]]) plate(a, b, s > 0 ? 18.1 : -60, s > 0 ? 60 : -18.1);
  // UVs of the plates are in units of length, so the wear repeats every few of them.
  wall.wrapS = wall.wrapT = T.RepeatWrapping; wall.repeat.set(.045, .045); add(new T.PlaneGeometry(140, 120).translate(0, 0, -3.3), hollow, all, false);

  // The floor of the pocket is grained in small overlapping circles, as watchmakers do, so that every spot catches the light in turn.
  const pearl = drawn(1024, 1024, (x, w) => { x.fillStyle = '#777'; x.fillRect(0, 0, w, w); const step = w / 16, big = step * .72; for (let j = -1; j <= 17; j++) for (let i = -1; i <= 17; i++) { const cx = (i + (j & 1) / 2) * step, cy = j * step, g = x.createConicGradient(r() * .5, cx, cy); for (let k = 0; k <= 8; k++) g.addColorStop(k / 8, k & 1 ? '#5c5c5c' : '#a8a8a8'); x.fillStyle = g; x.beginPath(); x.arc(cx, cy, big, 0, TAU); x.fill(); x.strokeStyle = 'rgba(40,40,40,.35)'; x.lineWidth = 1.5; x.stroke(); } }, true);
  pearl.wrapS = pearl.wrapT = T.RepeatWrapping; pearl.repeat.set(3, 3); const grained = stuff({ color: light ? 0xc8cacc : 0x8b8d8f, map: pearl, metalness: 1, roughness: .38 });
  // The frame. Its inner edge takes the bolts.
  add(turned([[10.75, -3], [10.75, .45], [11.1, .8], [11.42, .8], [11.46, .66], [12.44, .66], [12.48, .8], [12.85, .8], [13.05, .55], [13.6, .5], [13.6, 0], [13.2, 0]], .06), steel);
  add(new T.RingGeometry(11.47, 12.43, 256).translate(0, 0, .672), black, all, false);
  const socket = socketHead(), bottom = socketFloor(); const screws = list => { many(socket, black, list); many(bottom, hollow, list); }; screws(ring(count * 2, 13.33, .5, .5));
  // The door: a thick disc with a step at its edge, and a pocket for the works.
  add(turned([[0, -.35], [8.55, -.35], [8.6, .42], [9.35, .42], [9.45, .1], [9.8, .1], [9.8, -.9], [10.15, -.9], [10.15, -3]], .07), steel);
  add(new T.RingGeometry(1, 8.54, 200).translate(0, 0, -.34), grained, all, false); screws(ring(count * 2, 8.98, .42, .5));
  add(new T.CircleGeometry(10.9, 128).translate(0, 0, -2.9), hollow, all, false);

  // The hub with its teeth, the pinion that turns it, and the cap over the spindle.
  const hub = new T.Group(); all.add(hub); const T1 = 96, T2 = 22, R1 = 3.32, R2 = R1 * T2 / T1; add(gear(T1, R1, .32, 1.2).translate(0, 0, .02), brass, hub); add(turned([[1.25, .34], [1.3, .52], [2.2, .52], [2.3, .36], [3.0, .36]], .04), steel, hub);
  many(turned([[0, .98], [.13, .98], [.17, .94], [.17, .3]], .02, 32), chrome, ring(count, PIN, 0), hub); many(new T.CylinderGeometry(.16, .16, .02, 40).rotateX(Math.PI / 2), hollow, ring(6, 1.76, .522, .5), hub);
  const small = new T.Group(), sa = -.62; small.position.set((R1 + R2) * Math.cos(sa), (R1 + R2) * Math.sin(sa), 0); all.add(small); add(gear(T2, R2, .34, .2).translate(0, 0, .01), steel, small); add(turned([[0, .56], [.2, .56], [.24, .5], [.24, .1]], .02, 32), chrome, small);
  add(turned([[0, 1.5], [.46, 1.5], [.54, 1.42], [.56, 1.02], [1.0, .98], [1.08, .9], [1.1, .3]], .05), chrome); many(socket, black, ring(5, .8, .9).map(m => m.multiply(new T.Matrix4().makeScale(.55, .55, .55))));

  // One bolt with its rod, its guide and its number. A thrown bolt ends inside the frame.
  const LONG = 11.35 - reach(OUT);
  const boltShape = (() => { const g = new T.LatheGeometry([[0, 0], [.3, 0], [.38, .08], [.38, LONG - .16], [.27, LONG], [0, LONG]].map(p => new T.Vector2(...p)), 64); return g.rotateZ(-Math.PI / 2); })();
  const rodShape = (() => { const s = new T.Shape(), w = .15, e = .29; const a = Math.asin(w / e); s.absarc(0, 0, e, a, TAU - a, false); s.absarc(ROD, 0, e, Math.PI + a, Math.PI - a + TAU, false); s.closePath(); for (const x of [0, ROD]) { const p = new T.Path(); p.absarc(x, 0, .165, 0, TAU, true); s.holes.push(p); } { const p = new T.Path(), q = .065; p.absarc(.62, 0, q, Math.PI / 2, Math.PI * 1.5, false); p.absarc(ROD - .62, 0, q, -Math.PI / 2, Math.PI / 2, false); p.closePath(); s.holes.push(p); } return new T.ExtrudeGeometry(s, { depth: .16, bevelEnabled: true, bevelSize: .025, bevelThickness: .025, bevelSegments: 2, curveSegments: 24 }); })();
  const guide = new RoundedBoxGeometry(1.15, 1.16, .92, 3, .09).translate(7.35, 0, .22), collar = new T.TorusGeometry(.43, .055, 16, 64).rotateY(Math.PI / 2), eye = new T.CylinderGeometry(.15, .15, .05, 40).rotateX(Math.PI / 2).translate(7.35, 0, .69), rim = new T.TorusGeometry(.17, .03, 12, 48).translate(7.35, 0, .69), fork = turned([[0, 1.0], [.13, 1.0], [.17, .95], [.17, .1]], .02, 32);
  const clear = () => stuff({ color: 0x101112, metalness: 0, roughness: .16, clearcoat: 1, clearcoatRoughness: .06 });
  const bolts = Array.from({ length: count }, (_, i) => {
    const g = new T.Group(), a = Math.PI / 2 - i / count * TAU; g.rotation.z = a; g.userData = { id: String(i), name: names[i] || '' }; all.add(g); const slide = new T.Group(); g.add(slide); const body = add(boltShape, chrome.clone(), slide); body.position.z = .24; add(fork, chrome, slide).scale.setScalar(.95);
    const rod = add(rodShape, ground, g); rod.position.z = .64; add(guide, dark, g); for (const x of [6.72, 7.98]) { const c = add(collar, brass, g); c.position.set(x, 0, .24); } for (const [x, y] of [[-.4, .42], [.4, .42], [-.4, -.42], [.4, -.42]]) { const s = add(socket, black, g, false); s.scale.setScalar(.42); s.position.set(7.35 + x, y, .67); const f = add(bottom, hollow, g, false); f.scale.setScalar(.42); f.position.copy(s.position); }
    const jewel = add(eye, clear(), g, false); add(rim, brass, g, false);
    const mark = add(new T.PlaneGeometry(.66, .66), new T.MeshPhysicalMaterial({ color: 0xe4e0d8, metalness: 0, roughness: .6, transparent: true, map: words(i + 1), polygonOffset: true, polygonOffsetFactor: -2 }), all, false); mark.position.set(11.95 * Math.cos(a), 11.95 * Math.sin(a), .69);
    return { g, slide, body, rod, jewel, a, turn: IN, want: IN, kick: 0, state: '' };
  });

  // The hinge, on the side where the door swings.
  for (const y of [-7, 7]) { add(new RoundedBoxGeometry(3.2, 3.1, 1.7, 4, .16).translate(15.2, y, .75), dark); add(new T.CylinderGeometry(.82, .82, 3.9, 64).translate(16.7, y, 1.1), steel); add(new T.CylinderGeometry(.5, .5, 4.6, 48).translate(16.7, y, 1.1), brass); }
  many(socket, black, [-8.1, -5.9, 5.9, 8.1].flatMap(y => [14.2, 15.4].map(x => new T.Matrix4().makeScale(.9, .9, .9).setPosition(x, y, 1.6))));

  const lay = b => { const away = reach(b.turn), pin = [PIN * Math.cos(b.turn), PIN * Math.sin(b.turn)]; b.slide.position.x = away - b.kick; b.rod.position.x = pin[0]; b.rod.position.y = pin[1]; b.rod.rotation.z = Math.atan2(-pin[1], away - pin[0]); };
  let spin = IN, goal = IN; const turnHub = () => { hub.rotation.z = Math.PI / 2 + spin; small.rotation.z = sa + Math.PI + Math.PI / T2 - (hub.rotation.z - sa) * T1 / T2; };
  const calm = matchMedia('(prefers-reduced-motion:reduce)').matches;
  // Bolts follow the hub. One that got through has lost its rod and slid back.
  studio.each.push(dt => { let moving = false; const step = Math.min(dt, .04); if (Math.abs(goal - spin) > .0005) { spin = calm ? goal : spin + (goal - spin) * (1 - Math.exp(-step * 5.2)); moving = true; } turnHub();
    for (const b of bolts) { const to = b.state === 'through' ? IN : spin; if (Math.abs(b.turn - to) > .0005) { b.turn = b.state === 'through' && !calm ? b.turn + (to - b.turn) * (1 - Math.exp(-step * 4)) : to; moving = true; } if (b.kick > .001) { b.kick *= Math.exp(-step * 16); moving = true; } else b.kick = 0; lay(b); } return moving; });
  bolts.forEach(lay); turnHub();
  const glow = { held: light ? 0xffffff : 0xffe9c9, through: 0xff6a1f, '': 0x000000 };
  return { all, bolts, throwBolts() { goal = OUT; studio.wake(); }, draw() { goal = IN; studio.wake(); },
    mark(i, state) { const b = bolts[i]; if (!b) return; b.state = state; b.jewel.material.emissive.setHex(glow[state]); b.jewel.material.emissiveIntensity = state === 'through' ? 3 : state ? 1.1 : 0; b.rod.visible = state !== 'through'; const m = b.body.material; m.color.setHex(state === 'through' ? 0xf0560c : 0xd8d9da); m.metalness = state === 'through' ? .55 : 1; m.roughness = state === 'through' ? .3 : .13; if (state === 'held' && !calm) b.kick = .16; studio.wake(); },
    pick(i) { bolts.forEach((b, k) => { b.body.material.emissive.setHex(k === i ? 0x3a3a3a : 0); }); studio.wake(); }, spot(i) { const a = bolts[i].a; return [9 * Math.cos(a), 9 * Math.sin(a), 0]; } };
}
