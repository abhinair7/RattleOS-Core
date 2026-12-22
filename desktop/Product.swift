import SwiftUI

private let copper = Color(red: 1, green: 0.65, blue: 0.33)
private let mintInk = Color(red: 0.37, green: 0.94, blue: 0.79)

struct ProductStudio: View {
  @Binding var idea: String
  let live: [Stage]
  let generating: Bool
  @Binding var dims: [Double]
  @Binding var tab: Lab
  let result: Output?
  let busy: Bool
  var review: (String) -> Void
  let submit: ([String: Any]) -> Void
  @State private var kit = "Assembly"
  @State private var angle = 33.0
  @State private var spread = 16.0
  @State private var specialists = false
  @State private var inspect = false
  private let kits = ["Assembly", "PCB", "Faceplate", "Print prep"]
  private var tools: [String] {
    switch kit {
    case "PCB": return ["KiCad"]
    case "Faceplate": return ["FreeCAD"]
    case "Print prep": return ["PrusaSlicer"]
    default: return ["KiCad", "FreeCAD", "PrusaSlicer"]
    }
  }
  func build(_ launch: Bool) {
    var q: [String: Any] = ["task": "Build", "open": launch, "kit": kit]
    for (key, value) in zip(["width", "depth", "height", "cutWidth", "cutDepth"], dims) {
      q[key] = value
    }
    submit(q)
  }
  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 18) {
        HStack {
          Text("PRODUCT   /   01").font(.caption.monospaced().bold()).tracking(2).foregroundStyle(
            copper)
          Spacer()
          Label("Local files", systemImage: "lock.shield").foregroundStyle(mintInk)
          Button("Draft CAD") { tab = .design }
          Button("Hardware AI", systemImage: "sparkles") { specialists = true }.controlSize(.large)
            .sheet(isPresented: $specialists) {
              SpecialistPanel(
                kit: kit, dims: dims, local: review, selected: kits.firstIndex(of: kit) ?? 0)
            }
        }
        HStack(alignment: .firstTextBaseline) {
          Text("Hardware studio").font(.system(size: 34, weight: .semibold, design: .rounded))
          Spacer()
          Label("Qwen 2.5 · 7B   /   Local", systemImage: "cpu").foregroundStyle(mintInk)
        }
        VStack(alignment: .leading, spacing: 12) {
          Text("DESCRIBE YOUR DEVICE").font(.caption.monospaced().bold()).tracking(2)
            .foregroundStyle(copper)
          TextField("What should it do?", text: $idea, axis: .vertical).lineLimit(2...4)
            .textFieldStyle(.plain).font(.title3).padding(12).background(
              .black.opacity(0.28), in: RoundedRectangle(cornerRadius: 8)
            ).disabled(generating)
          HStack {
            Text("1–4 wired LEDs, light or temperature sensors · 3.3 V or 5 V · 40–90 mm wide")
              .font(.callout).foregroundStyle(.secondary)
            Spacer()
            Button(generating ? "Generating…" : "Generate & check · $0") {
              submit(["task": "Idea", "idea": idea])
            }.disabled(busy || !(5...800).contains(idea.count)).buttonStyle(.borderedProminent)
              .controlSize(.large)
          }
          if !live.isEmpty {
            ForEach(live.indices, id: \.self) { i in
              HStack {
                if i == live.count - 1 && generating {
                  ProgressView().controlSize(.small)
                } else {
                  Image(
                    systemName: i == live.count - 1 && result == nil
                      ? "exclamationmark.circle" : "checkmark.circle.fill"
                  ).foregroundStyle(i == live.count - 1 && result == nil ? copper : mintInk)
                }
                Text(live[i].stage)
                Spacer()
                Text(String(format: "%.1f s", live[i].seconds)).font(.caption.monospaced())
                  .foregroundStyle(.secondary)
              }
            }
          }
          if let r = result, r.title == "Product", let values = r.dimensions, values.count == 5,
            let tracks = r.tracks, let dir = r.folder, let id = r.id,
            id.range(of: "^[a-f0-9]{32}$", options: .regularExpression) != nil,
            dir == project.appendingPathComponent(".local/studio/" + id).path
          {
            HStack {
              VStack {
                CopperPreview(
                  tracks: tracks, pads: r.pads, boardW: values[0], boardH: values[1], custom: true
                )
                .frame(height: 180)
                Text("PCB · copper").font(.caption.monospaced())
              }
              ForEach(["base", "lid"], id: \.self) { part in
                let file = URL(fileURLWithPath: dir).appendingPathComponent(part + ".stl")
                if file.resolvingSymlinksInPath() == file {
                  VStack {
                    MeshPreview(file: file).id(file).frame(height: 180)
                    Text(part.capitalized + " · STL").font(.caption.monospaced())
                  }
                }
              }
            }
            HStack {
              Button("Reveal package") {
                NSWorkspace.shared.selectFile(dir + "/product.zip", inFileViewerRootedAtPath: dir)
              }
              Button("Inspect in 3D") { tab = .viewport }
              Button("Show DRC report") {
                NSWorkspace.shared.selectFile(dir + "/drc.json", inFileViewerRootedAtPath: dir)
              }
              Spacer()
              Text("Nominal fit only · verify physical parts").font(.caption).foregroundStyle(
                .secondary)
            }
            DisclosureGroup("Rattle and Zoo decisions") {
              Text(r.rule ?? "").font(.caption.monospaced()).textSelection(.enabled)
            }
          }
        }.padding(18).background(mintInk.opacity(0.07), in: RoundedRectangle(cornerRadius: 14))
        VStack(alignment: .leading, spacing: 12) {
          HStack {
            Image(systemName: "lightbulb.led").font(.title).foregroundStyle(copper)
            VStack(alignment: .leading) {
              Text("5 V status light").font(.title3.bold())
              Text("Reference PCB  •  Printable case  •  Zoo MCP offline").foregroundStyle(
                .secondary)
            }
            Spacer()
            Button(busy ? "Working…" : "Build indicator · $0") { submit(["task": "Indicator"]) }
              .disabled(busy).controlSize(.large).buttonStyle(.borderedProminent)
          }
          if let r = result, r.title == "Indicator", let dir = r.folder, let id = r.id,
            id.range(of: "^[a-f0-9]{32}$", options: .regularExpression) != nil,
            dir == project.appendingPathComponent(".local/studio/" + id).path
          {
            HStack {
              if let tracks = r.tracks {
                VStack {
                  CopperPreview(tracks: tracks).frame(height: 195).background(
                    .black.opacity(0.28), in: RoundedRectangle(cornerRadius: 10))
                  Text("Copper   /   F.Cu").font(.caption.monospaced())
                }
              }
              ForEach(["base", "lid"], id: \.self) { part in
                let file = URL(fileURLWithPath: dir).appendingPathComponent(part + ".stl")
                if file.resolvingSymlinksInPath() == file
                  && FileManager.default.fileExists(atPath: file.path)
                {
                  VStack {
                    MeshPreview(file: file).id(file).frame(height: 195).clipShape(
                      RoundedRectangle(cornerRadius: 10))
                    Text(part.capitalized + "   /   STL").font(.caption.monospaced())
                  }
                }
              }
            }
            Text(r.text ?? "").textSelection(.enabled)
            HStack {
              Button("Show PCB and case") {
                NSWorkspace.shared.selectFile(nil, inFileViewerRootedAtPath: dir)
              }
              Button("Review design locally") {
                review(
                  "Review this unbuilt 5 V indicator. Two wire pads, 1 kΩ axial resistor, 5 mm red LED. 44 × 24 × 1.6 mm PCB on 3 mm ledges. Lid and base have no latch or strain relief. "
                    + (r.text ?? "")
                    + " List checks needed before ordering or printing. Mark unknowns.")
              }
            }
            DisclosureGroup("Inspect Rattle and MCP log") {
              Text(r.rule ?? "").font(.caption.monospaced()).textSelection(.enabled)
            }
          }
        }.padding(16).background(mintInk.opacity(0.07), in: RoundedRectangle(cornerRadius: 14))
        HStack {
          Text("Custom geometry").font(.title3.bold())
          Spacer()
          Picker("Kit", selection: $kit) { ForEach(kits, id: \.self) { Text($0) } }.labelsHidden()
            .pickerStyle(.segmented).frame(width: 355)
        }
        HStack(spacing: 0) {
          VStack(spacing: 0) {
            HStack {
              Text(kit.uppercased()).tracking(2)
              Spacer()
              Text("mm   /   AXONOMETRIC")
            }.font(.caption.monospaced()).foregroundStyle(.secondary).padding(20)
            Drawing(values: dims, kit: kit, angle: angle, gap: spread).clipped()
            HStack {
              Image(systemName: "rotate.3d")
              Slider(value: $angle, in: 5...85)
              if kit == "Assembly" {
                Image(systemName: "square.3.layers.3d")
                Slider(value: $spread, in: 0...36)
              }
              Button("Reset") {
                angle = 33
                spread = 16
              }.buttonStyle(.plain)
            }.padding(20).tint(copper)
          }.background(
            RadialGradient(
              colors: [
                Color(red: 0.15, green: 0.23, blue: 0.27),
                Color(red: 0.065, green: 0.09, blue: 0.12),
              ], center: .center, startRadius: 5, endRadius: 350))
          VStack(alignment: .leading, spacing: 14) {
            Text("Dimensions").font(.title3.bold())
            ForEach(0..<(kit == "PCB" ? 2 : 5), id: \.self) { i in
              HStack {
                Text(["Width", "Depth", "Thickness", "Cutout width", "Cutout depth"][i])
                Spacer()
                TextField("mm", value: $dims[i], format: .number).multilineTextAlignment(.trailing)
                  .monospacedDigit().frame(width: 70)
                Stepper("Adjust", value: $dims[i], in: 0...500).labelsHidden()
              }
            }
            Divider()
            Text(tools.joined(separator: "  +  ")).font(.headline).foregroundStyle(copper)
            Text("Creates a new folder. Opening tools requires macOS trust checks. No print jobs.")
              .font(.callout).foregroundStyle(.secondary).fixedSize(
                horizontal: false, vertical: true)
            Button {
              build(false)
            } label: {
              Label(busy ? "Checking…" : "Create files", systemImage: "folder.badge.plus").frame(
                maxWidth: .infinity
              ).padding(.vertical, 9).background(mintInk, in: Capsule()).contentShape(Capsule())
            }.buttonStyle(.plain).foregroundStyle(.black)
            Button {
              build(true)
            } label: {
              Label("Create & open tools", systemImage: "arrow.up.right.square").frame(
                maxWidth: .infinity)
            }
          }.controlSize(.large).padding(20).frame(width: 285).disabled(busy)
        }.background(.white.opacity(0.045)).clipShape(RoundedRectangle(cornerRadius: 18))
        HStack {
          Label("Rattle workflow", systemImage: "point.3.connected.trianglepath.dotted").font(
            .title3.bold())
          Spacer()
          if let r = result, r.title != "Indicator" && r.title != "Product", let folder = r.folder {
            Button("Reveal " + (r.title ?? "files")) {
              NSWorkspace.shared.selectFile(nil, inFileViewerRootedAtPath: folder)
            }
          }
        }
        Text(
          "Require complete coverage, trusted local tools and $0 cost. Minimize launches first, then manual imports."
        ).foregroundStyle(.secondary)
        if let r = result, r.title != "Indicator" && r.title != "Product" {
          Text("Last export  /  " + (r.text ?? "")).font(.body.monospaced()).textSelection(.enabled)
          DisclosureGroup("Inspect AnTT decisions", isExpanded: $inspect) {
            Text(r.rule ?? "").font(.callout.monospaced()).textSelection(.enabled).frame(
              maxWidth: .infinity, alignment: .leading
            ).padding()
          }
        }
        Text(
          "Draft geometry only. Check clearances, circuit design and fabrication limits independently."
        ).font(.caption).foregroundStyle(.secondary)
      }.padding(26)
    }.background(Color(red: 0.045, green: 0.059, blue: 0.082))
  }
}

