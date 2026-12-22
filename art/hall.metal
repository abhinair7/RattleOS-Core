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

static float soft(float3 p, float3 b, float r) { return box(p, b - r) - r; }
static float astronaut(float3 p) {
  if (length(p - float3(0, .95, 0)) > 1.7) return length(p - float3(0, .95, 0)) - 1.35;
  p.x -= .02 * sin(p.y * 2.);
  float d = length((p - float3(.01, 1.70, -.02)) / float3(1, 1.04, 1.06)) - .172;                                          // Helmet, with its visor cover and neck ring.
  d = min(d, max(length((p - float3(.01, 1.70, -.035)) / float3(1, 1.02, 1.08)) - .186, .05 + p.z * .8 - (p.y - 1.72) * .5));
  d = min(d, length(float2(length(p.xz - float2(.01, -.01)) - .135, p.y - 1.535)) - .024);
  float3 q = p; q.z *= 1.2;
  float body = blend(capsule(q, float3(0, 1.02, 0), float3(0, 1.34, 0), .2, .225), capsule(q, float3(-.2, 1.42, 0), float3(.2, 1.42, 0), .115, .115), .12);
  body = blend(body, capsule(q, float3(-.08, .95, 0), float3(.08, .95, 0), .175, .175), .12);
  float limbs = min(capsule(p, float3(.28, 1.41, 0), float3(.385, 1.12, .03), .122, .102), capsule(p, float3(-.28, 1.41, 0), float3(-.4, 1.13, .04), .122, .102));
  limbs = min(limbs, min(capsule(p, float3(.385, 1.12, .03), float3(.375, .87, -.07), .1, .078), capsule(p, float3(-.4, 1.13, .04), float3(-.39, .87, -.03), .1, .078)));
  float gloves = min(capsule(p, float3(.375, .83, -.08), float3(.35, .73, -.11), .07, .052), capsule(p, float3(-.39, .83, -.04), float3(-.37, .73, -.07), .07, .052));
  gloves = min(gloves, min(length(float2(length(p.xz - float2(.375, -.07)) - .075, p.y - .865)) - .016, length(float2(length(p.xz - float2(-.39, -.03)) - .075, p.y - .865)) - .016));
  float legs = min(capsule(p, float3(.12, .9, 0), float3(.15, .5, -.01), .155, .128), capsule(p, float3(-.12, .9, 0), float3(-.155, .5, -.05), .155, .128));
  legs = min(legs, min(capsule(p, float3(.15, .5, -.01), float3(.155, .17, .03), .126, .108), capsule(p, float3(-.155, .5, -.05), float3(-.16, .17, -.08), .126, .108)));
  // The suit gathers into folds, tightest at the elbows, waist and knees.
  float tight = exp(-abs(p.y - 1.12) * 7.) + exp(-abs(p.y - .5) * 6.) + .6 * exp(-abs(p.y - .93) * 9.);
  float fold = (.0018 + .0046 * tight) * sin(p.y * 58. + 4. * sin(p.x * 8. + p.z * 6.) + 2.5 * noise(p.xy * 9.)) + .012 * (noise(p.xy * 7. + p.z * 4.) - .5);
  body = blend(blend(body, limbs, .06), legs, .07) + fold;
  float pack = soft(p - float3(0, 1.30, .27), float3(.235, .335, .125), .085); pack = blend(pack, soft(p - float3(0, 1.0, .27), float3(.17, .09, .1), .06), .03);
  pack = max(pack, -(abs(p.y - 1.17) - .006 + step(p.z, .39)) - .004); pack = min(pack, soft(p - float3(0, 1.665, .29), float3(.12, .035, .07), .03));
  float side = abs(p.x); pack = min(pack, capsule(float3(side, p.yz), float3(.2, 1.56, .22), float3(.17, 1.47, -.12), .026, .026));              // Shoulder straps.
  float3 h1 = float3(side - .285, p.y - 1.13, p.z - .13); pack = min(pack, max(length(float2(length(h1.yz) - .15, h1.x)) - .019, -p.z + .02)); // Hoses.
  float boots = min(soft(p - float3(.16, .085, -.03), float3(.082, .085, .165), .06), soft(p - float3(-.165, .085, -.14), float3(.082, .085, .165), .06));
  return min(min(d, body * .78), min(min(pack, gloves), boots)) * .93;
}
// The rocket on its mount, and the tower that serves it.
static Hit pad(float3 p) {
  Hit h = { 1e4, ROCKET }; float3 q = p - float3(0, 0, -17); float bound = box(q - float3(1.6, 11.6, 0), float3(5.2, 12., 3.)); if (bound > 1.5) { h.d = bound; return h; }
  float turn = atan2(q.x, q.z), rib = .012 * smoothstep(.35, .5, abs(fract(turn * 9.549) - .5)) * step(12.6, q.y) * step(q.y, 14.);         // Stringers between the stages.
  float core = rod(q, 1.22, 2.4, 16.) - rib, nose = length(float3(q.x, max(q.y - 19.2, 0.) * .46, q.z)) - 1.52; nose = max(nose, 16.6 - q.y) * .62;
  h.d = min(core, min(cone(q, 1.22, 1.52, 15.9, 16.7), nose));
  float3 b = float3(abs(q.x) - 1.86, q.y, q.z); h.d = min(h.d, min(rod(b, .6, 2., 10.4), cone(b, .6, .06, 10.4, 12.4)));
  // Flanges at the joints, cable ducts up the side, struts to the boosters and small vent housings.
  float flange = 1e3; for (int i = 0; i < 5; i++) { float at = i == 0 ? 2.5 : i == 1 ? 6. : i == 2 ? 12.6 : i == 3 ? 14. : 15.9; flange = min(flange, max(length(q.xz) - 1.262, abs(q.y - at) - .05)); }
  h.d = min(h.d, flange); float2 du = float2(abs(q.x) - .62, q.z - 1.08); h.d = min(h.d, max(max(abs(du.x) - .07, abs(du.y) - .1), abs(q.y - 8.4) - 5.6));
  h.d = min(h.d, max(max(abs(q.x - .1) - .045, abs(q.z - 1.24) - .05), abs(q.y - 6.) - 3.4)); h = pick(h, max(length(b.xz) - .632, min(min(abs(q.y - 2.2), abs(q.y - 5.4)), min(abs(q.y - 9.), abs(q.y - 10.4))) - .035), ROCKET);
  h.d = min(h.d, box(float3(abs(b.x + .02) - .5, abs(q.y - 7.2) - 1.7, q.z - .35), float3(.05, .22, .05)) - .02);
  float2 st = float2(length(float2(q.y - 9.6 - (abs(q.x) - 1.2) * .5, abs(q.z) - .28)), 0); h = pick(h, max(st.x - .05, abs(abs(q.x) - 1.3) - .28), STEEL);
  float bells = min(max(cone(b, .52, .24, 1.3, 2.05), -cone(b, .48, .2, 1.2, 1.9)) - .012 * step(.5, fract(q.y * 9.)), max(cone(float3(abs(q.x) - .5, q.y, abs(q.z) - .5), .45, .2, 1.4, 2.45), -cone(float3(abs(q.x) - .5, q.y, abs(q.z) - .5), .41, .16, 1.3, 2.3))); h = pick(h, bells, STEEL);
  h = pick(h, max(box(q - float3(0, .65, 0), float3(3.1, .65, 2.2)), -box(q - float3(0, 1., 0), float3(1.4, 1., 3.))), CONCRETE);
  float3 t = q - float3(4.7, 0, -.5); float2 a = abs(t.xz); float shell = max(a.x, a.y) - 1.25;                                // Lattice: four legs, a ring at each floor, cross braces.
  if (shell > .6) h = pick(h, shell, STEEL);
  else {
    float leg = max(max(abs(a.x - 1.1), abs(a.y - 1.1)) - .09, t.y - 22.5), y = (fract(t.y / 2.5) - .5) * 2.5;
    float ring = max(max(abs(max(a.x, a.y) - 1.1) - .06, abs(y) - .07), t.y - 22.5), along = a.x > a.y ? t.z : t.x;
    float brace = max(max(abs(max(a.x, a.y) - 1.1) - .04, abs(abs(along) - abs(y) * .88) * .75 - .04), t.y - 22.5);
    h = pick(h, min(leg, min(ring, brace)), STEEL); h = pick(h, max(max(a.x, a.y) - 1.1, abs(y) - .025), STEEL);
  }
  // Hoses that hang from the tower to the rocket.
  float sag = (q.x - 1.2) * (3.5 - q.x); float hose = 1e3; for (int i = 0; i < 3; i++) hose = min(hose, length(float2(q.y - (5.2 + i * 3.6) + .55 * sag, q.z - .3 + i * .22)) - .055); h = pick(h, max(hose * .6, abs(q.x - 2.35) - 1.2), STEEL);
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
  if (p.z < 2.6 && p.z > -.2 && p.y > 5.2 && p.y < 8.) {
    float3 w = float3(ax - 11.9, p.y - 5.85, p.z - .62); float span = abs(w.x) - 7.9, deck = max(max(abs(w.y) - .05, abs(w.z) - .6), span);
    float rail = max(min(length(float2(w.y - 1.08, w.z - .56)), length(float2(w.y - .58, w.z - .56))) - .022, span), post = max(max(max(abs(fract(w.x / 1.58) - .5) * 1.58 - .02, abs(w.z - .56) - .02), abs(w.y - .55) - .55), span);
    float brace = max(max(abs(fract(w.x / 3.16) - .5) * 3.16 - .05, abs(w.y + .3 + (w.z + .6) * -.42 + .22) - .05), max(abs(w.z) - .6, span));
    h = pick(h, min(min(deck, rail), min(post, brace)) * .9, STEEL);
  } else h.d = min(h.d, max(max(p.z - 2.4, -p.z - .1), max(5.4 - p.y, p.y - 7.8)) + .25);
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
    float run = fbm(float2(u.x * 2.6, u.y * .16), 5), damp = smoothstep(.46, .85, run) * smoothstep(20., 3., p.y) * .7;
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
  else if (m == SUIT) {
    float3 q = p - float3(0, 0, 9.5); bool strap = q.z > .1 && abs(q.y - 1.17) < .02, pack = q.z > .15 && q.y > .88 && abs(q.x) < .25, trim = abs(q.y - .865) < .03 || q.y < .1 || length(q - float3(.01, 1.70, -.02)) < .182 && q.y > 1.53 && q.z < -.05;
    float weave = noise(p.xy * 260.) * noise(p.zy * 260.), dirt = fbm(p.xy * 14., 4) * smoothstep(1.3, .0, q.y);
    s.albedo = (pack ? float3(.60, .61, .62) : float3(.70, .685, .65)) * (.86 + .18 * weave) * (1. - .35 * dirt); s.spec = pack ? .2 : .04; s.rough = pack ? .38 : .6;
    if (abs(abs(q.x) - .19) < .018 && pack || abs(q.y - 1.27) < .028 && abs(q.x) > .27) s.albedo = float3(.62, .09, .03);
    if (strap || trim) { s.albedo = float3(.05, .052, .056); s.rough = .3; s.spec = .3; }
    if (q.y > 1.545 && !trim) { s.albedo = float3(.78, .785, .79); s.spec = .5; s.rough = .24; }
    s.n = normalize(n + .12 * float3(noise(p.xy * 90.) - .5, noise(p.zy * 90. + 4.) - .5, noise(p.xy * 90. + 9.) - .5) * (pack ? .3 : 1.)); }
  else if (m == ROCKET) { // White paint with black bands, plate joints, soot, rivets and streaks of frost.
    bool away = p.z < 0; float3 c = away ? float3(0, 0, -17.) : float3(-10.4, 0, 12.5); float booster = away && abs(p.x) > 1.3 && p.y < 12.5 ? 1. : 0.;
    float turn = atan2(p.x - c.x - booster * sign(p.x) * 1.86, p.z - c.z), wide = away ? 1.55 : .62, ring = abs(fract(p.y / wide) - .5) * wide, sector = away ? 6. : 12.;
    float seam = smoothstep(wide * .5 - .012, wide * .5 - .004, ring) + smoothstep(.492, .497, abs(fract(turn / 6.2832 * sector + .5 * floor(p.y / wide)) - .5)), rivet = smoothstep(.3, .1, length(float2(fract(turn * 22.) - .5, (ring - wide * .5 + .05) * 26.)));
    bool dark = away && ((p.y > 14.05 && p.y < 15.85) || (p.y > 6.6 && p.y < 7.5 && fract(turn * .6366) > .5) || (p.y > 12.6 && p.y < 14.) || (booster > 0 && p.y > 10.4 && p.y < 11.1) || p.y < 3.);
    float frost = away ? smoothstep(.42, .72, fbm(float2(turn * 6., p.y * .35), 5)) * smoothstep(3., 5., p.y) * smoothstep(12.8, 11., p.y) : 0., soot = away ? smoothstep(6., 2.4, p.y + 2. * fbm(float2(turn * 4., p.y * .3), 3)) : smoothstep(2.7, 1.75, p.y + .5 * fbm(float2(turn * 9., p.y), 4)) * .8;
    s.albedo = (dark ? float3(.04, .042, .047) : float3(.74, .745, .75)) * (.84 + .24 * fbm(float2(turn * 5., p.y * .8), 4)) * (1. - .6 * soot);
    s.albedo = mix(s.albedo, float3(.80, .84, .88), frost * .55); s.albedo *= 1. - .62 * saturate(seam) - .18 * rivet; s.spec = .4 * (1. - .7 * frost); s.rough = mix(.26, .7, frost) + .12 * soot;
    if (away && !dark && booster < 1 && abs(p.y - 10.8) < .9 && abs(turn) < .5) { // The mark on the hull: a rocket's outline in a ring.
      float2 e = float2(turn * 1.22, p.y - 10.8); float mk = min(abs(length(e) - .5) - .035, max(abs(e.x) - .16 * sqrt(saturate((.34 - e.y) / .7)), abs(e.y + .01) - .33)); if (mk < 0) s.albedo = float3(.03, .10, .19); } }
  else if (m == FOIL) { float3 k = float3(noise(p.xy * 9. + p.z * 5.), noise(p.yz * 9. + 7.), noise(p.xz * 9. + 3.)) + .5 * float3(noise(p.zy * 23.), noise(p.xz * 23. + 5.), noise(p.xy * 23. + 2.)) - .75; s.n = normalize(n + k * .55); s.albedo = float3(.72, .43, .13); s.spec = .9; s.rough = .26; }
  else if (m == SOLAR) { float2 c = abs(fract(p.yz * 6.) - .5); s.albedo = max(c.x, c.y) > .46 ? float3(.22) : float3(.018, .026, .06); s.spec = .6; s.rough = .22; }
  return s;
}
// How far a window is on. In the film they come on one by one as `lit` goes from 0 to 1. A plate has them all on.
static float on(float3 id, float2 lit) { if (lit.x > 1.5) return 1; float a = hash(id.xy * 11.3 + id.z * 4.7 + 8.), b = hash(id.yz * 6.1 + id.x * 2.9 + 31.); return a < .5 ? smoothstep(b * .9, b * .9 + .1, lit.x) : 0; }
static float3 emission(int m, float3 p, uint plate, float2 lit) {
  if (m == GLOW && plate == GATELIT) { // Dawn: a burning horizon, thin cloud lit from below, and night still overhead.
    float h = max(p.y, 0.) / 60., drift = lit.y * .12, cloud = smoothstep(.40, .78, fbm(float2(p.x * .022 + drift * .1, p.y * .105) + 5., 6)), wisp = fbm(float2(p.x * .05 - drift * .2, p.y * .3), 5), near = exp(-dot(p.xy - float2(4.7, 21.9), p.xy - float2(4.7, 21.9)) * .0055);
    float3 air = float3(1., .46, .17) * 21. * exp(-h * h * 26.) + float3(.95, .36, .34) * 8. * exp(-h * 6.) + float3(.07, .17, .46) * 13. * smoothstep(.12, .75, h) + float3(1., .58, .26) * 11. * near;
    return .36 * (air * (.86 + .3 * wisp) + cloud * mix(float3(1., .50, .26) * 9., float3(.30, .30, .46) * 3., saturate(h * 1.7)) * (.5 + near)); }
  if (m == PANEL) { float2 c = p.xy - center(cell(p.xy)); float3 id = cell(p.xy); float r = hash(id.xy * 7.3 + id.z * 3.1 + 20.), r2 = hash(id.yz * 5.7 + id.x * 9.2 + 50.);
    float drop = mix(-.1, .62, r2), slat = .5 + .5 * sin(p.y * 118.), blind = c.y > drop ? .30 + .22 * slat : 1.;                  // A blind, pulled down to its own height.
    float lamp = exp(-7. * length((c - float2((r - .5) * .7, .42)) * float2(1., 1.3))), room = .34 + .5 * smoothstep(-.7, .6, c.y) + 1.9 * lamp;
    float mull = smoothstep(.016, .024, abs(c.x)) * smoothstep(.016, .024, abs(c.y - .24));
    bool screens = hash(id.xy * 3.1 + id.z * 8.7 + 70.) > .72; // Some control rooms are lit by their screens.
    float2 tv = fract((c + float2(.52, .66)) * float2(2.9, 3.4)); if (screens) { float bar = step(.12, tv.x) * step(tv.x, .9) * step(.16, tv.y) * step(tv.y, .86) * step(c.y, .1); room = .22 + 1.5 * bar * (.5 + hash(floor((c + 2.) * float2(2.9, 3.4)) + id.xy)); blind = 1.; }
    return (screens ? mix(float3(.30, .56, 1.), float3(.46, .72, 1.), r2) * .6 : mix(float3(1., .60, .27), float3(1., .74, .45), r)) * 3.4 * (.7 + .6 * r2) * room * blind * mull * on(id, lit); }
  return 0;
}
// The cold light: a slot in the roof that rakes the far wall, and two more down the hall.
static float3 skylight(float3 p) { return p.y > HIGH - .01 && ((p.z > 1.2 && p.z < 3.2 && abs(p.x) < 23.) || (p.z > 26. && p.z < 28. && abs(p.x) < 21.)) ? float3(.50, .74, 1.) * (p.z < 4. ? 9. : 3.2) : float3(0); }

