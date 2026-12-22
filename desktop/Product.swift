import SwiftUI

private let copper = Color(red: 1, green: 0.65, blue: 0.33)
private let mintInk = Color(red: 0.37, green: 0.94, blue: 0.79)

struct ProductStudio: View {
  @Binding var dims: [Double]
  @Binding var tab: Lab
  let result: Output?
  let busy: Bool
  let submit: ([String: Any]) -> Void
  @State private var kit = "Assembly"
  @State private var angle = 33.0
  @State private var spread = 16.0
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
          Button("Draft with AI", systemImage: "sparkles") { tab = .design }.controlSize(.large)
        }
        HStack(alignment: .firstTextBaseline) {
          Text("Hardware studio").font(.system(size: 34, weight: .semibold, design: .rounded))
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
          if let r = result, let folder = r.folder {
            Button("Reveal " + (r.title ?? "files")) {
              NSWorkspace.shared.selectFile(nil, inFileViewerRootedAtPath: folder)
            }
          }
        }
        Text(
          "Require complete coverage, trusted local tools and $0 cost. Minimize launches first, then manual imports."
        ).foregroundStyle(.secondary)
        if let r = result {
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