private struct Drawing: View {
  let values: [Double], kit: String, angle: Double, gap: Double
  var body: some View {
    Canvas { c, size in
      for i in stride(from: CGFloat(0), to: size.width, by: 18) {
        for j in stride(from: CGFloat(0), to: size.height, by: 18) {
          c.fill(
            Path(ellipseIn: CGRect(x: i, y: j, width: 1.6, height: 1.6)),
            with: .color(.white.opacity(0.13)))
        }
      }
      let w = values[0]
      let d = values[1]
      let h = values[2]
      let a = values[3]
      let b = values[4]
      guard values.allSatisfy({ $0 >= 0 && $0 <= 500 }), min(w, d) >= 1,
        kit == "PCB"
          || (h >= 1 && ((a == 0 && b == 0) || (min(a, b) >= 1 && min(w - a, d - b) >= 2)))
      else {
        c.draw(
          Text("Check dimensions").foregroundColor(copper),
          at: CGPoint(x: size.width / 2, y: size.height / 2))
        return
      }
      let rad = angle * Double.pi / 180
      let ca = cos(rad)
      let sa = sin(rad)
      let z = kit == "Assembly" ? gap + 1.6 : 0
      let t = kit == "PCB" ? 1.6 : z + h
      let s = min(
        (size.width - 76) / (w * ca + d * sa),
        (size.height - 76) / ((w * sa + d * ca) * 0.57 + t * 0.82))
      func p(_ x: Double, _ y: Double, _ level: Double) -> CGPoint {
        CGPoint(
          x: size.width / 2 + s * ((x - w / 2) * ca - (y - d / 2) * sa),
          y: size.height / 2 + s
            * ((x - w / 2) * sa * 0.57 + (y - d / 2) * ca * 0.57 - (level - t / 2) * 0.82))
      }
      func poly(_ pts: [CGPoint]) -> Path {
        var path = Path()
        path.addLines(pts)
        path.closeSubpath()
        return path
      }
      func rect(_ x: Double, _ y: Double, _ u: Double, _ v: Double, _ l: Double) -> Path {
        poly([p(x, y, l), p(u, y, l), p(u, v, l), p(x, v, l)])
      }
      func face(_ path: Path, _ color: Color) {
        c.fill(path, with: .color(color))
        c.stroke(path, with: .color(.white.opacity(0.52)), lineWidth: 0.9)
      }
      func sides(_ base: Double, _ top: Double, _ color: Color) {
        face(poly([p(0, d, base), p(w, d, base), p(w, d, top), p(0, d, top)]), color.opacity(0.65))
        face(poly([p(w, 0, base), p(w, d, base), p(w, d, top), p(w, 0, top)]), color.opacity(0.4))
      }
      if kit == "Assembly" || kit == "PCB" {
        sides(0, 1.6, mintInk)
        face(rect(0, 0, w, d, 1.6), Color(red: 0.05, green: 0.47, blue: 0.38))
      }
      if kit == "Assembly" {
        for x in [0, w] {
          for y in [0, d] {
            var line = Path()
            line.addLines([p(x, y, 1.6), p(x, y, z)])
            c.stroke(line, with: .color(mintInk), style: StrokeStyle(lineWidth: 1, dash: [3, 4]))
          }
        }
      }
      if kit != "PCB" {
        sides(z, t, copper)
        var lid = rect(0, 0, w, d, t)
        if a > 0 {
          let x = (w - a) / 2
          let y = (d - b) / 2
          let hole = rect(x, y, x + a, y + b, t)
          lid.addPath(hole)
          c.drawLayer { layer in
            layer.clip(to: hole)
            layer.fill(hole, with: .color(Color(red: 0.47, green: 0.24, blue: 0.11)))
            layer.fill(
              rect(x, y, x + a, y + b, z),
              with: .color(kit == "Assembly" ? .teal : Color(white: 0.12)))
          }
        }
        c.fill(
          lid,
          with: .linearGradient(
            Gradient(colors: [
              Color(red: 1, green: 0.84, blue: 0.59), copper,
              Color(red: 0.87, green: 0.43, blue: 0.16),
            ]), startPoint: p(0, 0, t), endPoint: p(w, d, t)), style: FillStyle(eoFill: true))
        c.stroke(lid, with: .color(.white.opacity(0.85)), lineWidth: 1.3)
      }
      let mid = p(w / 2, d, 0)
      let side = p(w, d / 2, 0)
      c.draw(
        Text("\(w.formatted()) mm").font(.callout.monospaced()),
        at: CGPoint(x: mid.x, y: mid.y + 23))
      c.draw(
        Text("\(d.formatted())").font(.callout.monospaced()),
        at: CGPoint(x: side.x + 26, y: side.y + 10))
    }.frame(minHeight: 275).accessibilityLabel("Product dimensions in millimeters")
  }
}

