/* A film camera for the studio. Every frame is a real exposure: the shutter stays open for half the frame while things move,
   and the light goes through a lens with an opening. So blur, focus and soft shadows come out as they do on film.
   The film is written here, in this window. Nothing is sent anywhere. */
import { T } from './studio.js';

const ease = k => k * k * (3 - 2 * k), mix = (a, b, k) => a.map((v, i) => v + (b[i] - v) * k), GOLD = 2.399963;

/* Shots are { seconds, from: [at, eye], to: [at, eye], fov: [a, b], lens, move(k, first), words }. `move` puts the scene where it is
   at part k of the shot. `lens` is how wide the opening is, in the scene's own unit. */
export async function film(studio, shots, { wide = 1920, high = 1080, fps = 30, shutter = 18, words = () => {}, told = () => {}, stopped = () => false } = {}) {
  if (!('VideoEncoder' in window)) throw new Error('This browser can’t write films. Use Chrome, Edge or Safari 16.4.');
  const codec = wide > 1920 ? 'avc1.640033' : 'avc1.640028', setup = { codec, width: wide, height: high, framerate: fps, bitrate: wide > 1920 ? 60e6 : 22e6, latencyMode: 'realtime', avc: { format: 'avc' } };
  if (!(await VideoEncoder.isConfigSupported(setup)).supported) throw new Error(wide > 1920 ? 'This computer can’t write 4K films. Pick full HD.' : 'This computer can’t write films.');
  const parts = [], sizes = [], keys = []; let head, broke, last = -1; const encoder = new VideoEncoder({ error: e => { broke = e; }, output: (chunk, more) => { if (more?.decoderConfig?.description) head = new Uint8Array(more.decoderConfig.description.slice?.(0) || more.decoderConfig.description); if (chunk.timestamp <= last) broke = new Error('The frames came back out of order.'); last = chunk.timestamp; const b = new Uint8Array(chunk.byteLength); chunk.copyTo(b); parts.push(b); sizes.push(b.length); if (chunk.type === 'key') keys.push(sizes.length); } });
  encoder.configure(setup);
  const page = Object.assign(document.createElement('canvas'), { width: wide, height: high }), ink = page.getContext('2d', { alpha: false }), was = { live: studio.live, fov: studio.camera.fov, at: studio.controls.target.clone(), eye: studio.camera.position.clone() }, all = Math.round(shots.reduce((a, s) => a + s.seconds, 0) * fps); let n = 0;
  studio.live = false; studio.filming = true; studio.r.setPixelRatio(1); studio.r.setSize(wide, high, false); for (const t of [studio.one, ...studio.sum]) t.setSize(wide, high); studio.lamps[2].visible = studio.lamps[3].visible = false; studio.one.samples = 0; studio.one.dispose(); const c = studio.camera; c.aspect = wide / high;
  try {
    for (const s of shots) for (let f = 0, count = Math.round(s.seconds * fps); f < count; f++) {
      for (let i = 0; i < shutter; i++) {
        const k = (f + i / shutter * .5) / count, e = (s.ease || ease)(k), at = mix(s.from[0], s.to[0], e), eye = mix(s.from[1], s.to[1], e); s.move?.(k, i === 0);
        studio.controls.target.set(...at); c.position.set(...eye); if (s.fov) c.fov = s.fov[0] + (s.fov[1] - s.fov[0]) * e; c.up.set(0, 1, 0); c.lookAt(...at);
        if (s.lens) { // A point on the lens. The camera moves there and still looks at what is in focus.
          const r = s.lens * Math.sqrt((i + .5) / shutter), a = i * GOLD + f * 1.7, side = new T.Vector3().setFromMatrixColumn(c.matrix, 0), up = new T.Vector3().setFromMatrixColumn(c.matrix, 1); c.position.addScaledVector(side, r * Math.cos(a)).addScaledVector(up, r * Math.sin(a)); c.lookAt(...at); }
        studio.expose(i, wide, high);
      }
      studio.develop(); ink.drawImage(studio.canvas, 0, 0); words(ink, wide, high, s, f / count, n / all);
      const frame = new VideoFrame(page, { timestamp: Math.round(n * 1e6 / fps), duration: Math.round(1e6 / fps) }); encoder.encode(frame, { keyFrame: n % (fps * 2) === 0 }); frame.close(); n++;
      if (broke) throw broke; if (stopped()) return null; told(n / all); await new Promise(r => setTimeout(r)); while (encoder.encodeQueueSize > 6) await new Promise(r => setTimeout(r, 8));
    }
    await encoder.flush(); if (broke) throw broke; return new Blob([mp4(parts, sizes, keys, head, wide, high, fps)], { type: 'video/mp4' });
  } finally { if (encoder.state !== 'closed') encoder.close(); studio.filming = false; studio.lamps[2].visible = studio.lamps[3].visible = true; studio.one.samples = 4; studio.one.dispose(); studio.live = was.live; c.fov = was.fov; c.position.copy(was.eye); studio.controls.target.copy(was.at); studio.size(); }
}

