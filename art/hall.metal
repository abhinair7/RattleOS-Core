// A launch vehicle assembly hall: a path tracer for one scene. Light is followed from the eye through haze, off concrete,
// steel and a wet floor. The rocket stands outside, past the one door. The lit windows are the control rooms.
// Units are meters. The far wall is z = 0 and the camera looks along -z.
#include <metal_stdlib>
using namespace metal;

constant float PI = 3.14159265, HALF = 23.0, HIGH = 21.0, EYE = 1.75;
constant float GATE = 2.9, DOOR = 18.2;                      // Half width and height of the opening.
constant float BAY = 5.7, COL = 1.62, ROW = 1.95, FIRST = 7.95; // Six bays of three by six windows, three on each side.
constant float2 PANE = float2(.52, .66);
enum { SHUTTERED = 0, BLANK = 1, GATELIT = 2, WINDOWS = 3 };
enum { CONCRETE = 1, FLOOR, STEEL, SHUTTER, GLOW, SUIT, SKYLIGHT, PANEL, RAIL, ROCKET, FOIL, SOLAR };

struct Rng { uint s; float next() { s = s * 747796405u + 2891336453u; uint w = ((s >> ((s >> 28u) + 4u)) ^ s) * 277803737u; return float((w >> 22u) ^ w) * 2.3283064e-10; } float2 two() { float a = next(); return float2(a, next()); } };
static uint mixbits(uint x) { x ^= x >> 16; x *= 0x7feb352du; x ^= x >> 15; x *= 0x846ca68bu; return x ^ (x >> 16); }
static float hash(float2 p) { float3 q = fract(float3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
static float noise(float2 p) { float2 i = floor(p), f = fract(p); f = f * f * f * (f * (f * 6 - 15) + 10); return mix(mix(hash(i), hash(i + float2(1, 0)), f.x), mix(hash(i + float2(0, 1)), hash(i + 1), f.x), f.y); }
static float fbm(float2 p, int n) { float a = .5, s = 0; for (int i = 0; i < n; i++) { s += a * noise(p); p = float2x2(1.6, 1.2, -1.2, 1.6) * p + 3.1; a *= .5; } return s; }
static float box(float3 p, float3 b) { float3 q = abs(p) - b; return length(max(q, 0.)) + min(max(q.x, max(q.y, q.z)), 0.); }
static float capsule(float3 p, float3 a, float3 b, float r1, float r2) { float3 pa = p - a, ba = b - a; float h = saturate(dot(pa, ba) / dot(ba, ba)); return length(pa - ba * h) - mix(r1, r2, h); }
static float blend(float a, float b, float k) { float h = max(k - abs(a - b), 0.) / k; return min(a, b) - h * h * k * .25; }
struct Hit { float d; int m; };
static Hit pick(Hit a, float d, int m) { if (d < a.d) { a.d = d; a.m = m; } return a; }

// The window that a wall point belongs to: its bay (-3..3, but not 0), its column (-1..1) and its row from the bottom.
static float3 cell(float2 p) { float b = (p.x < 0 ? -1. : 1.) * clamp(round(abs(p.x) / BAY), 1., 3.); return float3(b, clamp(round((p.x - b * BAY) / COL), -1., 1.), clamp(round((p.y - FIRST) / ROW), 0., 5.)); }
static float2 center(float3 c) { return float2(c.x * BAY + c.y * COL, FIRST + c.z * ROW); }

static float rod(float3 p, float r, float low, float top) { return max(length(p.xz) - r, abs(p.y - (low + top) * .5) - (top - low) * .5); }
static float cone(float3 p, float r1, float r2, float low, float top) { float h = saturate((p.y - low) / (top - low)); return max((length(p.xz) - mix(r1, r2, h)) * (top - low) / length(float2(top - low, r1 - r2)), abs(p.y - (low + top) * .5) - (top - low) * .5); }

static float astronaut(float3 p) {
  if (length(p - float3(0, .95, 0)) > 1.7) return length(p - float3(0, .95, 0)) - 1.35;
  p.x -= .015 * sin(p.y * 2.);
  float d = length((p - float3(.01, 1.665, -.01)) / float3(1, 1.06, 1.04)) - .158;                                         // Helmet and neck ring.
  d = min(d, max(length(p.xz - float2(.01, 0)) - .135, abs(p.y - 1.525) - .03) - .01);
  float3 q = p; q.z *= 1.25;
  float body = blend(capsule(q, float3(0, 1.05, 0), float3(0, 1.36, 0), .185, .205), capsule(q, float3(-.19, 1.42, 0), float3(.19, 1.42, 0), .1, .1), .09);
  body = blend(body, capsule(q, float3(-.07, .95, 0), float3(.07, .95, 0), .16, .16), .1);
  float crease = .006 * sin(p.y * 46. + 3. * sin(p.x * 9.));                                                            // The suit gathers at its joints.
  float limbs = min(capsule(p, float3(.27, 1.4, 0), float3(.345, 1.1, .02), .098, .085), capsule(p, float3(-.27, 1.4, 0), float3(-.35, 1.1, .03), .098, .085));
  limbs = min(limbs, min(capsule(p, float3(.345, 1.1, .02), float3(.335, .85, -.07), .082, .066), capsule(p, float3(-.35, 1.1, .03), float3(-.345, .84, -.03), .082, .066)));
  limbs = min(limbs, min(length(p - float3(.335, .77, -.08)) - .072, length(p - float3(-.345, .76, -.04)) - .072));
  float legs = min(capsule(p, float3(.115, .9, 0), float3(.135, .5, .0), .135, .112), capsule(p, float3(-.115, .9, 0), float3(-.14, .5, -.05), .135, .112));
  legs = min(legs, min(capsule(p, float3(.135, .5, 0), float3(.14, .16, .03), .112, .095), capsule(p, float3(-.14, .5, -.05), float3(-.145, .16, -.08), .112, .095)));
  body = blend(blend(body, limbs, .045), legs, .05) + crease;
  float pack = box(p - float3(0, 1.27, .235), float3(.2, .3, .085)) - .03; pack = min(pack, box(p - float3(0, 1.0, .25), float3(.13, .07, .05)) - .02);
  float boots = min(box(p - float3(.145, .065, -.03), float3(.052, .045, .125)) - .022, box(p - float3(-.15, .065, -.14), float3(.052, .045, .125)) - .022);
  return min(min(d, body * .8), min(pack, boots)) * .95;
}
// The rocket on its mount, and the tower that serves it.
static Hit pad(float3 p) {
  Hit h = { 1e4, ROCKET }; float3 q = p - float3(0, 0, -17); float bound = box(q - float3(1.6, 11.6, 0), float3(5.2, 12., 3.)); if (bound > 1.5) { h.d = bound; return h; }
  float core = rod(q, 1.22, 2.4, 16.), nose = length(float3(q.x, max(q.y - 19.2, 0.) * .46, q.z)) - 1.52; nose = max(nose, 16.6 - q.y) * .62;
  h.d = min(core, min(cone(q, 1.22, 1.52, 15.9, 16.7), nose));
  float3 b = float3(abs(q.x) - 1.86, q.y, q.z); h.d = min(h.d, min(rod(b, .6, 2., 10.4), cone(b, .6, .06, 10.4, 12.4)));
  float bells = min(cone(b, .5, .28, 1.35, 2.), cone(float3(abs(q.x) - .5, q.y, abs(q.z) - .5), .44, .24, 1.5, 2.4)); h = pick(h, bells, STEEL);
  h = pick(h, max(box(q - float3(0, .65, 0), float3(3.1, .65, 2.2)), -box(q - float3(0, 1., 0), float3(1.4, 1., 3.))), CONCRETE);
  float3 t = q - float3(4.7, 0, -.5); float2 a = abs(t.xz); float shell = max(a.x, a.y) - 1.25;                                // Lattice: four legs, a ring at each floor, cross braces.
  if (shell > .6) h = pick(h, shell, STEEL);
  else {
    float leg = max(max(abs(a.x - 1.1), abs(a.y - 1.1)) - .09, t.y - 22.5), y = (fract(t.y / 2.5) - .5) * 2.5;
    float ring = max(max(abs(max(a.x, a.y) - 1.1) - .06, abs(y) - .07), t.y - 22.5), along = a.x > a.y ? t.z : t.x;
    float brace = max(max(abs(max(a.x, a.y) - 1.1) - .04, abs(abs(along) - abs(y) * .88) * .75 - .04), t.y - 22.5);
    h = pick(h, min(leg, min(ring, brace)), STEEL); h = pick(h, max(max(a.x, a.y) - 1.1, abs(y) - .025), STEEL);
  }
  float3 arm = q - float3(2.6, 0, 0); h = pick(h, min(box(arm - float3(0, 14.6, 0), float3(1.35, .16, .3)), box(arm - float3(0, 8.8, 0), float3(1.35, .13, .26))), STEEL);
  return h;
}
// A crew capsule on its stand, on the left, and a satellite in its foil, on the right.
static Hit hardware(float3 p) {
  Hit h = { 1e4, STEEL };
  float3 q = p - float3(-10.4, 0, 12.5); float near = box(q - float3(0, 2.3, 0), float3(2.4, 2.5, 2.4));
  if (near > 1.) h.d = near;
  else {
    h.d = max(cone(q, 1.95, .82, 1.75, 4.1), -box(float3(abs(q.x) - .62, q.y - 3.1, q.z - 1.35), float3(.2, .22, .3))); h.m = ROCKET;
    h = pick(h, max(length((q - float3(0, 1.75, 0)) / float3(1, .22, 1)) - 1.95, q.y - 1.75) * .3, SOLAR); h = pick(h, rod(q, .62, 4.1, 4.4), STEEL);
    float turn = round(atan2(q.z, q.x) / 1.0472) * 1.0472; float2 c = float2(cos(turn), sin(turn)); float3 l = float3(dot(q.xz, c), q.y, dot(q.xz, float2(-c.y, c.x)));
    h = pick(h, capsule(l, float3(2.1, .05, 0), float3(1.55, 1.5, 0), .06, .06), STEEL); h = pick(h, max(abs(length(q.xz) - 1.9) - .07, abs(q.y - 1.1) - .07), STEEL);
  }
  q = p - float3(10.4, 0, 12.); near = box(q - float3(0, 2.6, 0), float3(2.3, 2.8, 1.9)); if (near > 1.) return pick(h, near, STEEL);
  float ca = .88, sa = .47; q.xz = float2(ca * q.x - sa * q.z, sa * q.x + ca * q.z);
  h = pick(h, box(q - float3(0, 2.7, 0), float3(.82, 1.05, .78)) - .03, FOIL);
  float3 w = float3(abs(q.x) - 1.12, q.y - 2.7, q.z); for (int i = 0; i < 3; i++) h = pick(h, box(w - float3(i * .13, 0, 0), float3(.025, 1.2, .72)), SOLAR);
  float3 dish = q - float3(0, 4.75, 0); float bowl = abs(length(dish - float3(0, 1.1, 0)) - 1.5) - .02; h = pick(h, max(bowl, dish.y + .08) , ROCKET); h = pick(h, capsule(dish, float3(0, -1., 0), float3(0, .28, 0), .09, .04), STEEL);
  h = pick(h, max(abs(max(abs(q.x), abs(q.z)) - .95) - .06, abs(q.y - 1.45) - .07), STEEL); float2 f = abs(abs(q.xz) - .95) ; h = pick(h, max(max(f.x, f.y) - .06, q.y - 1.45), STEEL);
  return h;
}
static Hit scene(float3 p, uint plate) {
  Hit h = { p.y, FLOOR };
  float ax = abs(p.x);
  // The far wall, with its opening and window recesses.
  float wall = max(p.z, -p.z - 2.);
  float gate = max(ax - GATE, p.y - DOOR);
  wall = max(wall, -gate);
  if (plate != BLANK && p.z < .6 && p.z > -1.8 && p.y > FIRST - 1.6) {
    float2 q = abs(p.xy - center(cell(p.xy))) - PANE;
    wall = max(wall, -max(max(q.x, q.y), -(p.z + .42)));
    // Thin steel lining, proud of the concrete.
    float line = max(max(q.x, q.y) - .045, -max(q.x, q.y)); h = pick(h, max(line, abs(p.z + .18) - .24), STEEL);
    if (plate == WINDOWS) h = pick(h, max(max(q.x, q.y), abs(p.z + .40) - .012), PANEL);
    else h = pick(h, max(max(q.x, q.y), abs(p.z + .13) - .015) , SHUTTER);
  }
  h = pick(h, wall, CONCRETE);
  // A steel portal around the door. Outside are the pad and the lit haze behind it.
  float portal = max(max(ax - GATE - .38, p.y - DOOR - .5), -gate); h = pick(h, max(portal, abs(p.z - .1) - .3), STEEL);
  h = pick(h, p.z + 60., GLOW); if (p.z < 1.5) { Hit o = pad(p); h = pick(h, o.d, o.m); }
  if (p.z > 6. && p.z < 19. && ax < 15.) { Hit o = hardware(p); h = pick(h, o.d, o.m); } else h.d = min(h.d, max(max(6.2 - p.z, p.z - 18.8), max(ax - 14.8, .3)));
  // Side walls with deep piers, and beams above.
  float zr = p.z - 7. - 8. * clamp(round((p.z - 7.) / 8.), 0., 9.);
  float out = -p.z - 2.; h = pick(h, max(HALF - ax, out), CONCRETE);
  h = pick(h, box(float3(ax - HALF, p.y - 10., zr), float3(2.1, 12., .75)) , CONCRETE);
  h = pick(h, max(HIGH - p.y, out), CONCRETE);
  h = pick(h, box(float3(p.x, p.y - HIGH, zr), float3(HALF, 1.5, .55)), CONCRETE);
  // Service ducts along both sides.
  h = pick(h, length(float2(ax - HALF + 1.2, p.y - 15.2)) - .42, STEEL);
  h = pick(h, length(float2(ax - HALF + .75, p.y - 14.1)) - .2, STEEL);
  h = pick(h, box(float3(ax - 3.35, p.y, 0), float3(.055, .012, 1e4)), RAIL);
  h = pick(h, astronaut(p - float3(0, 0, 9.5)), SUIT);
  return h;
}
static bool march(float3 o, float3 d, float far, uint plate, thread float &t, thread int &m) {
  t = .002; float last = 0, stride = 0, relax = 1.35;
  for (int i = 0; i < 160; i++) {
    Hit h = scene(o + d * t, plate);
    if (relax > 1. && h.d + last < stride) { t -= stride - last; stride = last; relax = 1.; continue; } // Too far: go back to the safe place.
    if (h.d < .0004 + t * .0003) { m = h.m; return true; }
    last = h.d; stride = h.d * relax; t += stride; if (t > far) break;
  }
  return false;
}
static float3 normal(float3 p, uint plate, float e) { float2 k = float2(1, -1); return normalize(k.xyy * scene(p + k.xyy * e, plate).d + k.yyx * scene(p + k.yyx * e, plate).d + k.yxy * scene(p + k.yxy * e, plate).d + k.xxx * scene(p + k.xxx * e, plate).d); }

struct Surface { float3 albedo, n; float spec, rough; };
static float relief(float2 u) { // Boards that the concrete was cast against, and its panel joints and tie holes.
  float plank = floor(u.y / .19), g = abs(fract(u.y / .19) - .5) * .19;
  float h = (hash(float2(plank, floor(u.x / 5.7))) - .5) * .006 - .004 * smoothstep(.089, .095, g) + .0025 * fbm(float2(u.x * 1.4, u.y * 34.), 3);
  float2 joint = abs(fract(u / float2(2.85, 3.9)) - .5) * float2(2.85, 3.9); h -= .02 * smoothstep(1.408, 1.418, joint.x) + .02 * smoothstep(1.933, 1.943, joint.y);
  float2 hole = (fract(u / float2(1.425, 1.3)) - .5) * float2(1.425, 1.3); h -= .02 * smoothstep(.032, .022, length(hole));
  return h;
}
static Surface material(float3 p, float3 n, int m) {
  Surface s = { float3(.3), n, 0, 1 };
  if (m == CONCRETE) {
    float2 u = abs(n.z) > .6 ? p.xy : abs(n.x) > .6 ? p.zy : p.xz;
    float plank = hash(float2(floor(u.y / .19), floor(u.x / 5.7))), cloud = fbm(u * .33, 5), fine = fbm(u * 9., 4);
    float run = fbm(float2(u.x * 2.6, u.y * .16), 5), damp = smoothstep(.42, .75, run) * smoothstep(20., 3., p.y);
    float v = .30 + .07 * (plank - .5) + .22 * (cloud - .5) + .1 * (fine - .5) - .16 * damp;
    v *= mix(.55, 1., smoothstep(0., 1.7, p.y + .8 * (fbm(u * .8, 3) - .5)));
    s.albedo = saturate(v) * mix(float3(1., .97, .92), float3(.9, .96, 1.), cloud);
    float e = .006, a = relief(u); float2 g = float2(relief(u + float2(e, 0)) - a, relief(u + float2(0, e)) - a) / e;
    float3 tx = abs(n.x) > .6 ? float3(0, 0, 1) : float3(1, 0, 0), ty = abs(n.y) > .6 ? float3(0, 0, 1) : float3(0, 1, 0);
    s.n = normalize(n - (tx * g.x + ty * g.y) * .8); s.spec = .02 + .05 * damp; s.rough = .5;
  } else if (m == FLOOR) {
    float pool = smoothstep(.25, .75, fbm(p.xz * float2(.21, .13) + 4., 5)), grit = fbm(p.xz * 7., 4);
    float2 j = abs(fract(p.xz / float2(6.7, 6.)) - .5) * float2(6.7, 6.); float seam = smoothstep(3.325, 3.34, j.x) + smoothstep(2.975, 2.99, j.y);
    s.albedo = float3(.11, .108, .104) * (.55 + .9 * grit) * mix(.6, .42, pool) * (1. - .6 * saturate(seam));
    float worn = .35 + .65 * smoothstep(.35, .6, fbm(p.xz * 3. + 11., 4)), line = smoothstep(.02, 0., abs(abs(p.x) - 5.2) - .07);                     // Painted guide lines, and a warning strip at the door.
    s.albedo = mix(s.albedo, float3(.42, .28, .03), line * worn * .7 * step(0., p.z));
    if (abs(p.x) < 3.3 && p.z > 1. && p.z < 1.55) s.albedo = mix(s.albedo, fract((p.x + p.z) * 1.1) > .5 ? float3(.5, .33, .03) : float3(.02), worn * .85);
    s.spec = 1; s.rough = mix(.13 + .05 * grit, .06, pool);
    float2 w = float2(fbm(p.xz * float2(3., 1.1), 3), fbm(p.xz * float2(1.1, 3.) + 9., 3)) - .44; s.n = normalize(float3(w.x * mix(.02, .004, pool), 1, w.y * mix(.02, .004, pool)));
  } else if (m == STEEL || m == RAIL) { float r = fbm(p.xy * 3. + p.z, 4); s.albedo = mix(float3(.1, .105, .11), float3(.15, .085, .05), smoothstep(.55, .8, r) * .7); s.spec = .5; s.rough = .24 + .3 * r; }
  else if (m == SHUTTER) { // Rolled steel slats.
    float a = p.y * 62.; s.n = normalize(n + float3(0, .55 * cos(a), 0)); s.albedo = float3(.075, .08, .086) * (.8 + .5 * fbm(p.xy * 5., 3)); s.spec = .4; s.rough = .36; }
  else if (m == SUIT) { s.albedo = float3(.62, .61, .58) * (.8 + .3 * fbm(p.xy * 22., 3)); if (abs(p.y - 1.13) < .025 || p.y < .05) s.albedo = float3(.06); s.spec = .05; s.rough = .5; }
  else if (m == ROCKET) { // White paint with black bands, plate joints and streaks of frost.
    float turn = atan2(p.x - (p.z > 0 ? -10.4 : 0.), p.z - (p.z > 0 ? 12.5 : -17.)), joint = smoothstep(.02, .0, abs(fract(p.y / 1.55) - .5) * 1.55 - .755 + .01); bool dark = p.z < 0 && ((p.y > 14.1 && p.y < 15.9) || (p.y > 6.6 && p.y < 7.5 && fract(turn * .6366) > .5) || p.y < 3.);
    s.albedo = (dark ? float3(.035, .036, .04) : float3(.70, .71, .72)) * (.82 + .3 * fbm(float2(turn * 5., p.y * .8), 4)) * (1. - .5 * (1. - joint) * 0.); s.spec = .3; s.rough = .3; }
  else if (m == FOIL) { float3 k = float3(noise(p.xy * 9. + p.z * 5.), noise(p.yz * 9. + 7.), noise(p.xz * 9. + 3.)) + .5 * float3(noise(p.zy * 23.), noise(p.xz * 23. + 5.), noise(p.xy * 23. + 2.)) - .75; s.n = normalize(n + k * .55); s.albedo = float3(.72, .43, .13); s.spec = .9; s.rough = .26; }
  else if (m == SOLAR) { float2 c = abs(fract(p.yz * 6.) - .5); s.albedo = max(c.x, c.y) > .46 ? float3(.22) : float3(.018, .026, .06); s.spec = .6; s.rough = .22; }
  return s;
}
// How far a window is on. In the film they come on one by one as `lit` goes from 0 to 1. A plate has them all on.
static float on(float3 id, float lit) { if (lit > 1.5) return 1; float a = hash(id.xy * 11.3 + id.z * 4.7 + 8.), b = hash(id.yz * 6.1 + id.x * 2.9 + 31.); return a < .5 ? smoothstep(b * .9, b * .9 + .1, lit) : 0; }
static float3 emission(int m, float3 p, uint plate, float lit) {
  if (m == GLOW && plate == GATELIT) { // Floodlit vapor, bright and warm low down and night blue above.
    float h = p.y / 60., puff = .55 + .9 * fbm(p.xy * .06 + 3., 5); return (float3(1., .80, .56) * 40. * exp(-h * h * 16.) * puff + float3(.20, .38, .74) * 7. * exp(-h * 1.6)) * exp(-p.x * p.x * .0007); }
  if (m == PANEL) { float2 c = p.xy - center(cell(p.xy)); float3 id = cell(p.xy); float r = hash(id.xy * 7.3 + id.z * 3.1 + 20.), r2 = hash(id.yz * 5.7 + id.x * 9.2 + 50.);
    float drop = mix(-.1, .62, r2), slat = .5 + .5 * sin(p.y * 118.), blind = c.y > drop ? .30 + .22 * slat : 1.;                  // A blind, pulled down to its own height.
    float lamp = exp(-7. * length((c - float2((r - .5) * .7, .42)) * float2(1., 1.3))), room = .34 + .5 * smoothstep(-.7, .6, c.y) + 1.9 * lamp;
    float mull = smoothstep(.016, .024, abs(c.x)) * smoothstep(.016, .024, abs(c.y - .24));
    return mix(float3(1., .60, .27), float3(1., .74, .45), r) * 3.4 * (.7 + .6 * r2) * room * blind * mull * on(id, lit); }
  return 0;
}
// The cold light: a slot in the roof that rakes the far wall, and two more down the hall.
static float3 skylight(float3 p) { return p.y > HIGH - .01 && ((p.z > 1.2 && p.z < 3.2 && abs(p.x) < 23.) || (p.z > 26. && p.z < 28. && abs(p.x) < 21.)) ? float3(.50, .74, 1.) * (p.z < 4. ? 9. : 3.2) : float3(0); }

static float3 lights(float3 p, float3 n, float3 v, Surface s, uint plate, float lit, thread Rng &rng, bool fog) {
  float3 q, ln, le; float area; float2 u = rng.two(); bool open = false;
  if (plate == GATELIT) {
    if (p.z < -.4) { // Outside: two banks of floodlights, out of sight behind the wall, and the lit vapor.
      if (rng.next() < .6) { bool left = u.x < .5; q = float3(left ? -15. : 13., left ? 3. : 9., -5.); float3 l = q - p; float r2 = dot(l, l), r = sqrt(r2); l /= r; float cs = fog ? 1 : saturate(dot(s.n, l)), t; int m; if (cs <= 0 || march(p + (fog ? 0 : n * .004), l, r, plate, t, m)) return 0;
        return (left ? float3(1., .86, .68) * 5200. : float3(.72, .86, 1.) * 2600.) / r2 * cs * (fog ? 1 / (4 * PI) : 1 / PI) * (fog ? float3(1) : s.albedo) / .3; }
      q = float3((u.x * 2 - 1) * 34., u.y * 40., -59.9); ln = float3(0, 0, 1); area = 68. * 40. / .4; le = emission(GLOW, q, plate, lit);
    } else { // Inside: whatever is seen through the door.
      q = float3((u.x * 2 - 1) * GATE, u.y * u.y * DOOR, -.4); float3 l = q - p; float r2 = dot(l, l); l /= sqrt(r2); float cs = fog ? 1 : dot(n, l), t; int m; if (cs <= 0 || l.z > -.02) return 0;
      if (!march(p + (fog ? 0 : n * .004), l, 200., plate, t, m) || m != GLOW) return 0;
      ln = float3(0, 0, 1); area = 2 * GATE * DOOR * 2. * max(u.y, .002); le = emission(GLOW, p + l * t, plate, lit); open = true;
    }
  }
  else if (plate == WINDOWS) {
    float3 c = float3(floor(rng.next() * 6) - 3, floor(rng.next() * 3) - 1, floor(rng.next() * 6)); c.x += c.x > -.5 ? 1. : 0.; float pdf = 1. / 108;
    if (!fog && p.z < 1.) { float3 near = cell(p.xy); if (rng.next() < .6) c = near; pdf = .4 / 108 + (all(c == near) ? .6 : 0.); }
    q = float3(center(c) + (u * 2 - 1) * PANE, -.385); ln = float3(0, 0, 1); area = 4 * PANE.x * PANE.y / pdf; le = emission(PANEL, q, plate, lit);
  } else if (!fog && p.z > 4. && p.z < 24. && rng.next() < .3) { // Two work lights over the hardware on its stands.
    float side = p.x < 0 ? -1. : 1.; q = float3(side * 5.6, 9.5, 21.); float3 l = q - p; float r2 = dot(l, l), r = sqrt(r2), t; int m; l /= r;
    float3 aim = normalize(float3(side * 10.4, 2.2, 12.) - q); float cone = smoothstep(.90, .965, dot(-l, aim)), cs = dot(n, l); if (cone <= 0 || cs <= 0 || march(p + n * .004, l, r, plate, t, m)) return 0;
    float3 k = normalize(l + v); float a = max(s.rough * s.rough, .02), a2 = a * a, nh = saturate(dot(s.n, k)), g = nh * nh * (a2 - 1) + 1;
    return float3(1., .90, .76) * 620. / .3 * cone / r2 * (s.albedo / PI * saturate(dot(s.n, l)) + (s.spec < 1 ? s.spec * mix(float3(1), s.albedo * 1.4, step(.85, s.spec)) * a2 / (PI * g * g) * .25 * cs : float3(0)));
  } else { float whole = !fog && p.z > 4. && p.z < 24. ? .7 : 1.; bool near = rng.next() < .65; q = near ? float3((u.x * 2 - 1) * 23., HIGH - .012, 1.2 + 2. * u.y) : float3((u.x * 2 - 1) * 21., HIGH - .012, 26. + 2. * u.y); ln = float3(0, -1, 0); area = (near ? 92. / .65 : 84. / .35) / whole; le = skylight(float3(q.x, HIGH, q.z)); }
  float3 l = q - p; float r2 = dot(l, l), r = sqrt(r2); l /= r;
  float cl = dot(-l, ln), cs = fog ? 1 : dot(n, l); if (cl <= 0 || cs <= 0) return 0;
  float t; int m; if (!open && march(p + (fog ? 0 : n * .004), l, r - .03, plate, t, m) && t < r - .05) return 0;
  float3 f;
  if (fog) { float g = .55, c = dot(-v, l); f = (1 - g * g) / (4 * PI * pow(1 + g * g - 2 * g * c, 1.5)); }
  else { float3 h = normalize(l + v); float a = max(s.rough * s.rough, .003), a2 = a * a, nh = saturate(dot(s.n, h)), k = nh * nh * (a2 - 1) + 1; float ns = saturate(dot(s.n, l));
    f = s.albedo / PI * ns / max(cs, .05); if (s.rough > .2 && s.spec > 0 && s.spec < 1) f += s.spec * a2 / (PI * k * k) * .25 * ns / max(cs, .05); }
  return le * f * cs * cl * area / r2 * exp(-r * .0075);
}
// What the denoiser wants to know about the first thing that a ray meets.
struct Guide { float3 p, n, diffuse, mirror; float rough, reach; };

static float3 follow(float3 o, float3 d, uint plate, float lit, thread Rng &rng, thread Guide &g) {
  float3 light = 0, w = 1; bool seen = true, first = false; float extinct = .0075, t; int m;
  for (int bounce = 0; bounce < 6; bounce++) {
    if (!march(o, d, 160, plate, t, m)) break;
    if (first) { g.reach = t; first = false; }
    if (bounce == 0) { // One forced event in the haze, drawn nearest to where the light is.
      float3 lc = plate == GATELIT ? float3(0, 6, o.z < 0 ? -10. : 0.) : plate == WINDOWS ? float3(0, 12, 0) : float3(0, 17, 2.2);
      float along = dot(lc - o, d), away = max(length(lc - o - d * along), .8), a = atan((0 - along) / away), b = atan((t - along) / away), th = mix(a, b, rng.next());
      float s = along + away * tan(th), pdf = away / ((b - a) * (away * away + (s - along) * (s - along))); float3 q = o + d * s;
      float thick = extinct * (.35 + 1.5 * fbm(q.xy * .22 + q.z * .1, 4)) * (1. + 1.4 * exp(-q.y * .5));
      Surface none = {}; light += thick * exp(-s * extinct) / pdf * lights(q, 0, -d, none, plate, lit, rng, true);
    }
    w *= exp(-t * extinct); float3 p = o + d * t;
    if (seen) { light += min(w * emission(m, p, plate, lit), bounce > 1 ? 5. : 60.); if (plate < GATELIT) light += w * skylight(p); }
    if (bounce == 0) g = { p, float3(0, 0, 1), float3(1), float3(0), 1, 0 };
    if (m == GLOW || m == PANEL) break;
    float3 n = normal(p, plate, m == SUIT ? .003 : .001); if (dot(n, d) > 0) n = -n;
    Surface s = material(p, n, m); if (dot(s.n, d) > -.02) s.n = n;
    // The floor and wet steel either mirror the light or scatter it.
    float fres = .04 + .96 * pow(1 - saturate(dot(s.n, -d)), 5.); float mirror = s.spec >= 1 ? fres : 0;
    if (bounce == 0) { g = { p, s.n, s.albedo, float3(s.spec >= 1 ? fres : .04 * s.spec), s.rough, 0 }; first = mirror > 0; }
    p += n * .003;
    if (rng.next() < mirror) {
      float2 r = rng.two(); float a = s.rough * s.rough, ct = sqrt((1 - r.x) / (1 + (a * a - 1) * r.x)), st = sqrt(1 - ct * ct); float3 tx = normalize(cross(s.n, float3(0, 0, 1) + float3(.01))), ty = cross(s.n, tx);
      d = reflect(d, normalize(tx * st * cos(2 * PI * r.y) + ty * st * sin(2 * PI * r.y) + s.n * ct)); if (dot(d, n) <= 0) break; seen = true;
    } else {
      first = false;
      light += min(w * lights(p, n, -d, s, plate, lit, rng, false), bounce ? 5. : 30.);
      float2 r = rng.two(); float z = sqrt(1 - r.x), k = sqrt(r.x); float3 tx = normalize(cross(n, abs(n.y) > .9 ? float3(1, 0, 0) : float3(0, 1, 0))), ty = cross(n, tx);
      d = normalize(tx * k * cos(2 * PI * r.y) + ty * k * sin(2 * PI * r.y) + n * z); w *= s.albedo; seen = false;
    }
    o = p; if (bounce > 2) { float keep = min(max(w.x, max(w.y, w.z)) * 1.6, .95); if (rng.next() > keep) break; w /= keep; }
  }
  light = min(light, 60.); return any(isnan(light)) ? 0 : light;
}