private struct Specialist: Identifiable {
  let id, area, icon, task: String
  static let choices = [
    Specialist(
      id: "CELUS", area: "System architecture", icon: "point.3.connected.trianglepath.dotted",
      task:
        "Map the required functions to electronic blocks. List missing power, I/O and environmental requirements. Separate candidate parts from verified BOM entries."
    ),
    Specialist(
      id: "Flux", area: "PCB & sourcing", icon: "cpu",
      task:
        "Review the PCB floorplan and sourcing risks. Ask for the schematic, component heights, connector datums, current limits and keepouts before suggesting routing. Flag unverified lifecycle or stock claims."
    ),
    Specialist(
      id: "Zoo", area: "Parametric CAD", icon: "cube.transparent",
      task:
        "Propose a constrained, editable CAD feature tree with datums and dimensions. Identify unconstrained features. Give a dimensional acceptance check for each interface."
    ),
    Specialist(
      id: "Backflip", area: "Drawing to CAD", icon: "viewfinder",
      task:
        "Prepare a drawing-to-CAD inspection checklist. Identify missing views, dimensions, tolerances and scale references. Include a mesh-to-solid comparison before print preparation."
    ),
    Specialist(
      id: "Trace.Space", area: "Requirements & test", icon: "checklist",
      task:
        "Create a requirements matrix linking each dimension to a test, instrument, acceptance criterion and unresolved assumption. Leave unknown tolerances open."
    ),
  ]
}
private struct SpecialistPanel: View {
  @Environment(\.dismiss) var close
  let kit: String
  let dims: [Double]
  let local: (String) -> Void
  @State var selected: Int
  @State private var feedback = ""
  @State private var checking = false
  func checkProvider() {
    var payload: [String: Any] = ["task": "Provider", "provider": choice.id, "consent": true]
    if choice.id == "Zoo" {
      payload = ["task": "Measure"]
      for (key, value) in zip(["width", "depth", "height", "cutWidth", "cutDepth"], dims) {
        payload[key] = value
      }
    }
    guard let data = try? JSONSerialization.data(withJSONObject: payload) else { return }
    checking = true
    feedback = "Checking policy…"
    Task {
      defer { checking = false }
      do {
        let result = try await Task.detached { try studioCall(data) }.value
        feedback = result.error ?? result.text ?? "No result"
      } catch { feedback = error.localizedDescription }
    }
  }
  @State private var intent = ""
  var choice: Specialist { Specialist.choices[selected] }
  var brief: String {
    var shape = "\(kit), footprint \(dims[0]) × \(dims[1]) mm."
    if kit != "PCB" {
      shape += " Plate thickness \(dims[2]) mm. Centered opening \(dims[3]) × \(dims[4]) mm."
    }
    if kit == "Assembly" || kit == "PCB" {
      shape += " Board outline only, nominal thickness 1.6 mm."
    }
    return [
      intent, shape, choice.task,
      "Do not invent measurements or order parts. State what needs human review.",
    ].filter { !$0.isEmpty }.joined(separator: "\n\n")
  }
  var body: some View {
    VStack(alignment: .leading, spacing: 20) {
      HStack {
        Text("Hardware AI").font(.largeTitle.bold())
        Spacer()
        Button("Done") { close() }.keyboardShortcut(.cancelAction)
      }
      TextField("Product goal, e.g. battery-powered vibration monitor", text: $intent).controlSize(
        .large)
      HStack(alignment: .top, spacing: 20) {
        VStack(alignment: .leading, spacing: 6) {
          ForEach(Specialist.choices.indices, id: \.self) { i in
            let s = Specialist.choices[i]
            Button {
              feedback = ""
              selected = i
            } label: {
              HStack(spacing: 14) {
                Image(systemName: s.icon).font(.title2).frame(width: 24).foregroundStyle(copper)
                VStack(alignment: .leading, spacing: 4) {
                  Text(s.id).font(.headline)
                  Text(s.area).foregroundStyle(.secondary)
                }
              }.frame(width: 200, alignment: .leading).padding(12).background(
                selected == i ? mintInk.opacity(0.12) : .clear,
                in: RoundedRectangle(cornerRadius: 12))
            }.buttonStyle(.plain).disabled(checking)
          }
        }
        VStack(alignment: .leading, spacing: 14) {
          Text("DESIGN BRIEF").tracking(2).foregroundStyle(mintInk)
          ScrollView {
            Text(brief).lineSpacing(3).textSelection(.enabled).frame(
              maxWidth: .infinity, alignment: .leading)
          }.frame(height: 158)
          Button("Review in local Playground", systemImage: "sparkles") {
            local(brief)
            close()
          }.controlSize(.large)
          if selected < 3 {
            Button(
              choice.id == "Zoo"
                ? "Measure plate with Zoo MCP" : "Test " + choice.id + " MCP connection"
            ) { checkProvider() }.disabled(checking || (choice.id == "Zoo" && kit == "PCB"))
          } else {
            Text("No authorized connector · disabled").foregroundStyle(copper)
          }
          Text(feedback).foregroundStyle(mintInk).fixedSize(horizontal: false, vertical: true)
        }.padding(18).background(.white.opacity(0.055), in: RoundedRectangle(cornerRadius: 14))
      }
      Label(
        "Zoo runs offline. Flux and CELUS checks send only client metadata. Hosted design calls are blocked.",
        systemImage: "lock.shield"
      ).foregroundStyle(.secondary)
    }.padding(28).frame(width: 760).background(Color(red: 0.045, green: 0.059, blue: 0.082))
  }
}

