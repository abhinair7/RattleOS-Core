/* A photo studio for one object: soft boxes, real shadows, and a picture that gets finer while nothing moves.
   Each frame moves the lamps a little inside their boxes and adds up, as a long exposure would. That gives soft shadows, dark
   corners and smooth edges. When the picture is done it stops drawing, so an open window costs nothing. */
import * as T from './three.module.min.js';
import { OrbitControls } from './OrbitControls.js';
export { T };

// A glint can be a hundred times as bright as paper. If its light were averaged as it is, one that covers a tenth of a dot would paint the whole
// dot white, and thin bright edges would look like stairs. So bright light is pressed together before the averaging and pulled apart after it.
T.ShaderChunk.tonemapping_fragment += '\n#ifdef STANDARD\n{float m=max(gl_FragColor.r,max(gl_FragColor.g,gl_FragColor.b));if(m>1.)gl_FragColor.rgb*=(2.-1./min(m,12.))/m;}\n#endif\n';

const SHOTS = 96, calm = matchMedia('(prefers-reduced-motion:reduce)').matches;

function room(panels = []) {
  const s = new T.Scene(), box = (w, h, x, y, z, light) => { const m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({ color: new T.Color().setScalar(light), side: T.DoubleSide })); m.position.set(x, y, z); m.lookAt(0, 0, 0); s.add(m); };
  s.add(new T.Mesh(new T.SphereGeometry(50, 32, 16), new T.ShaderMaterial({ side: T.BackSide, vertexShader: 'varying vec3 p;void main(){p=normalize(position);gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}', fragmentShader: 'varying vec3 p;void main(){float u=p.y*.5+.5;gl_FragColor=vec4(mix(vec3(.17,.168,.165),vec3(.30,.32,.36),smoothstep(.3,1.,u)),1.);}' })));
  box(9, 6, -6, 9, 5, 15); box(2, 14, 11, 5, 2, 9); box(14, 1.5, 0, 6, -11, 11); box(3, 3, 5, 12, -3, 7); box(1, 9, -12, 3, -4, 5); box(16, 1.2, 3, .6, 12, 3.2); box(1, 2.4, 12, .8, 6, 2.6); for (const p of panels) box(...p); return s;
}

