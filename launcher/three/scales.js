/* A beam balance for two versions of a prompt. Each case that only one of them got right is a weight on its pan, so what both got right
   weighs nothing. The needle shows the difference on a plate whose shaded middle is what chance does by itself: only a needle that has left
   it says that one version is better. */
import { T, stuff, drawn } from './studio.js';
import { RoundedBoxGeometry } from './RoundedBoxGeometry.js';
import { turned, metals, kit, TAU } from './metal.js';

const ARM = 6, HIGH = 11.4, DROP = 6.3, PAN = 2.35, CHANCE = 5 * Math.PI / 180, MOST = 11.5 * Math.PI / 180, FONT = '-apple-system,"Segoe UI",sans-serif', calm = matchMedia('(prefers-reduced-motion:reduce)').matches;

export function scales(studio) {
  const light = !studio.dark, all = new T.Group(), { chrome, steel, brass, black, wear, brushed } = metals(light), { add } = kit(all), upright = (list, r, more) => turned(list, r, more).rotateX(-Math.PI / 2); studio.scene.add(all);
  const print = (w, h, paint, color, scale = 160) => { const map = drawn(Math.round(w * scale), Math.round(h * scale), (x, a, b) => { x.clearRect(0, 0, a, b); x.translate(a / 2, b / 2); x.scale(scale, scale); x.fillStyle = x.strokeStyle = '#fff'; x.textAlign = 'center'; x.textBaseline = 'middle'; paint(x); }); return new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshPhysicalMaterial({ color, roughness: .6, transparent: true, depthWrite: false, map })); };
  const letters = (x, text, size, y = 0) => { x.save(); x.scale(.01, .01); x.font = `450 ${size * 100}px ${FONT}`; x.fillText(text, 0, y * 100); x.restore(); };

  // The foot: a slab of dark stone on brass screws, one of which can level it.
  const stone = stuff({ color: light ? 0x2b2c2b : 0x161716, metalness: .1, roughness: .32, roughnessMap: wear, clearcoat: .5, clearcoatRoughness: .25 }); add(new RoundedBoxGeometry(15.4, .95, 5.4, 5, .1), stone).position.y = .95;
  for (const [x, z] of [[-6.9, 1.9], [6.9, 1.9], [0, -1.9]]) { add(upright([[0, 0], [.46, 0], [.46, .14], [.2, .18], [.2, .5]], .03, 64), brass).position.set(x, 0, z); }
  // The column, turned from one bar.
  add(upright([[0, 1.42], [1.5, 1.42], [1.5, 1.62], [1.06, 1.78], [.62, 2.0], [.5, 2.5], [.4, 3.1], [.36, 9.6], [.5, 9.8], [.5, 10.05], [.34, 10.2], [.34, 10.9], [0, 10.9]], .05, 96), brass);

  // The beam with its cut-outs, the needle that is fixed to it, and the screws that bring it level when it is empty.
  const beam = new T.Group(); beam.position.set(0, HIGH, 0); all.add(beam); { const s = new T.Shape(); s.moveTo(-ARM - .3, .16); s.quadraticCurveTo(-ARM * .5, .3, -.7, .92); s.quadraticCurveTo(0, 1.12, .7, .92); s.quadraticCurveTo(ARM * .5, .3, ARM + .3, .16); s.lineTo(ARM + .3, -.2); s.quadraticCurveTo(ARM * .5, -.26, .7, -.5); s.quadraticCurveTo(0, -.66, -.7, -.5); s.quadraticCurveTo(-ARM * .5, -.26, -ARM - .3, -.2); s.closePath();
    for (const k of [-1, 1]) for (const [a, b, h0, h1] of [[1.25, 2.6, .5, .3], [2.95, 4.2, .24, .12]]) { const p = new T.Path(), low = -.2; p.moveTo(k * a, h0); p.lineTo(k * b, h1); p.lineTo(k * b, low + .1); p.lineTo(k * a, low); p.closePath(); s.holes.push(p); }
    const g = new T.ExtrudeGeometry(s, { depth: .3, bevelEnabled: true, bevelSize: .04, bevelThickness: .04, bevelSegments: 3, curveSegments: 48 }).translate(0, 0, -.15 + .72); add(g, brass, beam);
    add(turned([[0, .3], [.3, .3], [.34, .24], [.34, -.62]], .03, 64).translate(0, 0, .95), steel, beam); add(turned([[0, .06], [.5, .06], [.5, 0]], .02, 64).translate(0, 0, .92), steel, beam);
    for (const k of [-1, 1]) { add(new T.CylinderGeometry(.06, .06, .9, 24).rotateZ(Math.PI / 2), steel, beam).position.set(k * (ARM + .72), 0, .72); add(turned([[0, .12], [.24, .12], [.24, -.12], [0, -.12]], .03, 48).rotateY(Math.PI / 2), brass, beam).position.set(k * (ARM + .8), 0, .72); add(new T.CylinderGeometry(.08, .08, .8, 24).rotateX(Math.PI / 2), steel, beam).position.set(k * ARM, 0, .72); }
    const needle = new T.Shape(); needle.moveTo(-.1, -.4); needle.lineTo(.1, -.4); needle.lineTo(.03, -7.7); needle.lineTo(0, -7.95); needle.lineTo(-.03, -7.7); needle.closePath(); add(new T.ExtrudeGeometry(needle, { depth: .05, bevelEnabled: false }), black, beam).position.z = 1.06; }
  // The fork that carries the beam.
  for (const z of [.36, 1.02]) add(new RoundedBoxGeometry(.46, .95, .14, 3, .04), steel).position.set(0, HIGH - .38, z + (z > 1 ? .02 : -.02)); add(new RoundedBoxGeometry(.5, .2, 1.0, 3, .05), steel).position.set(0, 10.62, .62);

  // The plate behind the needle's tip.
  { const R = 7.9, half = 2.5, y0 = HIGH - R, plate = new T.Group(); plate.position.set(0, y0, .98); all.add(plate); add(new RoundedBoxGeometry(half * 2, 1.7, .1, 4, .05), stuff({ color: 0xe9e5da, roughness: .55, metalness: 0, clearcoat: .2 }), plate).position.set(0, -.24, -.05); add(new RoundedBoxGeometry(.4, .3, .7, 3, .05), steel, plate).position.set(0, -.2, -.42);
    const marks = print(half * 2, 1.7, x => { const at = a => [R * Math.sin(a), R * (Math.cos(a) - 1)], ray = (a, from, to, w) => { const s = Math.sin(a), c = Math.cos(a); x.lineWidth = w; x.beginPath(); x.moveTo((R + from) * s, (R + from) * c - R - .24); x.lineTo((R + to) * s, (R + to) * c - R - .24); x.stroke(); };
      x.globalAlpha = .2; x.beginPath(); x.arc(0, -R - .24, R + .34, Math.PI / 2 - CHANCE, Math.PI / 2 + CHANCE); x.arc(0, -R - .24, R - .16, Math.PI / 2 + CHANCE, Math.PI / 2 - CHANCE, true); x.closePath(); x.fill(); x.globalAlpha = 1;
      for (let i = -16; i <= 16; i++) ray(i * CHANCE / 5, .02, i % 5 ? .16 : .34, i % 5 ? .022 : .036); letters(x, 'Chance', .36, .42); }, 0x141413, 220); marks.position.set(0, -.24, .012); plate.add(marks); }

  // The pans hang straight down, whatever the beam does.
  const pans = [-1, 1].map((k, i) => { const g = new T.Group(); g.userData = { id: `pan ${i}`, name: '' }; all.add(g); add(upright([[0, .1], [1.2, .12], [1.9, .3], [PAN, .62], [PAN + .08, .62], [PAN + .08, .54], [1.96, .2], [1.2, .02], [0, 0]], .025, 128), brass, g).position.y = -DROP;
    add(new T.TorusGeometry(.2, .035, 12, 40), steel, g).position.y = -.22; add(new T.SphereGeometry(.1, 24, 16), steel, g).position.y = -.5; const from = new T.Vector3(0, -.5, 0);
    for (let j = 0; j < 3; j++) { const a = Math.PI / 2 + j * TAU / 3, to = new T.Vector3((PAN + .02) * Math.cos(a), -DROP + .6, (PAN + .02) * Math.sin(a)), d = to.clone().sub(from), rod = add(new T.CylinderGeometry(.022, .022, d.length(), 10), steel, g); rod.position.copy(from).addScaledVector(d, .5); rod.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), d.normalize()); add(new T.SphereGeometry(.06, 16, 12), steel, g).position.copy(to); }
    const load = new T.Group(); load.position.y = -DROP + .1; g.add(load); return { g, load, k, swing: 0, speed: 0 }; });
  const names = new T.Group(); all.add(names); let called = '';

  // One weight: a cylinder with a neck and a knob, as weights have had for three hundred years.
  const piece = upright([[0, 0], [1, 0], [1, 1.35], [.92, 1.45], [.36, 1.5], [.28, 1.68], [.42, 1.92], [.34, 2.12], [0, 2.18]], .06, 48), places = (n, r) => { const out = [], step = r * 2.12; for (let q = -9; q <= 9; q++) for (let s = -9; s <= 9; s++) out.push([(q + s / 2) * step, s * step * .866]); return out.sort((a, b) => Math.hypot(...a) - Math.hypot(...b) || a[0] - b[0]).slice(0, n); };
  // How high the pan has risen this far from its middle, so that no weight goes through it.
  const bowl = d => d < 1.2 ? .02 : d < 1.9 ? .02 + (d - 1.2) / .7 * .18 : .2 + (d - 1.9) / .45 * .32;
  const MANY = 37, size = n => n <= 7 ? .6 : n <= 19 ? .42 : .3, nickel = stuff({ color: light ? 0xa9adb0 : 0xd5d7d8, metalness: 1, roughness: .22, roughnessMap: wear });
  let aim = 0, angle = 0, speed = 0, falling = [], put = 0, of = 0, before = '';
  const hang = () => { beam.rotation.z = -angle; for (const p of pans) { p.g.position.set(p.k * ARM * Math.cos(angle), HIGH - p.k * ARM * Math.sin(angle), .72); p.g.rotation.z = p.swing; } }; hang();
  studio.each.push(dt => {
    let moving = false; const s = Math.min(dt, .04);
    for (const f of falling) { if (f.t >= 1) continue; f.wait -= s; moving = true; if (f.wait > 0) continue; f.m.visible = true; f.t = Math.min(1, f.t + s / .32); f.m.position.y = f.low + 2.2 * (1 - f.t * f.t); if (f.t === 1) { put++; speed += f.k * .02; } }
    const want = of ? aim * put / of : aim;
    if (Math.abs(want - angle) > .0002 || Math.abs(speed) > .0004) { if (calm) { angle = want; speed = 0; } else for (let left = s; left > 0; left -= .004) { const q = Math.min(left, .004), pull = (want - angle) * 13 - speed * 1.9; speed += pull * q; angle += speed * q; for (const p of pans) { p.speed += (-p.swing * 9 - p.speed * 1.5 - pull * .32) * q; p.swing += p.speed * q; } } moving = true; }
    else for (const p of pans) if (Math.abs(p.swing) > .0004 || Math.abs(p.speed) > .001) { p.speed += (-p.swing * 9 - p.speed * 2.4) * s; p.swing += p.speed * s; moving = true; }
    if (moving) hang(); return moving;
  });
  return {
    all,
    /* `sides` are two of { name, cases: [{ id, name }] }. `lean` runs from -1 to 1, and `sure` says whether that is more than chance. */
    weigh(sides, lean, sure) {
      const key = JSON.stringify([sides, lean, sure]); if (key === before) return; before = key;
      const said = sides.map(s => s.name).join('\n'); if (said !== called) { called = said; for (const m of [...names.children]) { m.material.map.dispose(); m.material.dispose(); m.geometry.dispose(); names.remove(m); } sides.forEach((s, i) => { const text = print(6.6, .6, x => { let t = s.name; x.font = `450 42px ${FONT}`; while (t.length > 4 && x.measureText(t).width > 620) t = `${t.replace(/…$/, '').slice(0, -1)}…`; letters(x, t, .42); }, 0xe9e5da); text.position.set(i ? 4.1 : -4.1, .95, 2.712); names.add(text); }); }
      falling = []; put = 0; for (const p of pans) for (const m of [...p.load.children]) p.load.remove(m);
      sides.forEach((s, i) => { const p = pans[i], n = Math.min(MANY, s.cases.length), r = size(n); p.g.userData.name = s.cases.length ? '' : s.name; places(n, r).forEach(([x, z], j) => { const c = s.cases[j], m = add(piece, nickel, p.load); m.scale.setScalar(r); m.position.set(x, 2.2, z); m.rotation.y = j * 2.4; m.visible = false; m.userData = { id: `case ${c.id}`, name: c.name }; falling.push({ m, t: 0, low: bowl(Math.hypot(x, z) + r), k: p.k, wait: .35 + j * Math.min(.12, 1.1 / n) }); }); });
      of = falling.length; if (calm) { for (const f of falling) { f.m.visible = true; f.m.position.y = f.low; f.t = 1; } put = of; }
      // What isn't sure stays inside the shaded part, and what is sure stands clear of it.
      const a = Math.min(MOST, Math.abs(lean) * MOST); aim = Math.sign(lean) * (sure ? Math.max(CHANCE * 1.22, a) : Math.min(CHANCE * .84, a)); studio.wake();
    },
  };
}