// The reference kit writes little-endian binary STL. Paint the actual exported
// vertices, including the lid's inner lip and cable notch, with a depth buffer.
private struct MeshPreview: View {
  let file: URL
  @State private var bitmap: NSImage?
  @State private var angle = 0.52
  var body: some View {
    VStack(spacing: 2) {
      if let bitmap {
        Image(nsImage: bitmap).resizable().scaledToFit()
      } else {
        Text("Mesh unavailable")
      }
      Slider(value: $angle, in: 0...6.28).controlSize(.mini).padding(.horizontal, 14)
        .accessibilityLabel("Rotate part")
    }.padding(6).background(Color.black.opacity(0.28))
      .onAppear { bitmap = render() }.onChange(of: angle) { _, _ in bitmap = render() }
  }
  func render() -> NSImage? {
    guard let input = try? FileHandle(forReadingFrom: file) else { return nil }
    defer { try? input.close() }
    guard let bytes = try? input.read(upToCount: 500001), bytes.count >= 84, bytes.count <= 500000
    else { return nil }
    func word(_ offset: Int) -> UInt32 {
      bytes.withUnsafeBytes {
        $0.loadUnaligned(fromByteOffset: offset, as: UInt32.self).littleEndian
      }
    }
    let n = Int(word(80))
    guard n > 0 && 84 + 50 * n == bytes.count else { return nil }
    let width = 650
    let height = 320
    guard
      let rep = NSBitmapImageRep(
        bitmapDataPlanes: nil, pixelsWide: width, pixelsHigh: height, bitsPerSample: 8,
        samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB,
        bitmapFormat: .alphaNonpremultiplied, bytesPerRow: width * 4, bitsPerPixel: 32),
      let pixels = rep.bitmapData
    else { return nil }
    memset(pixels, 0, width * height * 4)

    let c = cos(angle)
    let s = sin(angle)

    var depth = [Double](repeating: -Double.infinity, count: width * height)
    func vector(_ offset: Int) -> SIMD3<Double> {
      SIMD3(
        Double(Float(bitPattern: word(offset))), Double(Float(bitPattern: word(offset + 4))),
        Double(Float(bitPattern: word(offset + 8))))
    }
    func rotate(_ p: SIMD3<Double>) -> SIMD3<Double> {
      let y = p.x * s + p.y * c
      return SIMD3(p.x * c - p.y * s, 0.64 * y - 0.768 * p.z, 0.768 * y + 0.64 * p.z)
    }
    var bounds = SIMD3<Double>.zero
    for i in 0..<n {
      for k in 1...3 {
        let v = vector(84 + 50 * i + 12 * k)
        for j in 0...2 {
          guard (0...500).contains(v[j]) else { return nil }
          bounds[j] = max(bounds[j], v[j])
        }
      }
    }
    let scale = 285 / max(1, 0.64 * hypot(bounds.x, bounds.y) + 0.768 * bounds.z)
    for i in 0..<n {
      let start = 84 + 50 * i
      let normal = rotate(vector(start))
      guard normal.z > 0 && normal.z <= 1.01 else { continue }
      var vertices = [SIMD3<Double>]()
      for k in 1...3 {
        let v = vector(start + 12 * k)
        let q = rotate(v - bounds / 2) * scale
        vertices.append(q + SIMD3(325, 160, 0))
      }
      let a = vertices[0]
      let b = vertices[1]
      let d = vertices[2]
      let u = b - a
      let v = d - a
      let det = u.x * v.y - u.y * v.x
      if abs(det) < 0.000001 { continue }
      let shade = min(1, max(0.25, 0.52 + 0.38 * normal.z - 0.27 * normal.y - 0.21 * normal.x))
      let color = file.lastPathComponent == "lid.stl" ? [255.0, 162, 84] : [74.0, 230, 194]
      for y in Int(min(a.y, b.y, d.y))...Int(max(a.y, b.y, d.y)) {
        if y < 0 || y >= height { continue }
        for x in Int(min(a.x, b.x, d.x))...Int(max(a.x, b.x, d.x)) {
          if x < 0 || x >= width { continue }
          let px = Double(x) + 0.5 - a.x
          let py = Double(y) + 0.5 - a.y
          let r = (px * v.y - py * v.x) / det
          let t = (py * u.x - px * u.y) / det
          if r < -1e-6 || t < -1e-6 || r + t > 1.000001 { continue }
          let z = a.z + r * u.z + t * v.z
          let index = y * width + x
          if z <= depth[index] { continue }
          depth[index] = z
          for channel in 0..<3 { pixels[index * 4 + channel] = UInt8(shade * color[channel]) }
          pixels[index * 4 + 3] = 255
        }
      }
    }
    let image = NSImage(size: NSSize(width: width, height: height))
    image.addRepresentation(rep)
    return image
  }
}

