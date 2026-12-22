/* Small helpers for building things out of simple shapes. */
import { T } from './studio.js';
import { RoundedBoxGeometry } from './RoundedBoxGeometry.js';
import { mergeGeometries } from './BufferGeometryUtils.js';

export const at = (x, y, z, ry = 0, s = 1) => new T.Matrix4().compose(new T.Vector3(x, y, z), new T.Quaternion().setFromAxisAngle(new T.Vector3(0, 1, 0), ry), new T.Vector3(s, s, s));
export const put = (geo, ...m) => { const g = (geo.index ? geo.toNonIndexed() : geo.clone()); for (const x of m) g.applyMatrix4(x); for (const k of Object.keys(g.attributes)) if (!['position', 'normal', 'uv'].includes(k)) g.deleteAttribute(k); return g; };
export const one = list => mergeGeometries(list, false);
export const block = (w, h, d, r = .05, y = h / 2) => new RoundedBoxGeometry(w, h, d, 2, Math.min(r, w / 2.01, h / 2.01, d / 2.01)).translate(0, y, 0);
