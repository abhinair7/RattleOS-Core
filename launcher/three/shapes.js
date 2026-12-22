/* Small helpers for building things out of simple shapes. */
import { T } from './studio.js';
import { RoundedBoxGeometry } from './RoundedBoxGeometry.js';
import { mergeGeometries } from './BufferGeometryUtils.js';

export const at = (x, y, z, ry = 0, s = 1) => new T.Matrix4().compose(new T.Vector3(x, y, z), new T.Quaternion().setFromAxisAngle(new T.Vector3(0, 1, 0), ry), new T.Vector3(s, s, s));
export const put = (geo, ...m) => { const g = (geo.index ? geo.toNonIndexed() : geo.clone()); for (const x of m) g.applyMatrix4(x); for (const k of Object.keys(g.attributes)) if (!['position', 'normal', 'uv'].includes(k)) g.deleteAttribute(k); return g; };
export const one = list => mergeGeometries(list, false);
export const block = (w, h, d, r = .05, y = h / 2) => new RoundedBoxGeometry(w, h, d, 2, Math.min(r, w / 2.01, h / 2.01, d / 2.01)).translate(0, y, 0);

// Moulded plastic narrows a little to the top and the bottom, so that it comes out of its mould.
export const mould = (w, h, d, slope, y) => { const half = (a, b, y0, y1) => { const g = new T.BoxGeometry(w, 1, d), p = g.attributes.position; for (let i = 0; i < p.count; i++) { const up = p.getY(i) > 0, k = up ? b : a; p.setXYZ(i, p.getX(i) + Math.sign(p.getX(i)) * -k, up ? y1 : y0, p.getZ(i) + Math.sign(p.getZ(i)) * -k); } g.computeVertexNormals(); return g.toNonIndexed(); }; const g = one([half(slope, 0, y, y + h * .45), half(0, slope, y + h * .45, y + h)].map(x => put(x))); g.computeVertexNormals(); return g; };
export const side = (points, wide) => { const s = new T.Shape(points.map(p => new T.Vector2(...p))); return new T.ExtrudeGeometry(s, { depth: wide, bevelEnabled: true, bevelSize: .015, bevelThickness: .015, bevelSegments: 1 }).translate(0, 0, -wide / 2); };
export const wing = (out, high, wide, t = .13) => side([[0, high], [out * .32, high], [out * .5, high - .1], [out * .62, t + .02], [out * .72, t], [out, t], [out, 0], [out * .66, 0], [out * .52, .08], [out * .4, high - t - .05], [out * .3, high - t], [0, high - t]], wide);
export const fillet = (long, high, wide) => { const s = new T.Shape(); s.moveTo(0, 0); s.lineTo(long, 0); s.quadraticCurveTo(long * .22, high * .16, 0, high); s.closePath(); return new T.ExtrudeGeometry(s, { depth: wide, bevelEnabled: false, curveSegments: 6 }).translate(0, 0, -wide / 2); };
