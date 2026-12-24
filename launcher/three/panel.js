/* A switchboard. Each toggle is one thing an AI may do by itself: up is allowed, down means it asks first. The red button stops every
   AI at once, as the one on a machine does. The larger toggles below it say what may leave this computer at all. */
import { T, stuff, drawn } from './studio.js';
import { RoundedBoxGeometry } from './RoundedBoxGeometry.js';
import { turned, metals, kit, socket, bottom, TAU } from './metal.js';

const W = 3.5, H = 3.3, COLS = 5, TILT = .3;
// Lettering filled into the plate, on up to two lines.
const letters = (text, size, w, h) => drawn(w, h, x => { x.clearRect(0, 0, w, h); x.fillStyle = '#fff'; x.font = `450 ${size}px -apple-system,"Segoe UI",sans-serif`; x.textAlign = 'center'; x.textBaseline = 'top'; const lines = ['']; for (const word of text.split(' ')) { const more = `${lines.at(-1)} ${word}`.trim(); if (x.measureText(more).width > w - 8 && lines.at(-1)) lines.push(word); else lines[lines.length - 1] = more; } lines.slice(0, 2).forEach((l, i) => x.fillText(l, w / 2, 6 + i * size * 1.22)); });
const inked = (light, map) => new T.MeshPhysicalMaterial({ color: light ? 0x0d0d0c : 0xe4e0d8, metalness: 0, roughness: .6, transparent: true, map, polygonOffset: true, polygonOffsetFactor: -2 });
// The button that stops all AI. It is the same one wherever it stands, on the yellow ring that the standard for emergency stops asks for.
export function stopper(all, light, { steel, wear, size = 48 }) {
  const { add } = kit(all), stop = new T.Group(); stop.userData = { id: 'stop', name: 'Stop all AI' }; all.add(stop); const yellow = stuff({ color: 0xd9a514, metalness: 0, roughness: .5, roughnessMap: wear, clearcoat: .3, clearcoatRoughness: .4 }), red = stuff({ color: 0xa8140e, metalness: 0, roughness: .34, clearcoat: .7, clearcoatRoughness: .22 });
  add(turned([[0, .14], [1.95, .14], [2.02, .08], [2.02, 0]], .03), yellow, stop); add(turned([[.8, .72], [1.18, .72], [1.3, .6], [1.36, .14]], .05), steel, stop); const head = new T.Group(); stop.add(head); add(turned([[0, 1.86], [.7, 1.84], [1.28, 1.66], [1.46, 1.42], [1.44, 1.2], [1.2, 1.08], [.72, 1.04], [.7, .3]], .08), red, head); add(turned([[0, 1.875], [.2, 1.875], [.22, 1.85]], .01, 48), stuff({ color: 0xf2efe8, roughness: .5 }), head, false);
  add(new T.PlaneGeometry(3.9, 1.2), inked(light, letters('Stop all AI', size, 512, 158)), stop, false).position.set(0, -2.95, .012); const calm = matchMedia('(prefers-reduced-motion:reduce)').matches; let press = 0, pressed = 0;
  return { group: stop, on(yes) { pressed = yes ? 1 : 0; red.emissive.setHex(yes ? 0x5a0a04 : 0); }, move(dt) { if (Math.abs(pressed - press) <= .001) return false; press = calm ? pressed : press + (pressed - press) * (1 - Math.exp(-Math.min(dt, .04) * 22)); head.position.z = -press * .42; head.rotation.z = -press * .5; return true; } };
}
export function panel(studio, groups, out) {
  const all = new T.Group(), light = !studio.dark, { ground, chrome, steel, dark, black, hollow, wear } = metals(light), { add, many } = kit(all); studio.scene.add(all); all.rotation.x = -TILT; studio.floor.visible = false;
  const rows = groups.map(g => Math.ceil(g.items.length / COLS)), high = rows.reduce((a, b) => a + b) * H + groups.length * 1.15 + 1.35, wide = COLS * W + 6.6, ink = map => inked(light, map);
  const plate = stuff({ color: light ? 0xb9bab9 : 0x2b2b2b, metalness: .75, roughness: .5, roughnessMap: wear, bumpMap: wear, bumpScale: .15 }), brushed = ground.clone(); brushed.color.setHex(0x8b8d8f);
  add(new RoundedBoxGeometry(wide, high, .5, 4, .14).translate(0, 0, -.25), plate); add(new RoundedBoxGeometry(wide + .7, high + .7, .5, 4, .2).translate(0, 0, -.62), black);
  { const list = [-1, 1].flatMap(x => [-1, 1].map(y => new T.Matrix4().makeScale(1.05, 1.05, 1.05).setPosition(x * (wide / 2 - .55), y * (high / 2 - .55), 0))); many(socket(), black, list); many(bottom(), hollow, list); }
  const nut = turned([[.46, .3], [.72, .3], [.78, .24], [.78, 0]], .02, 6), sleeve = turned([[.28, .62], [.4, .62], [.46, .56], [.46, .1]], .02, 48), bat = turned([[0, 2.05], [.16, 2.0], [.27, 1.82], [.29, 1.6], [.17, .3], [.17, 0]], .03, 48), washer = turned([[.4, .1], [1.02, .1], [1.08, .06], [1.08, 0]], .02, 64), lens = new T.SphereGeometry(.17, 32, 16, 0, TAU, 0, Math.PI / 2).rotateX(Math.PI / 2), rim = turned([[.17, .09], [.25, .09], [.29, .04], [.29, 0]], .02, 40);
  const left = -wide / 2 + .9, switches = new Map(); let y = high / 2 - .55;
  function heading(words, x, at, w) { const px = Math.round(w * 80), text = add(new T.PlaneGeometry(w, .82), ink(drawn(px, 64, c => { c.clearRect(0, 0, px, 64); c.fillStyle = '#fff'; c.font = '500 40px -apple-system,"Segoe UI",sans-serif'; c.textBaseline = 'middle'; c.fillText(words, 14, 34); })), all, false); text.position.set(x + w / 2, at - .42, .012); add(new T.PlaneGeometry(w - .3, .025), ink(null), all, false).position.set(x + w / 2, at - .92, .012); }
  function toggle(item, x, at, turn, size = 1) {
    const box = new T.Group(); box.position.set(x, at, 0); box.scale.setScalar(size); box.userData = { id: item.id, name: item.about }; all.add(box); add(washer, brushed, box); add(nut, chrome, box).rotation.z = turn; add(sleeve, steel, box); const arm = new T.Group(); arm.position.z = .42; box.add(arm); add(bat, chrome, arm);
    add(rim, steel, box).position.set(1.24, .62, 0); const lamp = add(lens, stuff({ color: 0x151412, roughness: .2, clearcoat: 1 }), box, false); lamp.position.set(1.24, .62, .02); const text = add(new T.PlaneGeometry(3.3, .98), ink(letters(item.label, 44, 512, 152)), box, false); text.position.set(0, -1.62, .012); add(new T.PlaneGeometry(W * .96, H * .9), new T.MeshBasicMaterial({ visible: false }), box, false).position.set(0, -.5, .02); switches.set(item.id, { arm, lamp, now: -1, want: -1 });
  }
  for (const g of groups) { heading(g.title, left, y, COLS * W); y -= 1.15; g.items.forEach((item, i) => toggle(item, left + W * (i % COLS + .5), y - H * Math.floor(i / COLS) - 1.42, .2 + i * .37)); y -= Math.ceil(g.items.length / COLS) * H; }
  const beside = wide / 2 - 2.75; heading(out.title, beside - 2.3, 2.7, 4.6); out.items.forEach((item, i) => toggle(item, beside, -.4 - i * 4.75, .5 + i * .37, 1.32));
  const stop = stopper(all, light, { steel, wear }); stop.group.position.set(beside, 8.1, 0);
  const calm = matchMedia('(prefers-reduced-motion:reduce)').matches;
  studio.each.push(dt => { let moving = stop.move(dt); const s = Math.min(dt, .04); for (const w of switches.values()) if (Math.abs(w.want - w.now) > .001) { w.now = calm ? w.want : w.now + Math.sign(w.want - w.now) * Math.min(Math.abs(w.want - w.now), s * 16); w.arm.rotation.x = -w.now * .42; moving = true; } return moving; });
  for (const w of switches.values()) w.arm.rotation.x = -w.now * .42;
  return { all, wide, high,
    set(id, on, live = true) { const w = switches.get(id); if (!w) return; w.want = on ? 1 : -1; const lit = on && live; w.lamp.material.emissive.setHex(lit ? 0xffe3b8 : 0); w.lamp.material.emissiveIntensity = lit ? 1.4 : 0; studio.wake(); },
    stop(on) { stop.on(on); studio.wake(); } };
}
