/* A drawer of index cards. Every document is a card, each kind has its stretch between two guides, and the plate that holds the cards
   together stands where they end, so a look says how much there is and of what. A search lifts the cards that match, the best one highest.
   The hand that moves along the cards lifts the one under it, as in a real drawer. */
import { T, stuff, drawn, rng } from './studio.js';
import { RoundedBoxGeometry } from './RoundedBoxGeometry.js';
import { metals, kit, TAU } from './metal.js';

const W = 12.7, H = 7.6, THICK = .045, FRONT = 16.6, BACK = -16.2, MOST = 150, RISERS = 7, LEAN = -.17, SERIF = '"New York","Iowan Old Style",Palatino,"Palatino Linotype",Georgia,serif', SANS = '-apple-system,"Segoe UI",sans-serif';

// A sheet of card with round corners. Its picture lies on both sides.
function sheet(w, h, r, thick = THICK) {
  const s = new T.Shape(), x = w / 2; s.moveTo(-x + r, 0); s.lineTo(x - r, 0); s.absarc(x - r, r, r, -Math.PI / 2, 0, false); s.lineTo(x, h - r); s.absarc(x - r, h - r, r, 0, Math.PI / 2, false); s.lineTo(-x + r, h); s.absarc(-x + r, h - r, r, Math.PI / 2, Math.PI, false); s.lineTo(-x, r); s.absarc(-x + r, r, r, Math.PI, Math.PI * 1.5, false);
  return laid(new T.ExtrudeGeometry(s, { depth: thick, bevelEnabled: false, curveSegments: 6 }), w, h);
}
function laid(g, w, h) { const p = g.attributes.position, uv = g.attributes.uv; for (let i = 0; i < p.count; i++) uv.setXY(i, p.getX(i) / w + .5, p.getY(i) / h); return g; }
// A guide has a tab that stands above the cards.
function guide(at, wide, high) {
  const s = new T.Shape(), x = W / 2, r = .28, a = at - wide / 2, b = at + wide / 2; s.moveTo(-x, 0); s.lineTo(x, 0); s.lineTo(x, H - r); s.absarc(x - r, H - r, r, 0, Math.PI / 2, false);
  if (b + .3 < x - r) s.lineTo(b + .3, H); s.bezierCurveTo(b + .1, H, b + .1, H + high, b - .15, H + high); s.lineTo(a + .15, H + high); s.bezierCurveTo(a - .1, H + high, a - .1, H, a - .3, H); if (a - .3 > -x + r) s.lineTo(-x + r, H); s.absarc(-x + r, H - r, r, Math.PI / 2, Math.PI, false); s.lineTo(-x, 0);
  return laid(new T.ExtrudeGeometry(s, { depth: THICK * 1.3, bevelEnabled: false, curveSegments: 10 }), W, H + high);
}

