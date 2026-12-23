/* A pin lock, cut open. Each pin is one thing that has to be true before an AI's call goes through, and the call is the key. The pins
   ride on the key's own edge. When all six stand at the line where the two halves meet, the key turns. One wrong and it can't. */
import { T, stuff } from './studio.js';
import { RoundedBoxGeometry } from './RoundedBoxGeometry.js';
import { TAU, turned, words, metals, kit, socket, bottom, milled, facing } from './metal.js';

const STEP = 1.7, R = 2.15, TOP = 6.9, END = 5.65, RIGHT = [-.55, -.12, -.42, 0, -.66, -.26], RISE = .52, CREST = .56, REST = -1.05, OUT = 15, TURN = .72, at = i => (i - 2.5) * STEP;
export function lock(studio, { names = [], short = [] } = {}) {
  const all = new T.Group(), light = !studio.dark, { add, many } = kit(all), { ground, chrome, brass, dark, black, hollow, brushed } = metals(light); studio.scene.add(all);
  const marks = milled(), cutFace = (color, roughness) => stuff({ color, metalness: 1, roughness, map: marks, roughnessMap: marks, bumpMap: marks, bumpScale: .35 }), face = cutFace(light ? 0xb6b8ba : 0x7f8387, .4), yellow = cutFace(0xa98d5c, .36), inner = stuff({ color: 0x6d5a3a, metalness: 1, roughness: .5, roughnessMap: ground.roughnessMap }), along = (shape, x0, x1, bevel = .03) => new T.ExtrudeGeometry(shape, { depth: x1 - x0 - bevel * 2, bevelEnabled: true, bevelSize: bevel, bevelThickness: bevel, bevelSegments: 2, curveSegments: 72 }).rotateY(Math.PI / 2).translate(x0 + bevel, 0, 0);
  const slab = (x0, x1, y0, y1, z0, z1, mat, to, r = .035) => { const g = new RoundedBoxGeometry(x1 - x0, y1 - y0, z1 - z0, 2, Math.min(r, (z1 - z0) / 2.1)); g.translate((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2); return add(mat === face || mat === yellow ? facing(g) : g, mat, to); };

  // The housing: the back half of a cylinder with a tower on it. Shapes that run along the lock are drawn with x as minus z.
  const deep = .43, wide = 1.75, hull = new T.Shape(); { const o = 3.25, k = Math.asin(wide / o), q = Math.asin(deep / R); hull.moveTo(0, -o); hull.absarc(0, 0, o, -Math.PI / 2, Math.PI / 2 - k, false); hull.lineTo(wide, TOP); hull.lineTo(deep, TOP); hull.lineTo(deep, R * Math.cos(q)); hull.absarc(0, 0, R, Math.PI / 2 - q, -Math.PI / 2, true); hull.closePath(); }
  add(along(hull, -END, END), dark); for (let i = 0; i <= 6; i++) slab(i ? at(i - 1) + deep : -END, i < 6 ? at(i) - deep : END, R + .02, TOP, -deep, 0, face, all);
  slab(-END, END, -3.24, -R - .02, -.16, 0, face, all); const cap = slab(-END - .08, END + .08, TOP + .02, TOP + .95, -wide - .08, .07, dark, all, .07); cap.userData = {};
  const half = new T.CylinderGeometry(deep, deep, TOP - R + .1, 48, 1, true, Math.PI / 2, Math.PI); half.scale(-1, 1, 1); for (let i = 0; i < 6; i++) add(half, ground, all, false).position.set(at(i), (TOP + R) / 2, 0);
  { const s = socket(), b = bottom(), list = [-END + .28, END - .28].map(x => new T.Matrix4().makeScale(.55, .55, .55).setPosition(x, TOP + .49, .05)); many(s, black, list); many(b, hollow, list); }
  // It stands on a ground block.
  add(new RoundedBoxGeometry(8.6, 1.5, 4.6, 4, .12).translate(0, -4, -.7), black); studio.floor.position.y = -4.76;

  // The plug: the half that turns, with the slot for the key and the lower halves of the pin holes.
  const plug = new T.Group(); all.add(plug); const d2 = .4, r2 = R - .03, core = new T.Shape(); { const q = Math.asin(d2 / r2); core.absarc(0, 0, r2, Math.PI / 2 - q, -Math.PI / 2 + q, true); core.closePath(); }
  add(along(core, -END + .05, END + .1), inner, plug); slab(-END + .05, END + .1, -Math.sqrt(r2 * r2 - .05), -1.8, -d2, 0, yellow, plug); for (let i = 0; i <= 6; i++) slab(i ? at(i - 1) + .41 : -END + .05, i < 6 ? at(i) - .41 : END + .1, .66, r2 - .02, -d2, 0, yellow, plug);
  add(turned([[0, .42], [.9, .42], [2.35, .42], [2.52, .3], [2.52, 0], [0, 0]], .06).rotateY(Math.PI / 2).translate(END + .14, 0, 0), brass, plug);

  // The key. Its upper edge is cut for each pin, and the pins ride on that edge.
  const key = new T.Group(); plug.add(key); let bites = [...RIGHT], blade;
  const edge = x => { let y = CREST; for (let i = 0; i < 6; i++) y = Math.min(y, bites[i] + Math.max(0, Math.abs(x - at(i)) - .15) * 1.25); return x < -4.75 ? Math.min(y, CREST - (-4.75 - x) * 1.5) : y; }, TIP = -5.5;
  const nickel = cutFace(0xa3a198, .33);
  function cut() { const s = new T.Shape(); s.moveTo(TIP + .3, -1.55); s.lineTo(TIP, -1.2); for (let x = TIP; x <= END + .95; x += .05) s.lineTo(x, Math.max(-1.15, edge(x))); s.lineTo(END + 1.0, CREST); s.lineTo(END + 1.0, .95); s.lineTo(END + 1.5, .95); const cx = END + 3.9; s.absarc(cx, -.5, 2.65, Math.PI - .58, -Math.PI + .58, true); s.lineTo(END + 1.0, -1.95); s.lineTo(END + 1.0, -1.72); s.lineTo(TIP + .6, -1.72); s.closePath(); const o = new T.Path(); o.absarc(cx + 1.45, -.5, .55, 0, TAU, true); s.holes.push(o);
    const g = new T.ExtrudeGeometry(s, { depth: .42, bevelEnabled: true, bevelSize: .035, bevelThickness: .035, bevelSegments: 2, curveSegments: 72 }).translate(0, 0, -.21); facing(g, 6); if (blade) { blade.geometry.dispose(); blade.geometry = g; } else blade = add(g, nickel, key); }
  cut(); add(new RoundedBoxGeometry(10.6, .2, .1, 2, .03).translate(.55, -1.2, .235), black, key, false); { const word = add(new T.PlaneGeometry(2.7, .84), new T.MeshPhysicalMaterial({ color: 0x1b1a17, metalness: 0, roughness: .8, transparent: true, map: words('AI call', 92, 384, 120), polygonOffset: true, polygonOffsetFactor: -2 }), key, false); word.position.set(END + 3.35, -.5, .25); }

  // Six pins, each with the driver over it and the spring that presses both down.
  const helix = new class extends T.Curve { getPoint(t, o = new T.Vector3()) { const e = Math.min(1, Math.max(0, (t - .06) / .88)), a = t * TAU * 8.5; return o.set(.27 * Math.cos(a), e, .27 * Math.sin(a)); } }(), coil = new T.TubeGeometry(helix, 420, .042, 10), driver = turned([[0, 1.3], [.3, 1.3], [.37, 1.22], [.37, .08], [.3, 0], [0, 0]], .02, 64).rotateX(-Math.PI / 2), clean = { lower: 0xd8d9da, upper: 0xa9acae };
  const pins = RIGHT.map((bite, i) => { const long = R - bite, lower = add(turned([[0, long], [.34, long], [.37, long - .04], [.37, .3], [.12, .02], [0, 0]], .015, 64).rotateX(-Math.PI / 2), chrome.clone(), plug), upper = add(driver, chrome.clone(), all), spring = add(coil, ground, all); lower.position.x = upper.position.x = spring.position.x = at(i); upper.material.color.setHex(clean.upper); upper.material.roughness = .24;
    for (const m of [lower, upper, spring]) m.userData = { id: String(i), name: names[i] || '' };
    const mark = add(new T.PlaneGeometry(1.6, .5), new T.MeshPhysicalMaterial({ color: 0xf0ede6, metalness: 0, roughness: .6, transparent: true, map: words(short[i] || i + 1, 104, 400, 125), polygonOffset: true, polygonOffsetFactor: -2 }), all, false); mark.position.set(at(i), TOP + .49, .078); return { long, lower, upper, spring, y: REST }; });

  const calm = matchMedia('(prefers-reduced-motion:reduce)').matches, ride = (i, off) => { let y = REST; for (let d = -.36; d <= .361; d += .04) { const x = at(i) + d - off; if (x < TIP) continue; y = Math.max(y, edge(x) - Math.max(0, Math.abs(d) - .1)); } return y; };
  let off = OUT, turn = 0, shake = 0, state = 'in', now = RIGHT.map(() => true), want = now, next, seated = false;
  const lay = () => { key.position.x = off; plug.rotation.x = turn + Math.sin(shake * 30) * shake * .09; pins.forEach((p, i) => { p.y = ride(i, off); p.lower.position.y = p.y; p.upper.position.y = turn > .03 ? Math.max(R, p.y + p.long) : p.y + p.long; const low = p.upper.position.y + 1.3; p.spring.position.y = low; p.spring.scale.y = TOP - low; }); };
  const colour = () => pins.forEach((p, i) => { const bad = seated && !now[i]; for (const [m, c] of [[p.lower.material, clean.lower], [p.upper.material, clean.upper]]) { m.color.setHex(bad ? 0xf0560c : c); m.metalness = bad ? .55 : 1; } });
  studio.each.push(dt => { const s = Math.min(dt, .04); let moving = true; if (state === 'out') { turn = calm ? 0 : Math.max(0, turn - s * 3.4); if (!turn) { off = calm ? OUT : Math.min(OUT, off + s * (6 + off * 5)); if (off >= OUT) { now = want; bites = RIGHT.map((b, i) => b + (now[i] ? 0 : RISE)); cut(); state = 'in'; } } } else if (state === 'in') { off = calm ? 0 : Math.max(0, off - s * Math.min(17, 1.6 + off * 3.6)); if (!off) { seated = true; colour(); state = 'try'; shake = now.every(Boolean) || calm ? 0 : .5; next?.(); next = null; } } else if (state === 'try') { if (now.every(Boolean)) { turn = calm ? TURN : turn + (TURN - turn) * (1 - Math.exp(-s * 5)); if (TURN - turn < .002) { turn = TURN; state = ''; } } else { shake = Math.max(0, shake - s); if (!shake) state = ''; } } else moving = false; if (moving) lay(); return moving; });
  lay();
  return { all, pins, get held() { return want; },
    // Cuts a new key and tries it. Resolves when it sits in the lock.
    ask(facts) { want = facts.map(Boolean); return new Promise(done => { next?.(); next = done; seated = false; colour(); state = 'out'; studio.wake(); }); } };
}