export class Studio {
  constructor(place, { near = 1, far = 400, from = [60, 55, 80], at = [0, 0, 0], floor = 0, reach = 60, fov = 32, lamps = [2.1, 0.55, 0.75, 0.75], room: glow = 1, panels } = {}) {
    this.T = T; this.place = place; this.reach = reach; this.shot = 0; this.fine = 1; this.slow = 0; this.moves = []; this.live = true; this.each = []; this.power = lamps;
    const r = this.r = new T.WebGLRenderer({ antialias: false, alpha: false, powerPreference: 'high-performance' }); r.shadowMap.enabled = true; r.shadowMap.type = T.PCFShadowMap; r.shadowMap.autoUpdate = true; r.toneMapping = T.NoToneMapping;
    this.canvas = r.domElement; this.canvas.tabIndex = 0; place.append(this.canvas);
    this.scene = new T.Scene(); const pm = new T.PMREMGenerator(r); this.scene.environment = pm.fromScene(room(panels), 0.015).texture; pm.dispose(); this.scene.environmentIntensity = glow;
    this.camera = new T.PerspectiveCamera(fov, 1, 0.1, 2000); this.camera.position.set(...from); this.home = { from: new T.Vector3(...from), at: new T.Vector3(...at) };
    const c = this.controls = new OrbitControls(this.camera, this.canvas); c.target.set(...at); c.enableDamping = true; c.dampingFactor = 0.08; c.minDistance = near; c.maxDistance = far; c.maxPolarAngle = Math.PI * 0.495; c.zoomToCursor = false; c.addEventListener('change', () => this.wake());
    this.lamps = [0, 1, 2, 3].map(i => { const l = new T.DirectionalLight(0xffffff, 1); l.castShadow = true; l.shadow.mapSize.setScalar(2048); l.shadow.radius = 1.5; l.shadow.bias = -0.0004; this.scene.add(l, l.target); return l; });
    // A table under the object that fades into the window.
    const fade = drawn(512, 512, (x, w) => { const g = x.createRadialGradient(w / 2, w / 2, 0, w / 2, w / 2, w / 2); for (let i = 0; i <= 20; i++) { const k = Math.max(0, i / 20 * 1.25 - .25), v = Math.round(255 * (1 - k * k * (3 - 2 * k))); g.addColorStop(i / 20, `rgb(${v},${v},${v})`); } x.fillStyle = g; x.fillRect(0, 0, w, w); });
    this.floor = new T.Mesh(new T.PlaneGeometry(reach * 9, reach * 9), new T.MeshPhysicalMaterial({ roughness: .95, specularIntensity: .22, transparent: true, alphaMap: fade, envMapIntensity: .25 })); this.floor.rotation.x = -Math.PI / 2; this.floor.position.set(at[0], floor, at[2]); this.floor.receiveShadow = true; this.scene.add(this.floor);
    const target = () => new T.WebGLRenderTarget(4, 4, { type: T.HalfFloatType, minFilter: T.LinearFilter, magFilter: T.LinearFilter, samples: 4 }), plain = () => new T.WebGLRenderTarget(4, 4, { type: T.FloatType, minFilter: T.NearestFilter, magFilter: T.NearestFilter, depthBuffer: false });
    this.one = target(); this.sum = [plain(), plain()];
    this.quad = new T.Mesh(new T.PlaneGeometry(2, 2)); this.flat = new T.OrthographicCamera(-1, 1, 1, -1, 0, 1); this.cover = new T.Scene(); this.cover.add(this.quad); this.quad.frustumCulled = false;
    const v = 'varying vec2 u;void main(){u=uv;gl_Position=vec4(position.xy,0.,1.);}';
    this.add = new T.ShaderMaterial({ uniforms: { a: { value: null }, b: { value: null }, w: { value: 1 } }, vertexShader: v, fragmentShader: 'varying vec2 u;uniform sampler2D a,b;uniform float w;void main(){vec3 n=min(texture2D(b,u).rgb,vec3(2.));gl_FragColor=vec4(mix(texture2D(a,u).rgb,n,w),1.);}', depthTest: false, depthWrite: false });
    this.show = new T.ShaderMaterial({ uniforms: { a: { value: null }, gain: { value: 1 } }, vertexShader: v, depthTest: false, depthWrite: false, fragmentShader: `varying vec2 u;uniform sampler2D a;uniform float gain;
      vec3 curve(vec3 x){vec3 y=max(x,0.);vec3 t=(y*(2.51*y+.03))/(y*(2.43*y+.59)+.14);return mix(y,t,smoothstep(.18,.8,y));}
      float grain(vec2 p){return fract(sin(dot(p,vec2(12.9898,78.233)))*43758.5453);}
      void main(){vec3 c=texture2D(a,u).rgb;float m=max(c.r,max(c.g,c.b));if(m>1.)c*=1./(2.-min(m,1.917))/m;c=clamp(curve(c*gain),0.,1.);c=mix(c*12.92,1.055*pow(c,vec3(1./2.4))-.055,step(.0031308,c));gl_FragColor=vec4(c+(grain(gl_FragCoord.xy)-.5)/255.,1.);}` });
    this.paper(); this.see = new ResizeObserver(() => this.size()); this.see.observe(place); this.size();
    this.watch = new IntersectionObserver(e => { this.live = e[0].isIntersecting; if (this.live) this.wake(); }); this.watch.observe(place);
    this.canvas.addEventListener('webglcontextlost', e => { e.preventDefault(); this.live = false; this.onlost?.(); });
    this.pointing(); this.wake();
  }
  // The background is the window's own colour, so the object stands in the window and not in a picture of one.
  paper() { const c = getComputedStyle(this.place).backgroundColor.match(/[\d.]+/g) || [16, 20, 24]; this.dark = c[0] < 128; this.scene.background = new T.Color().setRGB(c[0] / 255, c[1] / 255, c[2] / 255, T.SRGBColorSpace); this.floor.material.color.copy(this.scene.background).multiplyScalar(this.dark ? .3 : .8); this.wake(); }
  size() {
    if (this.filming) return; const w = Math.max(2, this.place.clientWidth), h = Math.max(2, this.place.clientHeight), dpr = Math.min(devicePixelRatio, 2) * this.fine; this.r.setPixelRatio(dpr); this.r.setSize(w, h, false); Object.assign(this.canvas.style, { width: '100%', height: '100%', display: 'block' });
    for (const t of [this.one, ...this.sum]) t.setSize(w * dpr, h * dpr); this.camera.aspect = w / h; this.camera.updateProjectionMatrix(); this.wake();
  }
  wake() { this.shot = 0; if (!this.going && !this.filming) { this.going = true; requestAnimationFrame(t => this.frame(t)); } }
  // Where the lamps stand for one shot. The first shot has them in the middle of their boxes.
  light(n) {
    const g = i => n ? (n * [0.754877666, 0.569840291, 0.819172513, 0.671043607][i] + 0.5) % 1 : 0.5, eye = this.controls.target, d = this.camera.position.distanceTo(eye), reach = Math.min(this.reach, Math.max(d * 0.75, 0.0001)), key = new T.Vector3(-6 + 7 * (g(0) - .5), 9 + 3 * (g(1) - .5), 5 + 6 * (g(2) - .5)), side = new T.Vector3(11, 5 + 9 * (g(1) - .5), 2 + 5 * (g(3) - .5));
    const sky = (a, b) => { const z = Math.sqrt(a), r = Math.sqrt(1 - a); return new T.Vector3(r * Math.cos(6.2832 * b), Math.max(z, 0.12), r * Math.sin(6.2832 * b)); }, where = [key, side, sky(n ? g(0) : 0.72, n ? g(1) : 0.1), sky(n ? g(2) : 0.55, n ? g(3) : 0.62)], power = [...this.power];
    if (this.filming) { // The main lamp is always on and the other three take turns, three times as bright. Over a whole frame that adds up to the same.
      const i = 1 + n % 3; where[1] = where[i]; power[1] = power[i] * 3; }
    this.lamps.forEach((l, i) => { l.intensity = power[i]; l.position.copy(where[i].normalize().multiplyScalar(this.reach * 3).add(eye)); l.target.position.copy(eye); const s = l.shadow.camera; s.left = s.bottom = -reach; s.right = s.top = reach; s.near = this.reach; s.far = this.reach * 5; l.shadow.normalBias = reach * 0.0009; s.updateProjectionMatrix(); });
  }
  frame(t) {
    this.going = false; if (this.gone || !this.live) return;
    const gap = this.then ? t - this.then : 0, dt = Math.min(0.05, gap / 1000); this.then = t;
    // On a slow or busy computer a moving picture gets coarser, so that it keeps moving.
    this.slow = gap > 45 && !this.shot ? this.slow + 1 : Math.max(0, this.slow - .5); if (this.slow > 5 && this.fine > .4) { this.fine *= .72; this.slow = 0; this.size(); }
    for (const m of [...this.moves]) if (m(t)) this.moves.splice(this.moves.indexOf(m), 1);
    this.controls.update(); for (const f of this.each) if (f(dt, t)) this.shot = 0;
    if (!this.shot) this.pins?.forEach(f => f()); this.expose(this.shot, this.one.width, this.one.height); this.develop();
    this.shot++; if (this.moves.length || this.shot < SHOTS) { this.going = true; requestAnimationFrame(x => this.frame(x)); } else this.then = 0;
  }
  // One exposure of the picture, added to those before it, and then the picture itself.
  expose(n, w, h) {
    const c = this.camera, d = c.position.distanceTo(this.controls.target); c.near = Math.max(d * 0.02, 0.001); c.far = d * 6 + this.reach * 6; c.updateProjectionMatrix();
    if (n) c.setViewOffset(w, h, (n * 0.7548776662) % 1 - 0.5, (n * 0.5698402909) % 1 - 0.5, w, h); this.light(n);
    this.r.setRenderTarget(this.one); this.r.render(this.scene, c); c.clearViewOffset();
    const [from, to] = this.sum; this.add.uniforms.a.value = from.texture; this.add.uniforms.b.value = this.one.texture; this.add.uniforms.w.value = 1 / (n + 1); this.pass(this.add, to); this.sum.reverse();
  }
  develop() { this.show.uniforms.a.value = this.sum[0].texture; this.pass(this.show, null); }
  pass(material, to) { this.quad.material = material; this.r.setRenderTarget(to); this.r.render(this.cover, this.flat); }
  // A note that stays with a point on the object.
  pin(point, el) { el.classList.add('pin3'); this.place.append(el); const p = typeof point === 'function' ? null : new T.Vector3(...point), move = () => { const q = (p ? p.clone() : new T.Vector3(...point())).project(this.camera), w = this.place.clientWidth, h = this.place.clientHeight, x = (q.x + 1) / 2 * w, y = (1 - q.y) / 2 * h; el.hidden = q.z > 1 || x < 0 || x > w || y < 30 || y > h; el.style.transform = `translate(${x}px,${y}px)`; }; (this.pins ||= []).push(move); this.wake(); return el; }
  // Move the camera, as a person walks up to a thing.
  fly(at, from, ms = 1100) {
    const a0 = this.controls.target.clone(), f0 = this.camera.position.clone(), a1 = new T.Vector3(...at), f1 = new T.Vector3(...from), d0 = f0.distanceTo(a0), d1 = f1.distanceTo(a1), v0 = f0.clone().sub(a0).normalize(), v1 = f1.clone().sub(a1).normalize(); let start; this.moves.length = 0; if (calm) ms = 1;
    this.moves.push(t => { start ??= t; const k = Math.min(1, (t - start) / ms), e = k < .5 ? 4 * k ** 3 : 1 - (-2 * k + 2) ** 3 / 2; this.controls.target.lerpVectors(a0, a1, e); const v = v0.clone().lerp(v1, e).normalize(), d = d0 * (d1 / d0) ** e; this.camera.position.copy(this.controls.target).addScaledVector(v, d); this.shot = 0; return k >= 1; }); this.wake();
  }
  back() { this.fly(this.home.at.toArray(), this.home.from.toArray()); }
  // What is under the pointer. Anything with a userData.id counts, with everything inside it.
  under(e) { const b = this.canvas.getBoundingClientRect(), ray = new T.Raycaster(); ray.setFromCamera(new T.Vector2((e.clientX - b.left) / b.width * 2 - 1, 1 - (e.clientY - b.top) / b.height * 2), this.camera); for (const hit of ray.intersectObjects(this.scene.children, true)) { if (hit.object === this.floor) continue; let o = hit.object, shown = true; for (let p = o; p; p = p.parent) shown &&= p.visible; if (!shown) continue; while (o && !o.userData.id) o = o.parent; return o ? { id: o.userData.id, name: o.userData.name, object: o, point: hit.point } : null; } return null; }
  pointing() {
    // A part that turns under the hand, such as a dial. While it is held, `turn` hears where on the wall the pointer is, and the camera stays.
    let holds; const on_ = e => { const b = this.canvas.getBoundingClientRect(), ray = new T.Raycaster(), spot = new T.Vector3(); ray.setFromCamera(new T.Vector2((e.clientX - b.left) / b.width * 2 - 1, 1 - (e.clientY - b.top) / b.height * 2), this.camera); return ray.ray.intersectPlane(new T.Plane(new T.Vector3(0, 0, 1), -(this.grip.deep || 0)), spot); };
    this.place.addEventListener('pointerdown', e => { if (!this.grip || e.target !== this.canvas || this.under(e)?.id !== this.grip.id) return; holds = e.pointerId; this.controls.enabled = false; this.canvas.setPointerCapture(holds); this.grip.turn(on_(e), 'take'); }, true);
    this.canvas.addEventListener('pointermove', e => { if (e.pointerId === holds) this.grip.turn(on_(e), 'turn'); }); for (const end of ['pointerup', 'pointercancel']) this.canvas.addEventListener(end, e => { if (e.pointerId !== holds) return; holds = null; this.controls.enabled = true; this.grip.turn(on_(e), 'leave'); });
    let down; this.tip = Object.assign(document.createElement('span'), { className: 'tip3', hidden: true }); this.place.append(this.tip);
    this.canvas.addEventListener('pointerdown', e => { down = [e.clientX, e.clientY]; this.moves.length = 0; });
    this.canvas.addEventListener('pointerup', e => { if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return; const hit = this.under(e); if (hit) this.onpick?.(hit); });
    this.canvas.addEventListener('pointermove', e => { if (e.buttons) { this.tip.hidden = true; return; } const hit = this.under(e), b = this.place.getBoundingClientRect(); this.canvas.style.cursor = hit ? 'pointer' : 'grab'; this.tip.hidden = !hit?.name; if (hit?.name) { this.tip.textContent = hit.name; this.tip.style.transform = `translate(${Math.min(e.clientX - b.left + 14, b.width - 180)}px,${e.clientY - b.top + 16}px)`; } });
    this.canvas.addEventListener('pointerleave', () => { this.tip.hidden = true; }); this.canvas.addEventListener('dblclick', () => this.back());
    this.canvas.addEventListener('keydown', e => { const turn = { ArrowLeft: [-.12, 0], ArrowRight: [.12, 0], ArrowUp: [0, -.1], ArrowDown: [0, .1] }[e.key]; if (turn || '+-='.includes(e.key)) { e.preventDefault(); const s = new T.Spherical().setFromVector3(this.camera.position.clone().sub(this.controls.target)); if (turn) { s.theta += turn[0]; s.phi = Math.min(1.55, Math.max(.05, s.phi + turn[1])); } else s.radius = Math.min(this.controls.maxDistance, Math.max(this.controls.minDistance, s.radius * (e.key === '-' ? 1.15 : .87))); this.camera.position.setFromSpherical(s).add(this.controls.target); this.wake(); } });
  }
  end() { this.gone = true; this.see.disconnect(); this.watch.disconnect(); this.controls.dispose(); this.scene.traverse(o => { o.geometry?.dispose(); for (const m of [o.material].flat()) if (m) { for (const x of Object.values(m)) if (x?.isTexture) x.dispose(); m.dispose(); } }); for (const t of [this.one, ...this.sum]) t.dispose(); this.scene.environment.dispose(); this.r.dispose(); this.r.forceContextLoss(); this.canvas.remove(); this.tip.remove(); }
}