export function drawer(studio) {
  const all = new T.Group(), light = !studio.dark, { chrome, wear, steel } = metals(light), { add } = kit(all), r = rng(23); studio.scene.add(all); studio.floor.visible = true;
  const enamel = stuff({ color: light ? 0x8e988c : 0x69746a, metalness: 0, roughness: .5, clearcoat: .35, clearcoatRoughness: .4, bumpMap: wear, bumpScale: .35, roughnessMap: wear });

  // The tray: folded sheet steel with a rolled edge, and a front with a label and a pull.
  const LONG = FRONT - BACK + 1.6, MID = (FRONT + BACK) / 2, SIDE = 5.1, X = W / 2 + .42;
  add(new RoundedBoxGeometry(2 * X + .3, .2, LONG, 3, .08), enamel).position.set(0, .1, MID);
  for (const s of [-1, 1]) { add(new RoundedBoxGeometry(.18, SIDE, LONG, 3, .07), enamel).position.set(s * X, SIDE / 2, MID); add(new T.CylinderGeometry(.17, .17, LONG - .1, 20).rotateX(Math.PI / 2), enamel).position.set(s * X, SIDE, MID); }
  add(new RoundedBoxGeometry(2 * X + .3, SIDE + .6, .2, 3, .08), enamel).position.set(0, SIDE / 2 + .3, BACK - .75);
  const face = FRONT + .95; add(new RoundedBoxGeometry(2 * X + 1.1, 8.5, .62, 5, .2), enamel).position.set(0, 4.2, face);
  { // The label holder: a frame of chrome around a strip of paper.
    const w = 7.4, h = 2.5, f = .3, s = new T.Shape(), hole = new T.Path(), box = (p, a, b, q) => { p.moveTo(-a + q, -b); p.lineTo(a - q, -b); p.absarc(a - q, -b + q, q, -Math.PI / 2, 0, false); p.lineTo(a, b - q); p.absarc(a - q, b - q, q, 0, Math.PI / 2, false); p.lineTo(-a + q, b); p.absarc(-a + q, b - q, q, Math.PI / 2, Math.PI, false); p.lineTo(-a, -b + q); p.absarc(-a + q, -b + q, q, Math.PI, Math.PI * 1.5, false); };
    box(s, w / 2 + f, h / 2 + f, .3); box(hole, w / 2, h / 2, .1); s.holes.push(hole); add(new T.ExtrudeGeometry(s, { depth: .1, bevelEnabled: true, bevelSize: .06, bevelThickness: .06, bevelSegments: 4, curveSegments: 12 }), chrome).position.set(0, 5.55, face + .37);
    for (const k of [-1, 1]) { const o = add(new T.SphereGeometry(.15, 24, 12, 0, TAU, 0, Math.PI / 2).rotateX(Math.PI / 2), chrome); o.scale.z = .5; o.position.set(k * (w / 2 + .16), 5.55, face + .51); }
  }
  const label = add(new T.PlaneGeometry(7.5, 2.6), stuff({ color: 0xffffff, roughness: .92, metalness: 0 }), all, false); label.position.set(0, 5.55, face + .345);
  { const cup = add(new T.SphereGeometry(1, 48, 24, 0, Math.PI, 0, Math.PI / 2), Object.assign(chrome.clone(), { side: T.DoubleSide })); cup.scale.set(2.35, 1.25, 1.25); cup.position.set(0, 1.75, face + .34); add(new RoundedBoxGeometry(5.3, .16, .3, 3, .07), chrome).position.set(0, 1.74, face + .4); for (const k of [-1, 1]) { const ear = add(new T.CylinderGeometry(.36, .36, .1, 32).rotateX(Math.PI / 2), chrome); ear.position.set(k * 2.42, 1.92, face + .36); } }

  // The paper: ruled as index cards are, with the first line in red.
  const paper = (x, w, h) => { x.fillStyle = '#f6f1e6'; x.fillRect(0, 0, w, h); const q = rng(5); for (let i = 0; i < 5200; i++) { x.fillStyle = `rgba(${q() < .5 ? '120,100,70' : '255,255,255'},${.02 + q() * .05})`; x.fillRect(q() * w, q() * h, 1 + q() * 3, 1); } };
  const rule = (x, w, h) => { const cm = h / H; x.fillStyle = 'rgba(186,84,74,.75)'; x.fillRect(0, 2.05 * cm, w, .035 * cm); x.fillStyle = 'rgba(94,132,166,.55)'; for (let y = 2.75; y < H - .3; y += .7) x.fillRect(0, y * cm, w, .025 * cm); };
  const plain = drawn(1016, 608, (x, w, h) => { paper(x, w, h); rule(x, w, h); }, true), card = more => stuff({ color: 0xffffff, metalness: 0, roughness: .93, specularIntensity: .3, ...more });
  const cards = new T.InstancedMesh(sheet(W, H, .28), card({ map: plain }), MOST); cards.castShadow = cards.receiveShadow = true; cards.frustumCulled = false; cards.userData = { id: 'cards', name: '' }; all.add(cards);
  { const c = new T.Color(); for (let i = 0; i < MOST; i++) { const v = .93 + r() * .07; cards.setColorAt(i, c.setRGB(v, v * (.985 + r() * .015), v * (.95 + r() * .04))); } }
  const lay = Array.from({ length: MOST }, () => ({ x: (r() - .5) * .3, lean: (r() - .5) * .045, up: (r() - .5) * .1, z: FRONT, y: 0, go: FRONT, rise: 0, vz: 0, vy: 0 }));
  // The plate behind the cards, on its runner.
  const plate = new T.Group(); all.add(plate); add(new RoundedBoxGeometry(W + .1, 6.4, .2, 3, .08).translate(0, 3.2, 0), enamel, plate).rotation.x = LEAN; { const knob = add(new T.CylinderGeometry(.42, .42, .5, 40).rotateX(Math.PI / 2), steel, plate); knob.position.set(0, 4.9, -1.05); } plate.position.z = FRONT - 3; const back = { z: FRONT - 3, go: FRONT - 3, v: 0 };

  // Cards that somebody looks for have their name on them.
  const risers = Array.from({ length: RISERS }, () => { const c = document.createElement('canvas'); c.width = 1016; c.height = 608; const map = new T.CanvasTexture(c); map.colorSpace = T.SRGBColorSpace; map.anisotropy = 16; const m = add(sheet(W, H, .28), card({ map })); m.visible = false; m.userData = { id: 'hit', name: '' }; return { m, c, map, slot: -1, text: '' }; });
  function write(o, { title, note, picture }) {
    const text = title + '\n' + note + (picture ? '\n+' : ''); if (o.text === text) return; o.text = text; const x = o.c.getContext('2d'), w = o.c.width, h = o.c.height, cm = h / H; x.setTransform(1, 0, 0, 1, 0, 0); paper(x, w, h); rule(x, w, h);
    const fit = (words, size, font, room, y, ink) => { x.font = font.replace('$', String(size * cm)); x.fillStyle = ink; let t = words; if (x.measureText(t).width > room) { while (t.length > 1 && x.measureText(t + '…').width > room) t = t.slice(0, -1).trimEnd(); t += '…'; } x.fillText(t, .55 * cm, y * cm); };
    x.textBaseline = 'alphabetic'; const room = w - (picture ? 5.6 : 1.1) * cm; fit(title, .98, `500 $px ${SERIF}`, room, 1.18, '#1b1a17'); fit(note, .56, `400 $px ${SANS}`, room, 1.86, '#55524a');
    if (picture) { const pw = 4.1 * cm, ph = 2.75 * cm, k = Math.max(pw / picture.width, ph / picture.height), sw = pw / k, sh = ph / k; x.fillStyle = '#fff'; x.fillRect(w - 4.6 * cm, .3 * cm, pw + .24 * cm, ph + .24 * cm); x.drawImage(picture, (picture.width - sw) / 2, (picture.height - sh) / 2, sw, sh, w - 4.48 * cm, .42 * cm, pw, ph); }
    o.map.needsUpdate = true;
  }

  // Guides between the kinds.
  let guides = [], groups = [], many = 0, slots = 0, found = [], under = -1;
  function divide(list) {
    const same = JSON.stringify(list); if (divide.last === same) return; divide.last = same; for (const g of guides) { all.remove(g.m); g.m.geometry.dispose(); g.m.material.map.dispose(); g.m.material.dispose(); }
    groups = list.filter(g => g.count); many = groups.reduce((n, g) => n + g.count, 0); slots = Math.min(MOST, many); let from = 0;
    guides = groups.map((g, i) => {
      const high = 1.15, wide = 3.6, at = -W / 2 + wide / 2 + .5 + (W - wide - 1) * (groups.length > 1 ? i / Math.max(3, groups.length - 1) : 0), tall = H + high;
      const map = drawn(1016, Math.round(1016 * tall / W), (x, w, h) => { const cm = w / W; x.fillStyle = '#d8c394'; x.fillRect(0, 0, w, h); const q = rng(8); for (let k = 0; k < 6000; k++) { x.fillStyle = `rgba(${q() < .5 ? '110,84,40' : '255,246,220'},${.03 + q() * .07})`; x.fillRect(q() * w, q() * h, 1 + q() * 4, 1); } x.fillStyle = '#2a251a'; x.textAlign = 'center'; x.font = `500 ${.66 * cm}px ${SANS}`; x.fillText(g.name, (at + W / 2) * cm, .8 * cm); }, true);
      const m = add(guide(at, wide, high), card({ map })), o = { m, first: Math.round(from / many * slots), z: FRONT, go: FRONT, v: 0 }; m.userData = { id: 'kind ' + g.id, name: `${g.count.toLocaleString('en-US')} ${g.count === 1 ? g.one : g.name.toLowerCase()}` }; from += g.count; return o;
    });
  }
  const slotOf = at => Math.min(slots - 1, Math.floor(at / Math.max(1, many) * slots));

  // Where everything stands. A card that was found opens the row behind it, so that its name can be read.
  function arrange() {
    const lifted = new Map(found.map((f, i) => [f.slot, i])), OPEN = 1.85, room = FRONT - BACK - .6 - lifted.size * OPEN - guides.length * .35, step = Math.min(.8, room / Math.max(1, slots)); let z = FRONT;
    for (let i = 0; i < MOST; i++) {
      const c = lay[i]; for (const g of guides) if (g.first === i && i < slots) { g.go = z; z -= .35; }
      if (i >= slots) { c.go = z; c.rise = -H - 1; continue; } c.go = z; const k = lifted.get(i); c.rise = k == null ? i === under ? 1.15 : 0 : 4 - Math.min(k, 5) * .22; z -= step + (k == null ? 0 : OPEN);
    }
    back.go = z - .5; studio.wake();
  }
  const M = new T.Matrix4(), Q = new T.Quaternion(), E = new T.Euler(), P = new T.Vector3(), ONE = new T.Vector3(1, 1, 1), NONE = new T.Vector3(1e-4, 1e-4, 1e-4);
  const calm = matchMedia('(prefers-reduced-motion:reduce)').matches;
  // A spring without overshoot, which is how a card moves that is pushed by a finger.
  const pull = (o, key, goal, v, dt, stiff) => { if (calm) { const moved = o[key] !== goal; o[key] = goal; o[v] = 0; return moved; } const x = o[key] - goal, a = o[v] + stiff * x, e = Math.exp(-stiff * dt); o[key] = goal + (x + a * dt) * e; o[v] = (o[v] - stiff * a * dt) * e; if (Math.abs(x) < 2e-3 && Math.abs(o[v]) < 2e-2) { const moved = o[key] !== goal; o[key] = goal; o[v] = 0; return moved; } return true; };
  function place() {
    const worn_ = new Map(risers.filter(o => o.slot >= 0).map(o => [o.slot, o]));
    for (let i = 0; i < MOST; i++) { const c = lay[i], o = worn_.get(i); P.set(c.x, .22 + c.up + c.y, c.z); Q.setFromEuler(E.set(LEAN + c.lean, 0, 0)); if (o) { o.m.position.copy(P); o.m.quaternion.copy(Q); o.m.visible = true; } M.compose(P, Q, o || i >= slots ? NONE : ONE); cards.setMatrixAt(i, M); }
    for (const o of risers) if (o.slot < 0) o.m.visible = false; cards.instanceMatrix.needsUpdate = true; cards.boundingSphere = null;
    for (const g of guides) { g.m.position.set(0, .22, g.z); g.m.rotation.x = LEAN - .02; } plate.position.z = back.z;
  }
  studio.each.push(dt => {
    let moving = false; for (let i = 0; i < MOST; i++) { const c = lay[i]; moving = pull(c, 'z', c.go, 'vz', dt, 9) || moving; moving = pull(c, 'y', c.rise, 'vy', dt, 13) || moving; }
    for (const g of guides) moving = pull(g, 'z', g.go, 'v', dt, 9) || moving; moving = pull(back, 'z', back.go, 'v', dt, 9) || moving;
    // A card that is back among the others is one of them again.
    for (const o of risers) if (o.slot >= 0 && !found.some(f => f.slot === o.slot) && lay[o.slot].y < .02) { o.slot = -1; o.text = ''; moving = true; }
    if (moving) place(); return moving;
  });

  // The hand along the cards.
  const ray = new T.Raycaster(), spot = new T.Vector2(); let look = null, seen = 0;
  const aim = e => { const b = studio.canvas.getBoundingClientRect(); spot.set((e.clientX - b.left) / b.width * 2 - 1, 1 - (e.clientY - b.top) / b.height * 2); ray.setFromCamera(spot, studio.camera); const hit = ray.intersectObjects([cards, ...risers.map(o => o.m).filter(m => m.visible)], false)[0]; if (!hit) return -1; const o = risers.find(x => x.m === hit.object); return o ? o.slot : hit.instanceId; };
  const touch = e => { const now = performance.now(); if (e.buttons || now - seen < 40) return; seen = now; cards.boundingSphere ||= new T.Sphere(new T.Vector3(0, 5, 0), 40); const at = aim(e); if (at === under) return; under = at; const name = at >= 0 && look ? look(at) : ''; cards.userData.name = name || ''; for (const o of risers) if (o.slot === at) o.m.userData.name = name || ''; arrange(); };
  studio.canvas.addEventListener('pointermove', touch, true); studio.canvas.addEventListener('pointerleave', () => { if (under >= 0) { under = -1; arrange(); } });

  const api = {
    slotOf, get slots() { return slots; }, get under() { return under; },
    // Which document a card stands for, and its name while the hand is on it.
    names(fn) { look = fn; },
    fill(list) { divide(list); arrange(); place(); },
    // [{ at: place among all documents, title, note, picture }], the best one first.
    raise(list) {
      const taken = new Set(); found = []; for (const f of list) { let s = slotOf(f.at); while (taken.has(s) && s < slots - 1) s++; if (taken.has(s) || found.length >= RISERS - 1) continue; taken.add(s); found.push({ ...f, slot: s }); }
      for (const f of found) { const o = risers.find(x => x.slot === f.slot) || risers.find(x => x.slot < 0) || risers.find(x => !found.some(g => g.slot === x.slot)); if (!o) continue; o.slot = f.slot; o.at = f.at; write(o, f); }
      arrange();
    },
    print(text, small) { const map = drawn(1200, 416, (x, w, h) => { paper(x, w, h); x.fillStyle = '#1f1d19'; x.textAlign = 'center'; const say = (words, size, face, y) => { x.font = face.replace('$', size); const k = Math.min(1, w * .9 / x.measureText(words).width); x.font = face.replace('$', size * k); x.fillText(words, w / 2, y); }; say(text, 170, `500 $px ${SERIF}`, small ? 205 : 262); if (small) { x.fillStyle = '#5a564d'; say(small, 88, `400 $px ${SANS}`, 338); } }, true); label.material.map?.dispose(); label.material.map = map; label.material.needsUpdate = true; studio.wake(); },
  };
  return api;
}