private struct CopperPreview: View {
  let tracks: [[Double]]
  var pads: [[Double]]? = nil
  var boardW = 44.0, boardH = 24.0, custom = false
  var body: some View {
    Canvas { context, size in
      let scale = min((size.width - 24) / boardW, (size.height - 24) / boardH)
      func p(_ x: Double, _ y: Double) -> CGPoint {
        CGPoint(
          x: size.width / 2 + (x - boardW / 2) * scale,
          y: size.height / 2 + (y - boardH / 2) * scale)
      }
      func dot(_ center: CGPoint, _ radius: Double, _ color: Color) {
        let r = radius * scale
        let path = Path(
          ellipseIn: CGRect(x: center.x - r, y: center.y - r, width: 2 * r, height: 2 * r))
        context.fill(path, with: .color(color))
      }
      let box = Path(
        CGRect(origin: p(0, 0), size: CGSize(width: boardW * scale, height: boardH * scale)))
      context.fill(box, with: .color(Color(red: 0.04, green: 0.32, blue: 0.24)))
      context.stroke(box, with: .color(mintInk.opacity(0.8)))
      for t in tracks where t.count == 4 && t.allSatisfy({ (0...100).contains($0) }) {
        let a = p(t[0], t[1])
        let b = p(t[2], t[3])
        var segment = Path()
        segment.addLines([a, b])
        context.stroke(segment, with: .color(copper), lineWidth: scale * 0.5)
        for pad in (pads == nil ? [a, b] : []) {
          dot(pad, 0.92, copper)
          dot(pad, 0.46, .black)
        }
      }
      for pad in pads ?? [] where pad.count == 2 {
        let center = p(pad[0], pad[1])
        dot(center, 0.95, copper)
        dot(center, 0.5, .black)
      }
      if !custom {
        for (label, x) in [("J1", 6.0), ("R1", 17.08), ("D1", 32.0)] {
          context.draw(
            Text(label).font(.caption.monospaced().bold()).foregroundColor(.white), at: p(x, 6))
        }
        context.draw(
          Text("44 × 24 mm").font(.caption.monospaced()).foregroundColor(.white), at: p(22, 19))
      } else {
        context.draw(
          Text("\(Int(boardW)) × \(Int(boardH)) mm").font(.caption.monospaced()),
          at: p(boardW / 2, boardH - 3))
      }
    }
  }
}
