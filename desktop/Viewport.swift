import SceneKit
import SwiftUI
import UniformTypeIdentifiers

struct Part: Sendable {
  let name: String
  let points, normals: Data
  let extent: SIMD3<Float>
  var count: Int { points.count / 36 }
  static func load(_ file: URL) throws -> Part {
    let fd = open(file.path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK)
    guard fd >= 0 else { throw CocoaError(.fileReadNoPermission) }
    let input = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
    defer { try? input.close() }
    var info = stat()
    guard fstat(fd, &info) == 0, (info.st_mode & S_IFMT) == S_IFREG,
      (134...5_000_084).contains(info.st_size)
    else { throw CocoaError(.fileReadCorruptFile) }
    let worker = Process()
    let pipe = Pipe()
    worker.executableURL = URL(fileURLWithPath: "/usr/bin/sandbox-exec")
    worker.arguments = [
      "-p", "(version 1)(allow default)(deny network*)(deny file-write*)",
      Bundle.main.bundleURL.appendingPathComponent("Contents/MacOS/mesh").path,
    ]
    worker.standardInput = input
    worker.standardOutput = pipe
    try worker.run()
    let buf = pipe.fileHandleForReading.readDataToEndOfFile()
    worker.waitUntilExit()
    guard worker.terminationStatus == 0, buf.count >= 48, buf.count <= 4_800_000,
      buf.count % 48 == 0
    else { throw CocoaError(.fileReadCorruptFile) }
    var points = Data()
    var normals = Data()
    var lo = SIMD3<Float>(repeating: .infinity)
    var hi = -lo
    buf.withUnsafeBytes { (ptr: UnsafeRawBufferPointer) in
      for start in stride(from: 0, to: buf.count, by: 48) {
        for offset in [12, 24, 36] {
          for j in 0..<3 {
            let x = ptr.loadUnaligned(fromByteOffset: start + offset + 4 * j, as: Float.self)
            lo[j] = min(lo[j], x)
            hi[j] = max(hi[j], x)
          }
          normals.append(buf[start..<(start + 12)])
        }
        points.append(buf[(start + 12)..<(start + 48)])
      }
    }
    return Part(name: file.lastPathComponent, points: points, normals: normals, extent: hi - lo)
  }
}

private struct Orbit: NSViewRepresentable {
  let part: Part
  let wire: Bool
  func makeNSView(context: Context) -> SCNView {
    let view = SCNView()
    let scene = SCNScene()
    let n = part.count * 3
    func source(_ data: Data, _ semantic: SCNGeometrySource.Semantic) -> SCNGeometrySource {
      SCNGeometrySource(
        data: data, semantic: semantic, vectorCount: n, usesFloatComponents: true,
        componentsPerVector: 3, bytesPerComponent: 4, dataOffset: 0, dataStride: 12)
    }
    let elem = SCNGeometryElement(indices: Array(0..<UInt32(n)), primitiveType: .triangles)
    let geo = SCNGeometry(
      sources: [source(part.points, .vertex), source(part.normals, .normal)], elements: [elem])
    let material = SCNMaterial()
    material.lightingModel = .blinn
    material.diffuse.contents = NSColor(calibratedRed: 0.46, green: 0.72, blue: 0.85, alpha: 1)
    material.specular.contents = NSColor.gray
    material.isDoubleSided = true
    geo.materials = [material]
    view.scene = scene
    let node = SCNNode(geometry: geo)
    scene.rootNode.addChildNode(node)
    let (center, r) = node.boundingSphere
    let camera = SCNNode()
    camera.camera = SCNCamera()
    camera.camera?.fieldOfView = 48
    camera.camera?.zNear = Double(r) * 0.001
    camera.camera?.zFar = Double(r) * 200
    camera.position = SCNVector3(
      center.x + 1.55 * CGFloat(r), center.y - 1.6 * CGFloat(r), center.z + 1.52 * CGFloat(r))
    camera.look(at: center, up: SCNVector3(0, 0, 1), localFront: SCNVector3(0, 0, -1))
    scene.rootNode.addChildNode(camera)
    view.pointOfView = camera
    view.autoenablesDefaultLighting = false
    for (type, intensity, x, y, z) in [
      (SCNLight.LightType.ambient, 210.0, 0.0, 0.0, 1.0), (.directional, 920.0, -0.6, -0.4, 1.0),
      (.directional, 450.0, 0.6, 1.0, 0.3),
    ] {
      let lamp = SCNNode()
      lamp.light = SCNLight()
      lamp.light?.type = type
      lamp.light?.intensity = CGFloat(intensity)
      lamp.position = SCNVector3(x, y, z)
      lamp.look(at: SCNVector3Zero)
      scene.rootNode.addChildNode(lamp)
    }
    view.allowsCameraControl = true
    view.defaultCameraController.target = center
    view.backgroundColor = NSColor(calibratedWhite: 0.09, alpha: 1)
    view.antialiasingMode = .multisampling4X
    return view
  }
  func updateNSView(_ view: SCNView, context: Context) {
    view.scene?.rootNode.childNodes.first?.geometry?.firstMaterial?.fillMode = wire ? .lines : .fill
  }
}
struct Viewport: View {
  @State var file: URL?
  @State private var part: Part?
  @State private var wire = false
  @State private var reset = 0
  @State private var load = 0
  @State private var error = ""
  var body: some View {
    VStack(alignment: .leading, spacing: 16) {
      HStack {
        Text("3D inspection").font(.title.bold())
        Spacer()
        Button("Open binary STL") {
          let panel = NSOpenPanel()
          panel.allowedContentTypes = [UTType(filenameExtension: "stl") ?? .data]
          if panel.runModal() == .OK {
            file = panel.url
            load += 1
          }
        }
        Toggle("Wireframe", isOn: $wire).toggleStyle(.button)
        Button("Reset view") { reset += 1 }
      }
      if let part {
        Orbit(part: part, wire: wire).id(reset).clipShape(RoundedRectangle(cornerRadius: 6))
        Text(
          part.name + "    /    " + String(part.count) + " triangles    /    "
            + String(format: "%.2f × %.2f × %.2f", part.extent.x, part.extent.y, part.extent.z)
            + " model units"
        ).monospacedDigit()
        Text("Drag to orbit   ·   Scroll to zoom   ·   STL has no unit metadata").foregroundStyle(
          .secondary)
      } else {
        ContentUnavailableView(
          "Inspect a part", systemImage: "cube",
          description: Text(
            "Binary STL up to 100,000 triangles. Geometry is decoded in a separate local process."))
      }
      if !error.isEmpty { Text(error).foregroundStyle(.orange) }
    }.padding(24).task(id: reset) {
      guard let file else { return }
      error = ""
      do {
        let value = try await Task.detached { try Part.load(file) }.value
        if !Task.isCancelled {
          part = value
          reset += 1
        }
      } catch {
        if !Task.isCancelled {
          self.error =
            "Could not load " + file.lastPathComponent + ". Check format, dimensions and file size."
        }
      }
    }
  }
}
