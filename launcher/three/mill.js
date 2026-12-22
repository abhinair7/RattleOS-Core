/* A portal mill, about two metres wide, with the parts where a real one has them. One unit is a centimetre, and zero is the
   middle of the table's top. The block is cut by what the engine worked out (engine/src/cut.rs): this file only shows it. */
import { T, stuff, rng, drawn, worn } from './studio.js';
import { at, put, one, block } from './shapes.js';

// A profile may be given in either direction: its area says which side is outside.
const turned = (points, n = 64) => { const area = points.reduce((a, [x, y], i) => { const [u, v] = points[(i + 1) % points.length]; return a + x * v - u * y; }, 0); return new T.LatheGeometry((area < 0 ? [...points].reverse() : points).map(p => new T.Vector2(...p)), n); };
const rod = (r, h, n = 32) => new T.CylinderGeometry(r, r, h, n);
const lying = (r, h, n = 32) => rod(r, h, n).rotateZ(Math.PI / 2);
const ease = t => t < .5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2, some = t => Math.min(1, Math.max(0, t));

export function mill(studio) {
  const root = new T.Group(), named = {}, rand = rng(11), wear = worn(.3, .6, 3), brushed = worn(.25, .55, 5, 40), cast = worn(0, 1, 21);
  const M = {
    paint: stuff({ color: 0xc9cdd0, roughness: .46, bumpMap: cast, bumpScale: .35, clearcoat: .25, clearcoatRoughness: .4 }), dark: stuff({ color: 0x23272b, roughness: .5, bumpMap: cast, bumpScale: .3, clearcoat: .2 }),
    sheet: stuff({ color: 0xdfe2e3, roughness: .42, clearcoat: .35, clearcoatRoughness: .35 }), trim: stuff({ color: 0x1a1d20, roughness: .48 }), steel: stuff({ color: 0xbfc3c7, metalness: 1, roughness: .34, roughnessMap: wear }),
    ground: stuff({ color: 0xd3d6d9, metalness: 1, roughness: .22, roughnessMap: brushed }), black: stuff({ color: 0x141618, metalness: .7, roughness: .5, roughnessMap: wear }), rubber: stuff({ color: 0x0c0d0e, roughness: .85 }),
    brass: stuff({ color: 0xc49a4e, metalness: 1, roughness: .35 }), carbide: stuff({ color: 0x8d8f93, metalness: 1, roughness: .28 }), glass: stuff({ color: 0x9fb0b5, roughness: .05, transparent: true, opacity: .16, clearcoat: 1, depthWrite: false }), pan: stuff({ color: 0x777c80, metalness: 1, roughness: .45, roughnessMap: brushed }),
  };
  const add = (geo, m, group = root, solid = true) => { const x = new T.Mesh(geo, m); x.castShadow = solid; x.receiveShadow = true; group.add(x); return x; };
  const thing = (id, name, group = root) => { const g = new T.Group(); g.userData = { id, name }; group.add(g); named[id] = g; return g; };
  const bolts = (group, places, r = .9, up = 0) => add(one(places.flatMap(([x, y, z, turn]) => { const head = put(turned([[0, 0], [r, 0], [r, r * .9], [r * .9, r], [r * .52, r], [r * .52, r * .4], [0, r * .4]], 24), at(0, 0, 0)); if (turn === 'z') head.rotateX(Math.PI / 2); if (turn === 'x') head.rotateZ(-Math.PI / 2); return [head.translate(x, y + up, z)]; })), M.black, group);
  const plate = (w, d, paint, group, where) => { const m = new T.Mesh(new T.PlaneGeometry(w, d), stuff({ map: drawn(Math.round(w * 24), Math.round(d * 24), paint, true), roughness: .5, transparent: true, polygonOffset: true, polygonOffsetFactor: -2 })); where(m); m.receiveShadow = true; group.add(m); return m; };

  /* Bed and walls: cast, heavy, and shaped so that chips slide into the middle */
  const bed = thing('bed', 'Bed, cast iron');
  add(one([put(block(150, 26, 128, 3, -47), at(0, 0, -8)), put(block(34, 78, 104, 3, 0), at(-70, -4, -12)), put(block(34, 78, 104, 3, 0), at(70, -4, -12))]), M.paint, bed);
  for (const s of [-1, 1]) { const slope = new T.Shape(); slope.moveTo(0, 0); slope.lineTo(17, 0); slope.lineTo(17, 27); slope.closePath(); add(put(new T.ExtrudeGeometry(slope, { depth: 96, bevelEnabled: false }).translate(0, 0, -48), s < 0 ? at(-36, -34.2, -12, Math.PI) : at(36, -34.2, -12)), M.pan, bed); }
  add(one([-1, 1].flatMap(s => [0, 1, 2].map(i => put(block(18, 18, 1, 1, 0), at(s * 70, -18, 40.4)).translate(0, i * 0, 0)).slice(0, 1))), M.dark, bed);
  add(one([-58, 58].flatMap(x => [-60, 44].map(z => put(rod(7, 6), at(x, -63, z))))), M.rubber, bed);

  /* Rails: a hardened profile with bolts every six centimetres, and the carriages that ride on them */
  const profile = (w, h) => { const s = new T.Shape(), a = w / 2; s.moveTo(-a, 0); s.lineTo(a, 0); s.lineTo(a, h * .42); s.lineTo(a * .74, h * .58); s.lineTo(a * .9, h * .8); s.lineTo(a * .9, h); s.lineTo(-a * .9, h); s.lineTo(-a * .9, h * .8); s.lineTo(-a * .74, h * .58); s.lineTo(-a, h * .42); s.closePath(); return s; };
  const rail = long => new T.ExtrudeGeometry(profile(4.5, 4), { depth: long, bevelEnabled: true, bevelSize: .06, bevelThickness: .06, bevelSegments: 1 }).translate(0, 0, -long / 2);
  const holes = (long, step = 6) => Array.from({ length: Math.floor(long / step) }, (_, i) => put(new T.CylinderGeometry(.8, .8, .06, 20), at(0, 4.08, (i + .5) * step - long / 2)));
  for (const s of [-1, 1]) for (const x of [-9, 9]) { add(put(rail(102), at(s * 70 + x, 35, -12)), M.ground, bed); add(one(holes(102).map(g => put(g, at(s * 70 + x, 35, -12)))), M.black, bed); }

  /* The bridge runs front to back on the walls, the slide runs across on the bridge, and the ram goes up and down */
  const bridge = thing('bridge', 'Bridge, moves front to back'), slide = thing('slide', 'Slide, moves left and right', bridge), ram = thing('ram', 'Ram, moves up and down', slide);
  add(one([put(block(176, 34, 26, 2.4, 60), at(0, 0, -31)), put(block(36, 8, 40, 1.6, 42.8), at(-70, 0, -26)), put(block(36, 8, 40, 1.6, 42.8), at(70, 0, -26))]), M.paint, bridge);
  add(one([-1, 1].flatMap(s => [-9, 9].flatMap(x => [-13, 13].map(z => put(block(8, 5, 10, .5, 38), at(s * 70 + x, 0, -26 + z)))))), M.steel, bridge);
  for (const y of [49, 70]) { const r = rail(168).rotateY(Math.PI / 2).rotateX(Math.PI / 2); add(put(r, at(0, y, -18)), M.ground, bridge); add(one(holes(168).map(g => { const q = g.clone().rotateY(Math.PI / 2).rotateX(Math.PI / 2); return put(q, at(0, y, -18)); })), M.black, bridge); }
  add(put(lying(1.6, 168), at(0, 59.5, -16.4)), M.ground, bridge); // Ball screw
  { const g = [], n = 420, p = new T.CatmullRomCurve3(Array.from({ length: n }, (_, i) => new T.Vector3((i / (n - 1) - .5) * 160, 59.5 + Math.cos(i * .75) * 1.62, -16.4 + Math.sin(i * .75) * 1.62))); g.push(new T.TubeGeometry(p, 1700, .22, 5)); add(put(g[0]), M.steel, bridge); }
  add(one([put(block(13, 13, 24, 1.2, 0), at(94, 53, -28))]), M.dark, bridge); // Motor
  add(one([put(block(38, 40, 5, 1.4, 60), at(0, 0, -10.6)), put(block(30, 44, 3, 1, 60), at(0, 0, -7))]), M.dark, slide);
  add(one([49, 70].flatMap(y => [-13, 13].map(x => put(block(10, 8, 5, .5, y), at(x, 0, -14.5))))), M.steel, slide);
  add(one([-9.4, 9.4].map(x => put(block(3, 40, 4.6, .4, 60), at(x, 0, -3.8)))), M.ground, slide);
  bolts(slide, [-15, 15].flatMap(x => [43, 52, 68, 77].map(y => [x, y, -5.5, 'z'])), .8);
  // The ram is drawn with the nose of the spindle at zero, so that moving it is easy.
  add(one([put(block(18, 96, 18, 1.2, 70), at(0, 0, 0))]), M.paint, ram); add(one([put(block(14, 90, 1.2, .3, 70), at(0, 0, 9.3))]), M.sheet, ram);
  add(one([-9.6, 9.6].map(x => put(block(1.6, 88, 3.4, .3, 70), at(x, 0, -3.8)))), M.ground, ram);
  add(put(block(15, 22, 15, 1.4, 128), at(0, 0, 0)), M.dark, ram); add(one(Array.from({ length: 9 }, (_, i) => put(block(15.8, .7, 15.8, .2, 120 + i * 2), at(0, 0, 0)))), M.dark, ram);
  const spindle = thing('spindle', 'Spindle', ram);
  add(turned([[0, 22], [8.6, 22], [8.6, 9], [8.1, 8.2], [8.1, 5.4], [6.9, 4.6], [6.9, 1.1], [6.5, .7], [5.2, .7], [5.2, 0], [3.4, 0], [3.4, 1.4], [0, 1.4]]), M.steel, spindle); add(turned([[8.65, 20], [8.75, 20], [8.75, 11], [8.65, 11]]), M.black, spindle);
  bolts(spindle, Array.from({ length: 8 }, (_, i) => { const a = i / 8 * 6.2832 + .39; return [Math.cos(a) * 6, .55, Math.sin(a) * 6]; }).map(([x, y, z]) => [x, y - .4, z]), .5);
  add(one([-1, 1].map(s => put(new T.TubeGeometry(new T.CatmullRomCurve3([new T.Vector3(s * 8, 12, 3), new T.Vector3(s * 8.8, 5, 3.4), new T.Vector3(s * 7.4, .4, 2.6), new T.Vector3(s * 6.2, -1.6, 2)]), 24, .45, 12)))), M.brass, spindle); // Coolant
  const spin = new T.Group(); spindle.add(spin);
  const holder = thing('tool', 'Tool', spin);
  add(turned([[0, 0], [3.3, 0], [3.3, -.6], [3.15, -.75], [2.8, -.75], [2.8, -1.35], [3.15, -1.35], [3.3, -1.5], [3.3, -2.1], [2.4, -2.3], [2.2, -5.6], [2.05, -6], [0, -6]]), M.steel, holder); add(one([0, 1.571, 3.142, 4.712].map(a => put(block(.7, .75, .5, .1, -1.05), at(3.05 * Math.cos(a), 0, 3.05 * Math.sin(a), -a)))), M.black, holder);
  const HOLD = 6, cutter = new T.Group(); cutter.position.y = -HOLD; holder.add(cutter); let fitted, out = 6;
  function fit(tool) {
    const key = JSON.stringify(tool); if (key === fitted) return; fitted = key; for (const c of [...cutter.children]) { c.geometry.dispose(); cutter.remove(c); }
    const r = tool.wide / 20, long = Math.min(9, Math.max(3.2, tool.wide * .35)), cut = long * .55, n = tool.wide < 7 ? 2 : 3; out = long;
    add(rod(r * .97, long - cut + .2).translate(0, -(long - cut) / 2, 0), M.carbide, cutter);
    // Flutes: a star that twists on its way down
    const s = new T.Shape(), m = 60; for (let i = 0; i <= m; i++) { const a = i / m * 6.2832, k = (a * n / 6.2832) % 1, q = r * (k < .32 ? 1 : 1 - .42 * Math.sin((k - .32) / .68 * Math.PI) ** .8); s[i ? 'lineTo' : 'moveTo'](Math.cos(a) * q, Math.sin(a) * q); }
    const g = new T.ExtrudeGeometry(s, { depth: cut, steps: 40, bevelEnabled: false }), p = g.attributes.position; for (let i = 0; i < p.count; i++) { const z = p.getZ(i), a = z / Math.max(r, .2) * .62, end = tool.ball ? Math.sqrt(Math.max(0, 1 - Math.max(0, 1 - z / r) ** 2)) : 1, x = p.getX(i) * end, y = p.getY(i) * end; p.setXYZ(i, x * Math.cos(a) - y * Math.sin(a), z - long, x * Math.sin(a) + y * Math.cos(a)); } g.computeVertexNormals(); const flute = add(g, M.carbide, cutter); flute.material = M.carbide; flute.scale.set(1, 1, -1); g.computeVertexNormals();
    studio.wake();
  }

  /* Table: a round plate in a cradle that can tilt, and the fixture that holds the block from below */
  const table = thing('table', 'Table, turns and tilts');
  add(one([put(block(82, 9, 40, 2, -11.5), at(0, 0, 0)), put(block(10, 26, 26, 2, -4), at(-38, 0, 0)), put(block(10, 26, 26, 2, -4), at(38, 0, 0))]), M.paint, table); add(one([-1, 1].map(s => put(lying(10, 9), at(s * 47, 0, 0)))), M.steel, table); add(one([-1, 1].map(s => put(lying(12.4, 2.4, 48), at(s * 52, 0, 0)))), M.dark, table);
  bolts(table, [-1, 1].flatMap(s => Array.from({ length: 6 }, (_, i) => [s * 42.4, 7.8 * Math.sin(i * 1.047), 7.8 * Math.cos(i * 1.047), 'x'])), .8);
  add(turned([[0, -7], [24, -7], [24, -5.4], [25, -5], [25, -.2], [24.8, 0], [0, 0]], 128), M.dark, table);
  const top = drawn(1400, 1400, (x, w) => { x.fillStyle = '#b9bdc1'; x.fillRect(0, 0, w, w); const c = w / 2; for (let r = 8; r < c; r += 5) { x.strokeStyle = `rgba(${r % 10 ? '255,255,255' : '40,44,48'},.07)`; x.lineWidth = 2; x.beginPath(); x.arc(c, c, r, 0, 7); x.stroke(); } x.save(); x.translate(c, c); for (let i = 0; i < 8; i++) { x.rotate(Math.PI / 4); const g = x.createLinearGradient(0, -20, 0, 20); g.addColorStop(0, '#0d0f11'); g.addColorStop(.5, '#2a2e31'); g.addColorStop(1, '#0d0f11'); x.fillStyle = g; x.fillRect(120, -20, c, 40); } x.restore(); for (const r of [.13, .97]) { x.strokeStyle = 'rgba(20,22,24,.7)'; x.lineWidth = 3; x.beginPath(); x.arc(c, c, c * r, 0, 7); x.stroke(); } }, true);
  add(new T.CircleGeometry(24.8, 128).rotateX(-Math.PI / 2).translate(0, .02, 0), stuff({ map: top, metalness: .85, roughness: .34 }), table, false);
  const fixture = thing('fixture', 'Fixture, holds the block from below', table), stockAt = new T.Group(); let base = 11, stock = null;

  /* Tools waiting in their magazine */
  const store = thing('magazine', 'Tool magazine'); store.position.set(-49, 62, -46);
  { const disc = add(turned([[0, -1.4], [15, -1.4], [15.6, -.8], [15.6, .8], [15, 1.4], [0, 1.4]], 80), M.dark, store), all = [], tips = []; for (let i = 0; i < 16; i++) { const a = i / 16 * 6.2832, X = Math.cos(a) * 17.6, Z = Math.sin(a) * 17.6, r = .3 + rand() * .8, l = 3 + rand() * 4; all.push(put(turned([[0, 0], [2.1, 0], [2.1, -1.4], [1.5, -1.6], [1.35, -4], [0, -4]], 28), at(X, 0, Z))); tips.push(put(rod(r, l, 20), at(X, -4 - l / 2, Z))); } disc.castShadow = true; add(one(all), M.steel, store); add(one(tips), M.carbide, store); add(put(rod(3.4, 34), at(0, 17, 0)), M.steel, store); }

  /* The cabinet: what a visitor sees first. It lifts away in pieces. */
  const shell = [], piece = (id, name, away, late = 0) => { const g = thing(id, name); shell.push({ g, away: new T.Vector3(...away), late }); return g; };
  const frame = (w, h, holeW, holeH, up, t = 3) => { const s = new T.Shape(); s.moveTo(-w / 2, 0); s.lineTo(w / 2, 0); s.lineTo(w / 2, h); s.lineTo(-w / 2, h); s.closePath(); const q = new T.Path(), r = 3, a = holeW / 2, b = up, c = up + holeH; q.moveTo(-a + r, b); q.lineTo(a - r, b); q.absarc(a - r, b + r, r, -Math.PI / 2, 0); q.lineTo(a, c - r); q.absarc(a - r, c - r, r, 0, Math.PI / 2); q.lineTo(-a + r, c); q.absarc(-a + r, c - r, r, Math.PI / 2, Math.PI); q.lineTo(-a, b + r); q.absarc(-a + r, b + r, r, Math.PI, Math.PI * 1.5); s.holes.push(q); return new T.ExtrudeGeometry(s, { depth: t, bevelEnabled: true, bevelSize: .5, bevelThickness: .5, bevelSegments: 3, curveSegments: 10 }); };
  { const g = piece('front', 'Front', [0, -10, 190], .06); add(put(frame(204, 214, 128, 118, 56), at(0, -66, 62)), M.sheet, g); add(one([put(block(204, 22, 1.4, .4, -55), at(0, 0, 66)), put(block(150, 2.2, 4, .4, -13), at(0, 0, 66.6)), put(block(150, 2.2, 4, .4, 110), at(0, 0, 66.6))]), M.trim, g); add(one([-88, 88].map(x => put(block(10, 1, 1, .2, 128), at(x, 0, 66)))), M.black, g); }
  for (const s of [-1, 1]) { const g = piece(s < 0 ? 'door-left' : 'door-right', 'Door', [s * 62, 0, 0], -.4); add(put(frame(66, 122, 50, 92, 14, 2), at(s * 32.6, -12, 66.4)), M.trim, g); add(put(new T.BoxGeometry(51, 93, .8), at(s * 32.6, 48, 67.4)), M.glass, g, false); add(one([put(rod(1.2, 34), at(s * 6, 48, 72)), put(lying(.8, 3).rotateY(Math.PI / 2), at(s * 6, 34, 70.4)), put(lying(.8, 3).rotateY(Math.PI / 2), at(s * 6, 62, 70.4))]), M.steel, g); }
  for (const s of [-1, 1]) { const g = piece(s < 0 ? 'side-left' : 'side-right', 'Side', [s * 170, 0, -20], .12); add(put(block(3, 214, 142, 1, 41), at(s * 103, 0, -8)), M.sheet, g); add(put(block(1, 60, 70, .3, 40), at(s * 104.8, 0, -8)), M.trim, g); add(one(Array.from({ length: 9 }, (_, i) => put(block(1.6, 1.6, 60, .3, 18 + i * 5.4), at(s * 105.2, 0, -8)))), M.dark, g); }
  { const g = piece('back', 'Back', [0, 0, -190], .16); add(put(block(204, 214, 3, 1, 41), at(0, 0, -80)), M.sheet, g); } { const g = piece('roof', 'Roof', [0, 170, -30], 0); add(put(block(204, 3, 140, 1, 149), at(0, 0, -8)), M.sheet, g); add(one([-1, 1].map(s => put(block(16, 9, 22, 2, 155), at(s * 55, 0, -40)))), M.dark, g); const lamp = turned([[0, 0], [2.4, 0], [2.4, 16], [0, 16]], 32); add(put(lamp, at(82, 151, 40)), M.glass, g, false); }
  // The panel, with what the program is doing right now
  const desk = thing('panel', 'Control panel'), screen = document.createElement('canvas'); screen.width = 1024; screen.height = 768; const glow = new T.CanvasTexture(screen); glow.colorSpace = T.SRGBColorSpace; glow.anisotropy = 16;
  add(one([put(block(44, 62, 6, 2, 44), at(0, 0, 0)), put(block(44, 3, 18, 1, 12), at(0, 0, 8)), put(rod(2.4, 60), at(0, 100, -2)), put(lying(2.4, 24), at(-11, 130, -2))]), M.trim, desk); const face = add(new T.PlaneGeometry(38, 28.5), new T.MeshBasicMaterial({ map: glow, color: 0xb8b8b8 }), desk, false); face.position.set(0, 56, 3.1);
  { const keys = []; for (let i = 0; i < 8; i++) for (let j = 0; j < 4; j++) keys.push(put(block(3.2, 2.4, .8, .3, 34 - j * 3.6), at(-15 + i * 4.3, 0, 3))); add(one(keys), M.dark, desk); add(put(turned([[0, 0], [3, 0], [3, .8], [2.2, 1.2], [2.2, 2.6], [1.6, 3], [0, 3]], 40).rotateX(Math.PI / 2), at(14, 20, 3)), stuff({ color: 0xb3261c, roughness: .4 }), desk); add(put(turned([[0, 0], [4.4, 0], [4.4, .4], [0, .4]], 40).rotateX(Math.PI / 2), at(14, 20, 2.9)), stuff({ color: 0xd9b22c, roughness: .5 }), desk); } desk.position.set(118, 0, 74); desk.rotation.y = -.42;
  function write({ name = '', line = '', tool = '', state = '', bad = false, part = 0 } = {}) {
    const c = screen.getContext('2d'), f = (size, weight = 500) => { c.font = `${weight} ${size}px "Helvetica Neue",Arial,sans-serif`; }; c.fillStyle = '#0c1013'; c.fillRect(0, 0, 1024, 768); c.fillStyle = '#e9edef'; f(54, 600); c.fillText(name.slice(0, 32), 56, 110); c.fillStyle = bad ? '#ff7a68' : '#8be0ae'; f(40); c.fillText(state.slice(0, 44), 56, 176); c.fillStyle = '#20282e'; c.fillRect(56, 230, 912, 10); c.fillStyle = '#9ccbff'; c.fillRect(56, 230, 912 * some(part), 10); c.fillStyle = '#9aa6ad'; f(36); c.fillText(tool.slice(0, 48), 56, 330); c.fillStyle = '#e9edef'; c.font = '44px Menlo,monospace'; line.split('\n').slice(0, 6).forEach((l, i) => { c.fillStyle = i === 2 ? '#e9edef' : '#5b676f'; c.fillText(l.slice(0, 34), 56, 430 + i * 62); }); glow.needsUpdate = true;
  }

  /* The block. Each square of the engine's field is a point here, and four walls close it off. */
  function load(d) {
    for (const g of [stockAt, fixture]) for (const c of [...g.children]) if (c !== stockAt) { c.geometry.dispose(); g.remove(c); }
    const [x0, y0, w, l, high] = d.block.map(v => v / 10), { nx, ny } = d, sx = w / (nx - 1), sz = l / (ny - 1), top = new Float32Array(nx * ny), pos = new Float32Array(nx * ny * 3), nor = new Float32Array(nx * ny * 3), col = new Float32Array(nx * ny * 3), idx = [];
    for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) { const k = j * nx + i; pos[k * 3] = i * sx - w / 2; pos[k * 3 + 2] = l / 2 - j * sz; if (i < nx - 1 && j < ny - 1) idx.push(k, k + 1, k + nx, k + 1, k + nx + 1, k + nx); }
    const g = new T.BufferGeometry(); g.setAttribute('position', new T.BufferAttribute(pos, 3)); g.setAttribute('normal', new T.BufferAttribute(nor, 3)); g.setAttribute('color', new T.BufferAttribute(col, 3)); g.setIndex(idx);
    const metal = stuff({ color: 0xffffff, vertexColors: true, metalness: 1, roughness: .33 }); add(g, metal, stockAt);
    const rim = [...Array.from({ length: nx }, (_, i) => i), ...Array.from({ length: ny }, (_, j) => j * nx + nx - 1), ...Array.from({ length: nx }, (_, i) => (ny - 1) * nx + nx - 1 - i), ...Array.from({ length: ny }, (_, j) => (ny - 1 - j) * nx)], n = rim.length, sp = new Float32Array(n * 2 * 3), sn = new Float32Array(n * 2 * 3), si = []; rim.forEach((k, i) => { const s = i < nx ? [0, 1] : i < nx + ny ? [1, 0] : i < nx * 2 + ny ? [0, -1] : [-1, 0]; for (const q of [0, 1]) { const o = (i * 2 + q) * 3; sp[o] = pos[k * 3]; sp[o + 1] = q ? -high : 0; sp[o + 2] = pos[k * 3 + 2]; sn[o] = s[0]; sn[o + 2] = s[1]; } if (i < n - 1) si.push(i * 2, i * 2 + 1, i * 2 + 2, i * 2 + 2, i * 2 + 1, i * 2 + 3); }); const walls = new T.BufferGeometry(); walls.setAttribute('position', new T.BufferAttribute(sp, 3)); walls.setAttribute('normal', new T.BufferAttribute(sn, 3)); walls.setIndex(si); add(walls, stuff({ color: 0xaeb2b5, metalness: 1, roughness: .42, side: T.DoubleSide }), stockAt);
    base = 12; const bw = Math.max(5, w * .62), bl = Math.max(5, l * .62); stockAt.position.set(0, base + high, 0); add(one([put(block(Math.min(34, w + 8), 2.4, Math.min(34, l + 8), .4, 1.2), at(0, 0, 0)), put(block(bw, base - 2.4, bl, .5, 2.4 + (base - 2.4) / 2), at(0, 0, 0))]), M.ground, fixture); bolts(fixture, [-1, 1].flatMap(a => [-1, 1].map(b => [a * (Math.min(34, w + 8) / 2 - 1.6), 2.4, b * (Math.min(34, l + 8) / 2 - 1.6)])), .9); table.add(stockAt); stockAt.userData = { id: 'block', name: 'Block' };
    stock = { x: x0 + w / 2, y: y0 + l / 2, high, nx, ny, sx, sz, top, pos, nor, col, g, sp, rim, walls, on: -1, frames: d.frames.map(f => ({ ...f, raw: f.cut })), tools: d.tools }; wipe(); go(0);
  }
  const bytes = f => { if (f.raw != null) { const s = atob(f.raw), b = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) b[i] = s.charCodeAt(i); f.cells = new Uint16Array(b.buffer); f.raw = null; } return f.cells; };
  function wipe() { const s = stock; s.top.fill(0); s.on = -1; for (let k = 0; k < s.top.length; k++) s.col.set([.56, .57, .58], k * 3); }
  function lay() {
    const { nx, ny, sx, sz, top, pos, nor, sp, rim, high } = stock; const h2 = (i, j) => top[Math.min(ny - 1, Math.max(0, j)) * nx + Math.min(nx - 1, Math.max(0, i))]; for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) { const k = j * nx + i; let a = (top[k + (i < nx - 1 ? 1 : 0)] - top[k - (i ? 1 : 0)]) / (sx * 2), b = (top[k + (j < ny - 1 ? nx : 0)] - top[k - (j ? nx : 0)]) / (sz * 2);
      // A steep wall runs through squares in steps. Looking a little wider gives the direction that it really has.
      let low = Infinity, up = -Infinity; for (let y = -1; y <= 1; y++) for (let x = -1; x <= 1; x++) { const t = h2(i + x, j + y); if (t < low) low = t; if (t > up) up = t; }
      if (up - low > 4 * sx) { let u = 0, v = 0; for (let y = -3; y <= 3; y++) for (let x = -3; x <= 3; x++) { const t = h2(i + x, j + y) * Math.exp(-(x * x + y * y) / 5); u += x * t; v += y * t; } const steep = (up - low) / (2 * sx), l = Math.hypot(u, v) || 1; a = u / l * steep; b = v / l * steep; }
      const q = 1 / Math.hypot(a, 1, b); pos[k * 3 + 1] = top[k]; nor[k * 3] = -a * q; nor[k * 3 + 1] = q; nor[k * 3 + 2] = b * q; }
    rim.forEach((k, i) => { sp[i * 6 + 1] = Math.max(top[k], -high); }); for (const x of ['position', 'normal', 'color']) stock.g.attributes[x].needsUpdate = true; stock.walls.attributes.position.needsUpdate = true; stock.g.computeBoundingSphere(); stock.walls.computeBoundingSphere();
  }
  // Show the moment t of the run. Going back starts over, which takes a few milliseconds.
  function go(t, still) {
    const s = stock; if (!s) return null; const f = s.frames; let a = 0, b = f.length - 1; while (a < b) { const m = (a + b) >> 1; f[m].t < t ? a = m + 1 : b = m; } const want = t <= 0 ? -1 : f[a].t <= t ? a : a - 1; let changed = false; if (still) return moved(t, f, want);
    if (want < s.on) { wipe(); changed = true; } while (s.on < want) { const c = bytes(f[++s.on]); for (let i = 0; i < c.length; i += 2) { const k = c[i]; s.top[k] = -c[i + 1] / 65535 * s.high; s.col[k * 3] = .8; s.col[k * 3 + 1] = .815; s.col[k * 3 + 2] = .83; } changed ||= c.length > 0; } if (changed || t <= 0) lay(); return moved(t, f, want);
  }
  function moved(t, f, want) {
    const s = stock;
    const from = f[Math.max(0, want)], to = f[Math.min(f.length - 1, want + 1)], k = to.t > from.t ? some((t - from.t) / (to.t - from.t)) : 1, p = from.at.map((v, i) => (v + (to.at[i] - v) * k) / 10); fit(s.tools[to.tool] || { wide: 10 }); reach(p[0] - s.x, p[2], p[1] - s.y); s.now = to; studio.wake(); return to;
  }
  function reach(x, z, y) { bridge.position.z = -y; slide.position.x = x; ram.position.y = base + (stock?.high || 2) + z + HOLD + out; }
  // Lift the spindle away from the part, to show it.
  const park = k => { const f = stock?.now; if (f) reach(f.at[0] / 10 - stock.x, f.at[2] / 10 + 34 * ease(k), f.at[1] / 10 - stock.y + 30 * ease(k)); studio.wake(); };
  // How far the cabinet has opened, from 0 to 1
  let apart = 0, goal = 0; function set(k) { apart = k; for (const p of shell) { const door = p.late < 0, e = ease(some(door ? k / .35 : (k - .3 - p.late) / (.62 - p.late))); p.g.position.copy(p.away).multiplyScalar(e); p.g.visible = door ? k < .97 : e < .995; } for (const s of shell.filter(p => p.late < 0)) if (k > .45) s.g.position.z = ease(some((k - .45) / .5)) * 190; desk.position.x = 118 + ease(some((k - .3) / .6)) * 26; }
  const doors = k => { goal = k; studio.wake(); };
  studio.each.push(dt => { if (Math.abs(goal - apart) > .001) { set(matchMedia('(prefers-reduced-motion:reduce)').matches ? goal : apart + Math.sign(goal - apart) * Math.min(Math.abs(goal - apart), dt / 1.9)); return true; } });
  for (const d of [M.glass]) d.side = T.DoubleSide; reach(0, 26, 0); fit({ wide: 20 }); set(0); write({}); studio.scene.add(root);
  return { root, named, load, go, doors, park, open(k) { goal = k; set(k); }, get apart() { return apart; }, write, fit, get stock() { return stock; }, turn: a => { spin.rotation.y += a; }, get tip() { return ram.getWorldPosition(new T.Vector3()).add(new T.Vector3(0, -HOLD - out, 0)); } };
}