constant float3 SUN = float3(.0441, .1866, -.9814);
static float3 sunlight(float2 lit) { return float3(1., .56, .26) * 95. * smoothstep(.2, 4.5, lit.y); }
// Cold vapor that spills off the rocket and lies around its base.
static float vapor(float3 q, float time) {
  if (q.z > -4. || q.z < -30. || q.y > 14.) return 0; float3 u = q * float3(.55, .5, .55) + float3(time * .16, -time * .10, time * .05);
  float low = exp(-q.y * .62) * smoothstep(9., 2., abs(q.x)), jet = exp(-pow(abs(q.x + 2. + (9.4 - q.y) * .28) * 1.5, 2.) - pow((q.z + 16.) * .9, 2.)) * smoothstep(4., 9., q.y) * smoothstep(10., 9.2, q.y);
  return (low * .10 + jet * .3) * smoothstep(.34, .72, fbm(u.xy + u.z, 5));
}
static float3 lights(float3 p, float3 n, float3 v, Surface s, uint plate, float2 lit, thread Rng &rng, bool fog) {
  float3 q, ln, le; float area; float2 u = rng.two(); bool open = false;
  if (plate == GATELIT) {
    if (rng.next() < .45) { // The sun, a little wider than the real one so that its edge is soft.
      float a = 2 * PI * u.y; float3 l = normalize(SUN + (float3(1, 0, 0) * cos(a) + float3(0, 1, 0) * sin(a)) * sqrt(u.x) * .011); float cs = fog ? 1 : dot(n, l), t; int m; if (cs <= 0) return 0;
      if (p.z > 0) { float3 at = p + l * (p.z / -l.z); if (abs(at.x) > GATE || at.y > DOOR || at.y < 0) return 0; }
      if (march(p + (fog ? 0 : n * .004), l, 200., plate, t, m) && m != GLOW) return 0;
      float3 e = sunlight(lit) / .45; if (fog) { float g = .72, c = dot(-v, l); return e * (1 - g * g) / (4 * PI * pow(1 + g * g - 2 * g * c, 1.5)) * .10; }
      float3 k = normalize(l + v); float al = max(s.rough * s.rough, .02), a2 = al * al, nh = saturate(dot(s.n, k)), g = nh * nh * (a2 - 1) + 1;
      return e * (s.albedo / PI * saturate(dot(s.n, l)) + (s.spec < 1 ? s.spec * a2 / (PI * g * g) * .25 * cs : 0.)); }
    if (p.z < -.4) { // Outside: two banks of floodlights, out of sight behind the wall, and the lit vapor.
      if (rng.next() < .6) { bool left = u.x < .5; q = float3(left ? -15. : 13., left ? 3. : 9., -5.); float3 l = q - p; float r2 = dot(l, l), r = sqrt(r2); l /= r; float cs = fog ? 1 : saturate(dot(s.n, l)), t; int m; if (cs <= 0 || march(p + (fog ? 0 : n * .004), l, r, plate, t, m)) return 0;
        return (left ? float3(1., .86, .68) * 3400. : float3(.50, .72, 1.) * 800.) / r2 * cs * (fog ? 1 / (4 * PI) : 1 / PI) * (fog ? float3(1) : s.albedo) / .3 / .55; }
      q = float3((u.x * 2 - 1) * 34., u.y * 40., -59.9); ln = float3(0, 0, 1); area = 68. * 40. / .4 / .55; le = emission(GLOW, q, plate, lit);
    } else { // Inside: whatever is seen through the door.
      q = float3((u.x * 2 - 1) * GATE, u.y * u.y * DOOR, -.4); float3 l = q - p; float r2 = dot(l, l); l /= sqrt(r2); float cs = fog ? 1 : dot(n, l), t; int m; if (cs <= 0 || l.z > -.02) return 0;
      if (!march(p + (fog ? 0 : n * .004), l, 200., plate, t, m) || m != GLOW) return 0;
      ln = float3(0, 0, 1); area = 2 * GATE * DOOR * 2. * max(u.y, .002) / .55; le = emission(GLOW, p + l * t, plate, lit); open = true;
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
    return float3(1., .90, .76) * 330. / .3 * cone / r2 * (s.albedo / PI * saturate(dot(s.n, l)) + (s.spec < 1 ? s.spec * mix(float3(1), s.albedo * 1.4, step(.85, s.spec)) * a2 / (PI * g * g) * .25 * cs : float3(0)));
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

static float3 follow(float3 o, float3 d, uint plate, float2 lit, thread Rng &rng, thread Guide &g) {
  float3 light = 0, w = 1; bool seen = true, first = false; float extinct = .0075, t; int m;
  for (int bounce = 0; bounce < 6; bounce++) {
    if (!march(o, d, 160, plate, t, m)) { if (o.z + d.z * t > -4. || d.z > -.05) break; t = (-59.9 - o.z) / d.z; m = GLOW; } // Along the ground, a ray can run out of steps before the horizon.
    if (first) { g.reach = t; first = false; }
    if (bounce == 0) { // One forced event in the haze, drawn nearest to where the light is.
      float3 lc = plate == GATELIT ? float3(0, 6, o.z < 0 ? -10. : 0.) : plate == WINDOWS ? float3(0, 12, 0) : float3(0, 17, 2.2);
      float along = dot(lc - o, d), away = max(length(lc - o - d * along), .8), a = atan((0 - along) / away), b = atan((t - along) / away), th = mix(a, b, rng.next());
      float s = along + away * tan(th), pdf = away / ((b - a) * (away * away + (s - along) * (s - along))); float3 q = o + d * s;
      float thick = extinct * (.35 + 1.5 * fbm(q.xy * .22 + q.z * .1, 4)) * (1. + 1.4 * exp(-q.y * .5));
      if (q.z < -2.) thick *= .3; // Clear, cold air outside.
      if (plate == GATELIT) thick += vapor(q, lit.y);
      Surface none = {}; light += thick * exp(-s * extinct) / pdf * lights(q, 0, -d, none, plate, lit, rng, true);
    }
    w *= exp(-t * extinct); float3 p = o + d * t;
    if (seen) { light += min(w * emission(m, p, plate, lit), bounce > 1 ? 5. : 60.); if (plate < GATELIT) light += w * skylight(p); }
    if (seen && m == GLOW && plate == GATELIT) light += min(w * sunlight(lit) * 14. * smoothstep(.99982, .99992, dot(d, SUN)), 60.);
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
