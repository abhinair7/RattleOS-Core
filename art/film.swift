// Films the hall on this Mac's graphics chip: film WIDTH SAMPLES FROM TO STEP SETTLE PART | ffmpeg -f rawvideo -pix_fmt rgba -s WIDTHxHEIGHT ...
// It renders at 1/PART of the size, 2 or 3. MetalFX, which is part of macOS 26, takes the noise out and makes up the rest.
import Foundation
import Metal
import MetalFX
import MetalPerformanceShaders
import simd
struct Camera { var eye, right, up, ahead: SIMD3<Float>; var lens, shift: SIMD2<Float>; var aperture, focus: Float; var pad = SIMD2<Float>(0, 0) }  // The padding matches Metal's layout.
struct Shot { var now, before: Camera; var jitter: SIMD2<Float>; var size: SIMD2<UInt32>; var row, seed, samples: UInt32; var lit, gate, exposure, grain, time: Float }
let args = CommandLine.arguments, wide = Int(args[1])!, samples = Int(args[2])!, from = Int(args[3])!, to = Int(args[4])!, step = Int(args[5])!, settle = args.count > 6 ? Int(args[6])! : 12
let part = args.count > 7 ? Int(args[7])! : 2
let rate = 24, length = 216, high = Int((Double(wide) / 2.39 / 6).rounded()) * 6, w = wide / part, h = high / part

// Where the camera is and what it looks at, second by second. It ends on the frame that the desktop begins with.
struct Key { var at: Float; var eye, aim: SIMD3<Float>; var lens, rise, focus, open: Float }
let keys = [
    Key(at: 0.0, eye: [-2.7, 0.30, 13.8], aim: [1.5, 3.6, -17], lens: 0.98, rise: 0, focus: 5.0, open: 0.011),
    Key(at: 2.4, eye: [-1.4, 0.55, 13.4], aim: [0.8, 6.5, -17], lens: 1.05, rise: 0, focus: 4.2, open: 0.004),
    Key(at: 4.6, eye: [1.9, 1.60, 17.5], aim: [0, 8.5, -17], lens: 1.12, rise: 0.0, focus: 9.0, open: 0.007),
    Key(at: 6.6, eye: [1.6, 3.4, 30.0], aim: [0, 5.0, -17], lens: 1.26, rise: 0.08, focus: 21, open: 0.004),
    Key(at: 8.7, eye: [0, 1.75, 46.0], aim: [0, 1.75, -17], lens: 62.0 / 46, rise: 0.12654, focus: 37, open: 0),
]
func list(_ k: Key) -> [Float] { [k.eye.x, k.eye.y, k.eye.z, k.aim.x, k.aim.y, k.aim.z, k.lens, k.rise, k.focus, k.open] }
func camera(_ seconds: Float) -> Camera {
    let t = min(max(seconds, 0), keys.last!.at), i = min(keys.lastIndex { $0.at <= t }!, keys.count - 2)
    func slope(_ n: Int) -> [Float] {  // Still at the end, already moving at the start.
        if n == keys.count - 1 { return list(keys[n]).map { _ in 0 } }
        let a = keys[max(n - 1, 0)], b = keys[n + 1]; return zip(list(a), list(b)).map { ($1 - $0) / (b.at - a.at) }
    }
    let span = keys[i + 1].at - keys[i].at, u = (t - keys[i].at) / span, a = list(keys[i]), b = list(keys[i + 1]), ma = slope(i), mb = slope(i + 1)
    let v = (0..<a.count).map { n -> Float in
        let u2 = u * u, u3 = u2 * u
        return (2 * u3 - 3 * u2 + 1) * a[n] + (u3 - 2 * u2 + u) * span * ma[n] + (3 * u2 - 2 * u3) * b[n] + (u3 - u2) * span * mb[n]
    }
    let eye = SIMD3(v[0], v[1], v[2]), ahead = normalize(SIMD3(v[3], v[4], v[5]) - eye), right = normalize(cross(ahead, [0, 1, 0]))
    return Camera(eye: eye, right: right, up: cross(right, ahead), ahead: ahead, lens: [v[6], v[6] * Float(high) / Float(wide)], shift: [0, v[7]], aperture: max(v[9], 0), focus: max(v[8], 1))
}
func ease(_ a: Float, _ b: Float, _ x: Float) -> Float { let u = min(max((x - a) / (b - a), 0), 1); return u * u * (3 - 2 * u) }

