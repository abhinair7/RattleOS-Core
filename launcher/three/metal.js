/* What the machined objects share: turned parts with broken edges, the metals, and screws */
import { T, stuff, drawn, worn, rng } from './studio.js';

export const TAU = Math.PI * 2;
export const lathe = (points, more = 256) => { const g = new T.LatheGeometry(points.map(p => new T.Vector2(...p)), more); g.rotateX(Math.PI / 2); return g; };
// Points as [radius, height] from the axis outward, with a small bevel at every corner, since no machined edge is sharp.
export const turned = (list, r = .05, more) => { const out = []; list.forEach((p, i) => { const a = list[i - 1], b = list[i + 1]; if (!a || !b) return out.push(p); const cut = q => { const d = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1, k = Math.min(r / d, .45); return [p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k]; }; const x = cut(a), y = cut(b); out.push(x, x, [(x[0] + y[0] + p[0] * .8) / 2.8, (x[1] + y[1] + p[1] * .8) / 2.8], y, y); }); return lathe(out.reverse(), more); };
export const words = (text, size = 86, w = 128, h = 128) => drawn(w, h, x => { x.clearRect(0, 0, w, h); x.fillStyle = '#fff'; x.font = `400 ${size}px -apple-system,"Segoe UI",sans-serif`; x.textAlign = 'center'; x.textBaseline = 'middle'; x.fillText(text, w / 2, h / 2 + size * .05); });

// The marks that a grinding wheel leaves on a flat face: thousands of hair-thin lines of different lengths, all one way. They run on when repeated.
export const milled = (seed = 9, deep = 1) => drawn(2048, 1024, (x, w, h) => { const r = rng(seed); x.fillStyle = 'rgb(222,222,222)'; x.fillRect(0, 0, w, h); for (let i = 0; i < 9000; i++) { const at = r() * w, y = Math.floor(r() * h), long = 60 + r() ** 3 * 1500, v = r() < .5 ? 255 : 150; x.fillStyle = `rgba(${v},${v},${v},${(.04 + r() * .13) * deep})`; const thick = r() < .93 ? 1 : 2; x.fillRect(at, y, long, thick); x.fillRect(at - w, y, long, thick); } });
// Lays a texture over the front of a part by where it lies, so that marks run across parts that were cut together.
export const facing = (geo, size = 4) => { const p = geo.attributes.position, uv = geo.attributes.uv; for (let i = 0; i < p.count; i++) uv.setXY(i, p.getX(i) / size, p.getY(i) / size); return geo; };

export function metals(light, seed = 4) {
  const r = rng(seed), rings = drawn(1024, 8, (x, w, h) => { for (let i = 0; i < w; i++) { const v = 128 + (r() - .5) * 70; x.fillStyle = `rgb(${v},${v},${v})`; x.fillRect(i, 0, 1, h); } }), brushed = drawn(8, 1024, (x, w, h) => { for (let i = 0; i < h; i++) { const v = 128 + (r() - .5) * 60; x.fillStyle = `rgb(${v},${v},${v})`; x.fillRect(0, i, w, 1); } });
  const wear = worn(.72, 1, 7); wear.repeat.set(4, 4);
  return { r, wear, rings, brushed,
    steel: stuff({ color: light ? 0xb4b7ba : 0x85888b, metalness: 1, roughness: .36, anisotropy: .75, bumpMap: rings, bumpScale: .12, roughnessMap: wear }), ground: stuff({ color: 0x9a9da0, metalness: 1, roughness: .4, roughnessMap: wear, bumpMap: brushed, bumpScale: .1 }),
    chrome: stuff({ color: 0xd8d9da, metalness: 1, roughness: .13, roughnessMap: wear }), brass: stuff({ color: 0xa57c46, metalness: 1, roughness: .33, roughnessMap: wear }), dark: stuff({ color: light ? 0x8d9093 : 0x3a3b3c, metalness: .95, roughness: .46, roughnessMap: wear }),
    black: stuff({ color: 0x17181a, metalness: .9, roughness: .42, roughnessMap: wear }), hollow: stuff({ color: 0x050505, metalness: 0, roughness: 1 }) };
}
// Puts parts into a group, one at a time or many of the same.
export const kit = all => ({
  add(geo, mat, to = all, cast = true) { const m = new T.Mesh(geo, mat); m.castShadow = cast; m.receiveShadow = true; to.add(m); return m; },
  many(geo, mat, list, to = all) { const m = new T.InstancedMesh(geo, mat, list.length); list.forEach((x, i) => m.setMatrixAt(i, x)); m.castShadow = m.receiveShadow = true; m.frustumCulled = false; to.add(m); return m; },
});
export const socket = () => turned([[0, .02], [.13, .02], [.135, .26], [.27, .26], [.28, 0]], .02, 32), bottom = () => new T.CircleGeometry(.125, 24).translate(0, 0, .06);