/* Materials. Light from the room reflects in them; what falls on them from all sides comes from the lamps, so that it has shadows. */
const soften = m => { m.onBeforeCompile = s => { s.fragmentShader = s.fragmentShader.replace('#include <lights_fragment_maps>', '#include <lights_fragment_maps>\n#if defined( RE_IndirectDiffuse )\n iblIrradiance *= 0.22;\n#endif'); }; return m; };
export const stuff = more => soften(new T.MeshPhysicalMaterial(more));
export function rng(seed) { let s = seed >>> 0; return () => { s = s + 0x6D2B79F5 | 0; let t = Math.imul(s ^ s >>> 15, 1 | s); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
export function drawn(w, h, paint, color = false) { const c = document.createElement('canvas'); c.width = w; c.height = h; paint(c.getContext('2d'), w, h); const t = new T.CanvasTexture(c); if (color) t.colorSpace = T.SRGBColorSpace; t.anisotropy = 16; t.wrapS = t.wrapT = T.RepeatWrapping; return t; }
// Fine wear: nothing real is perfectly smooth.
export const worn = (low = .35, high = .65, seed = 1, stretch = 1) => drawn(512, 512, (x, w, h) => { const r = rng(seed), i = x.createImageData(w, h), cells = [4, 16, 64, 256].map(n => ({ n, v: Array.from({ length: n * n }, r) })); for (let y = 0; y < h; y++) for (let q = 0; q < w; q++) { let a = 0, k = .5; for (const { n, v } of cells) { const u = q / w * n * (n > 32 ? 1 : 1 / stretch), b = y / h * n, i0 = Math.floor(u), j0 = Math.floor(b), f = u - i0, g = b - j0, s = f * f * (3 - 2 * f), t = g * g * (3 - 2 * g), at = (i, j) => v[((j % n + n) % n) * n + (i % n + n) % n]; a += k * ((at(i0, j0) * (1 - s) + at(i0 + 1, j0) * s) * (1 - t) + (at(i0, j0 + 1) * (1 - s) + at(i0 + 1, j0 + 1) * s) * t); k *= .55; } const z = 255 * (low + (high - low) * Math.min(1, a / 1.02)); const p = (y * w + q) * 4; i.data[p] = i.data[p + 1] = i.data[p + 2] = z; i.data[p + 3] = 255; } x.putImageData(i, 0, 0); });