let device = MTLCreateSystemDefaultDevice()!, queue = device.makeCommandQueue()!, here = URL(fileURLWithPath: args[0]).deletingLastPathComponent()
let source = try! ["hall.metal", "film.metal"].map { try String(contentsOf: here.appendingPathComponent($0), encoding: .utf8) }.joined()
let library = try! device.makeLibrary(source: source, options: nil)
func pipe(_ name: String) -> MTLComputePipelineState { try! device.makeComputePipelineState(function: library.makeFunction(name: name)!) }
let shoot = pipe("shoot"), smear = pipe("smear"), shrink = pipe("shrink"), grade = pipe("grade")
func texture(_ format: MTLPixelFormat, _ w: Int, _ h: Int, shared: Bool = false) -> MTLTexture {
    let d = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: format, width: w, height: h, mipmapped: false)
    d.usage = [.shaderRead, .shaderWrite, .renderTarget]; d.storageMode = shared ? .shared : .private; return device.makeTexture(descriptor: d)!
}
let formats: [MTLPixelFormat] = [.rgba16Float, .r32Float, .rg16Float, .rgba16Float, .rgba16Float, .rgba16Float, .r16Float, .r16Float]
let guides = formats.map { texture($0, w, h) }, clean = texture(.rgba16Float, wide, high), moved = texture(.rgba16Float, wide, high)
let small = texture(.rgba16Float, wide / 4, high / 4), glow = texture(.rgba16Float, wide / 4, high / 4), haze = texture(.rgba16Float, wide / 4, high / 4), final = texture(.rgba8Unorm, wide, high, shared: true)
let d = MTLFXTemporalDenoisedScalerDescriptor()
(d.colorTextureFormat, d.depthTextureFormat, d.motionTextureFormat, d.diffuseAlbedoTextureFormat) = (formats[0], formats[1], formats[2], formats[3])
(d.specularAlbedoTextureFormat, d.normalTextureFormat, d.roughnessTextureFormat, d.specularHitDistanceTextureFormat) = (formats[4], formats[5], formats[6], formats[7])
d.isSpecularHitDistanceTextureEnabled = true; d.outputTextureFormat = .rgba16Float; d.requiresSynchronousInitialization = true
(d.inputWidth, d.inputHeight, d.outputWidth, d.outputHeight) = (w, h, wide, high)
let fx = d.makeTemporalDenoisedScaler(device: device)!
(fx.colorTexture, fx.depthTexture, fx.motionTexture, fx.diffuseAlbedoTexture) = (guides[0], guides[1], guides[2], guides[3])
(fx.specularAlbedoTexture, fx.normalTexture, fx.roughnessTexture, fx.specularHitDistanceTexture, fx.outputTexture) = (guides[4], guides[5], guides[6], guides[7], clean)
fx.isDepthReversed = true; fx.motionVectorScaleX = 1; fx.motionVectorScaleY = 1
let near = MPSImageGaussianBlur(device: device, sigma: Float(wide) / 640), broad = MPSImageGaussianBlur(device: device, sigma: Float(wide) / 112)

func halton(_ n: Int, _ base: Int) -> Float { var f: Float = 1, r: Float = 0, i = n; while i > 0 { f /= Float(base); r += f * Float(i % base); i /= base }; return r }
func run(_ body: (MTLCommandBuffer) -> Void) { let c = queue.makeCommandBuffer()!; body(c); c.commit(); c.waitUntilCompleted(); if let e = c.error { fatalError("\(e)") } }
func pass(_ c: MTLCommandBuffer, _ p: MTLComputePipelineState, _ shot: Shot, _ t: [MTLTexture], _ w: Int, _ h: Int) {
    let e = c.makeComputeCommandEncoder()!; var s = shot; e.setComputePipelineState(p); e.setBytes(&s, length: MemoryLayout<Shot>.stride, index: 0)
    e.setTextures(t, range: 0..<t.count); e.dispatchThreads(MTLSize(width: w, height: h, depth: 1), threadsPerThreadgroup: MTLSize(width: 8, height: 8, depth: 1)); e.endEncoding()
}
var turn = 0
func frame(_ now: Camera, _ before: Camera, _ seconds: Float, reset: Bool, many: Int) {
    turn += 1; let j = SIMD2(halton(turn % 32 + 1, 2) - 0.5, halton(turn % 32 + 1, 3) - 0.5)
    var s = Shot(now: now, before: before, jitter: j, size: [UInt32(w), UInt32(h)], row: 0, seed: UInt32(turn), samples: UInt32(many),
        lit: ease(2.6, 8.4, seconds) , gate: 0.25 + 0.75 * ease(0, 1.6, seconds), exposure: ease(-0.1, 0.9, seconds), grain: 1, time: seconds)
    let rows = max(8, 12_000_000 / (w * many) / 8 * 8)  // Short bands, so that the screen stays responsive.
    for row in stride(from: 0, to: h, by: rows) { s.row = UInt32(row); run { pass($0, shoot, s, guides, w, min(rows, h - row)) } }
    let r = now.right, u = now.up, a = now.ahead, e = now.eye
    fx.worldToViewMatrix = simd_float4x4(columns: ([r.x, u.x, -a.x, 0], [r.y, u.y, -a.y, 0], [r.z, u.z, -a.z, 0], [-dot(r, e), -dot(u, e), dot(a, e), 1]))
    fx.viewToClipMatrix = simd_float4x4(columns: ([2 / now.lens.x, 0, 0, 0], [0, 2 / now.lens.y, 0, 0], [2 * now.shift.x / now.lens.x, 2 * now.shift.y / now.lens.y, 0, -1], [0, 0, 0.1, 0]))
    fx.jitterOffsetX = -j.x; fx.jitterOffsetY = -j.y; fx.shouldResetHistory = reset
    run { c in fx.encode(commandBuffer: c)
        pass(c, smear, s, [clean, guides[2], moved], wide, high); pass(c, shrink, s, [moved, small], wide / 4, high / 4)
        near.encode(commandBuffer: c, sourceTexture: small, destinationTexture: glow); broad.encode(commandBuffer: c, sourceTexture: small, destinationTexture: haze)
        pass(c, grade, s, [moved, glow, haze, final], wide, high) }
}
var bytes = [UInt8](repeating: 0, count: wide * high * 4); let start = Date()
for n in stride(from: from, to: to, by: step) {
    let t = Float(n) / Float(rate), now = camera(t), alone = n == from || step > 1
    if alone { for k in 0..<settle { frame(now, now, t, reset: k == 0, many: samples) } }  // Let the denoiser settle.
    else { frame(now, camera(t - 1 / Float(rate)), t, reset: false, many: samples) }
    final.getBytes(&bytes, bytesPerRow: wide * 4, from: MTLRegionMake2D(0, 0, wide, high), mipmapLevel: 0); FileHandle.standardOutput.write(Data(bytes))
    FileHandle.standardError.write("frame \(n) of \(length), \(Int(Date().timeIntervalSince(start))) s\n".data(using: .utf8)!)
}
