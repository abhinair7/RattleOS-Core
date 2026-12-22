// The moving camera. film.swift puts this after hall.metal, in one program.
struct Camera { float3 eye, right, up, ahead; float2 lens, shift; float aperture, focus; };  // `lens` is the frame's size at 1 m.
struct Shot { Camera now, before; float2 jitter; uint2 size; uint row, seed, samples; float lit, gate, exposure, grain, time; };

static float2 place(float3 p, Camera c) { float3 r = p - c.eye; float2 u = float2(dot(r, c.right), dot(r, c.up)) / max(dot(r, c.ahead), .01); u = (u - c.shift) / c.lens; return float2(u.x + .5, .5 - u.y); }

kernel void shoot(constant Shot &s [[buffer(0)]], uint2 id [[thread_position_in_grid]],
    texture2d<float, access::write> color [[texture(0)]], texture2d<float, access::write> depth [[texture(1)]], texture2d<float, access::write> motion [[texture(2)]],
    texture2d<float, access::write> diffuse [[texture(3)]], texture2d<float, access::write> mirror [[texture(4)]], texture2d<float, access::write> normals [[texture(5)]],
    texture2d<float, access::write> rough [[texture(6)]], texture2d<float, access::write> reach [[texture(7)]]) {
  uint2 px = uint2(id.x, id.y + s.row); if (px.y >= s.size.y) return;
  Rng rng = { mixbits(px.x + px.y * s.size.x) ^ mixbits(s.seed * 7919 + 17) }; Camera c = s.now;
  float3 light = 0, dif = 0, mir = 0, nor = 0; float ro = 0, re = 0, res = 0; Guide first;
  for (uint i = 0; i < s.samples; i++) {
    float2 u = (float2(px) + .5 + s.jitter) / float2(s.size); // One exact point. The scaler smooths the edges itself, and spreading the samples breaks them up.
    float2 q = float2(u.x - .5, .5 - u.y) * c.lens + c.shift; float3 d = c.ahead + c.right * q.x + c.up * q.y;
    float2 r = rng.two(); r = i ? sqrt(r.x) * float2(cos(2 * PI * r.y), sin(2 * PI * r.y)) * c.aperture : float2(0);
    float3 o = c.eye + c.right * r.x + c.up * r.y; d = normalize(c.eye + d * c.focus - o);
    // Each kind of light in turn, in the same proportions as the page adds them.
    Guide g; uint k = i % 3; float3 one = follow(o, d, k == 0 ? SHUTTERED : k == 1 ? GATELIT : WINDOWS, float2(s.lit, s.time), rng, g);
    light += min(one * (k == 0 ? float3(.95) : k == 1 ? float3(1, .93, .84) * .085 * s.gate : float3(1, .74, .42) * 1.5), 14.) * 3.;
    if (!i) first = g; dif += g.diffuse; mir += g.mirror; nor += g.n; ro += g.rough; if (g.reach > 0) { re += g.reach; res++; }
  }
  float n = 1. / s.samples;
  color.write(float4(light * n, 1), px); depth.write(float4(.1 / max(dot(first.p - c.eye, c.ahead), .1)), px);
  float2 here = place(first.p, c), was = place(first.p, s.before); motion.write(float4((was - here) * float2(s.size), 0, 0), px);
  diffuse.write(float4(dif * n, 1), px); mirror.write(float4(mir * n, 1), px); normals.write(float4(normalize(nor + 1e-5), 1), px); rough.write(float4(ro * n), px); reach.write(float4(res > 0 ? re / res : 0), px);
}
// Half a frame of motion blur, and a small copy for the lens glow.
kernel void smear(constant Shot &s [[buffer(0)]], uint2 id [[thread_position_in_grid]], texture2d<float> clean [[texture(0)]], texture2d<float> motion [[texture(1)]], texture2d<float, access::write> out [[texture(2)]]) {
  constexpr sampler near(filter::linear, address::clamp_to_edge); float2 size = float2(out.get_width(), out.get_height()), u = (float2(id) + .5) / size;
  float2 v = motion.sample(near, u).xy / float2(s.size) * .5; float3 sum = 0; float dither = hash(float2(id)) - .5;
  for (int i = 0; i < 24; i++) sum += max(clean.sample(near, u + v * ((i + .5 + dither) / 24. - .5)).rgb, 0.);
  out.write(float4(sum / 24., 1), id);
}
kernel void shrink(uint2 id [[thread_position_in_grid]], texture2d<float> from [[texture(0)]], texture2d<float, access::write> to [[texture(1)]]) {
  constexpr sampler near(filter::linear, address::clamp_to_edge); float2 size = float2(to.get_width(), to.get_height()); float3 sum = 0;
  for (int i = 0; i < 16; i++) sum += min(from.sample(near, (float2(id) + (float2(i % 4, i / 4) + .5) / 4.) / size).rgb, 6.); to.write(float4(sum / 16., 1), id);
}
kernel void grade(constant Shot &s [[buffer(0)]], uint2 id [[thread_position_in_grid]], texture2d<float> sharp [[texture(0)]], texture2d<float> glow [[texture(1)]], texture2d<float> haze [[texture(2)]], texture2d<float, access::write> out [[texture(3)]]) {
  constexpr sampler near(filter::linear, address::clamp_to_edge); float2 size = float2(out.get_width(), out.get_height()), u = (float2(id) + .5) / size;
  float3 c = (sharp.read(id).rgb * .86 + .08 * glow.sample(near, u).rgb + .06 * haze.sample(near, u).rgb) * .8;
  float3 streak = 0; for (int i = -20; i <= 20; i++) streak += max(glow.sample(near, u + float2(i * abs(i) * .00085, 0)).rgb - 2.4, 0.) * exp(-abs(i) * .13); // An anamorphic lens draws bright points into a line.
  c = (c + streak * float3(.012, .022, .042)) * s.exposure;
  c = saturate(c * (2.51 * c + .03) / (c * (2.43 * c + .59) + .14));
  float grey = dot(c, float3(.21, .72, .07)); c = mix(float3(grey), c, 1.08); c = saturate(c * mix(float3(.95, .985, 1.09), float3(1.04, 1., .95), smoothstep(.05, .6, grey)));                 // Cool shadows, warm lights.
  float2 v = u - .5; c *= 1. - .42 * pow(length(v * float2(1., .8)) * 1.35, 3.);
  Rng rng = { mixbits(id.x + id.y * 8192) ^ mixbits(s.seed * 31 + 5) }; c = pow(c, 1 / 2.2) + (rng.next() + rng.next() - 1.) * .018 * s.grain;
  out.write(float4(saturate(c), 1), id);
}