/* An MP4 file with one picture track, as ISO 14496-12 and 14496-15 lay it out. */
function mp4(parts, sizes, keys, head, wide, high, fps) {
  const bytes = (...x) => { const all = x.flat().map(v => v instanceof Uint8Array ? v : typeof v === 'string' ? Uint8Array.from(v, c => c.charCodeAt(0)) : v), out = new Uint8Array(all.reduce((a, v) => a + v.length, 0)); let at = 0; for (const v of all) { out.set(v, at); at += v.length; } return out; };
  const u32 = (...v) => { const b = new Uint8Array(v.length * 4), d = new DataView(b.buffer); v.forEach((x, i) => d.setUint32(i * 4, x)); return b; }, u16 = (...v) => { const b = new Uint8Array(v.length * 2), d = new DataView(b.buffer); v.forEach((x, i) => d.setUint16(i * 2, x)); return b; };
  const box = (name, ...x) => { const b = bytes(...x); return bytes(u32(b.length + 8), name, b); }, list = v => { const b = new Uint8Array(v.length * 4), d = new DataView(b.buffer); v.forEach((x, i) => d.setUint32(i * 4, x)); return b; };
  const n = sizes.length, step = 512, scale = fps * step, long = n * step, square = u32(0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000), first = box('ftyp', 'isom', u32(512), 'isomiso2avc1mp41');
  const moov = start => box('moov', box('mvhd', u32(0, 0, 0, scale, long, 0x10000), u16(0x100, 0), u32(0, 0), square, u32(0, 0, 0, 0, 0, 0), u32(2)), box('trak', box('tkhd', u32(3, 0, 0, 1, 0, long, 0, 0), u16(0, 0, 0, 0), square, u32(wide * 65536, high * 65536)), box('mdia', box('mdhd', u32(0, 0, 0, scale, long), u16(0x55c4, 0)), box('hdlr', u32(0, 0), 'vide', u32(0, 0, 0), 'Picture\0'), box('minf', box('vmhd', u32(1, 0, 0)), box('dinf', box('dref', u32(0, 1), box('url ', u32(1)))), box('stbl',
    box('stsd', u32(0, 1), box('avc1', u32(0), u16(0, 1), u32(0, 0, 0, 0), u16(wide, high), u32(0x480000, 0x480000, 0), u16(1), new Uint8Array(32), u16(24, 0xffff), box('avcC', head), box('colr', 'nclx', u16(1, 1, 1), new Uint8Array([0])))), box('stts', u32(0, 1, n, step)), box('stss', u32(0, keys.length), list(keys)), box('stsc', u32(0, 1, 1, n, 1)), box('stsz', u32(0, 0, n), list(sizes)), box('stco', u32(0, 1, start)))))));
  const body = sizes.reduce((a, b) => a + b, 0), m = moov(first.length + moov(0).length + 8); return bytes(first, m, u32(body + 8), 'mdat', ...parts);
}
