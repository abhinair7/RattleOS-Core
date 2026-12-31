import Charts
import Metal
import ModelIO
import SceneKit
import SceneKit.ModelIO
import SwiftUI

struct Reading: Decodable {
  let label: String
  let value: Double
  let text: String?
}
struct Experiment: Decodable, Identifiable {
  let id, started, task, status: String
  let ms: Int?
}
struct Stage: Decodable, Sendable {
  let stage: String
  let seconds: Double
}
let demoIdea =
  "Make a 56 mm wide 5 V environmental panel with a green power LED, an analog ambient light sensor and an analog temperature sensor. Use a 2 mm case wall."
struct Output: Decodable {
  let events: [Stage]?
  let channels: [String]?
  let idea: String?
  let id, title, text, stamp, rule, url, folder, error: String?
  let points, passages: [Reading]?
  let models: [String]?
  let runs: [Experiment]?
  let dimensions: [Double]?
  let pads: [[Double]]?
  let tracks: [[Double]]?
}
func studioCall(_ data: Data, progress: (@Sendable (Stage) -> Void)? = nil) throws -> Output {
  let child = Process()
  let input = Pipe()
  let out = Pipe()
  child.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
  child.arguments = ["-I", project.appendingPathComponent("desktop/studio.py").path]
  if progress != nil { child.arguments?.append("--live") }
  child.environment = ["HOME": NSHomeDirectory(), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"]
  child.currentDirectoryURL = project
  child.standardOutput = out
  child.standardInput = input
  try child.run()
  try input.fileHandleForWriting.write(contentsOf: data)
  try input.fileHandleForWriting.close()
  var raw = Data()
  if let progress {
    var pending = Data()
    while true {
      let next = out.fileHandleForReading.availableData
      if next.isEmpty { break }
      pending.append(next)
      while let split = pending.firstIndex(of: 10) {
        let line = Data(pending[..<split])
        pending.removeSubrange(...split)
        if let event = try? JSONDecoder().decode(Stage.self, from: line) {
          progress(event)
        } else {
          raw = line
        }
      }
    }
  } else {
    raw = out.fileHandleForReading.readDataToEndOfFile()
  }
  child.waitUntilExit()
  return try JSONDecoder().decode(Output.self, from: raw)
}
enum Lab: String, CaseIterable, Identifiable {
  case replay = "Workflow lab"
  case build = "Build hardware"
  case viewport = "3D inspection"
  case ask = "Playground"
  case compare = "Evaluate"
  case market = "Research"
  case design = "CAD studio"
  case trace = "Diagnostics"
  case reviews = "Peer review"
  case history = "Operations"
  var id: String { rawValue }
  var icon: String {
    switch self {
    case .replay: return "slider.horizontal.3"
    case .build: return "square.3.layers.3d"
    case .viewport: return "view.3d"
    case .ask: return "waveform.path"
    case .compare: return "chart.bar.xaxis"
    case .market: return "globe.americas.fill"
    case .design: return "cube.transparent"
    case .trace: return "sensor.tag.radiowaves.forward"
    case .reviews: return "text.bubble"
    case .history: return "square.stack.3d.up"
    }
  }
}
struct PlateView: NSViewRepresentable {
  let file: URL
  func makeNSView(context: Context) -> SCNView {
    let v = SCNView()
    let scene = SCNScene(mdlAsset: MDLAsset(url: file))
    let (center, size) = scene.rootNode.boundingSphere
    let radius = CGFloat(size)
    let cam = SCNNode()
    cam.camera = SCNCamera()
    cam.camera?.zFar = 10000
    cam.position = SCNVector3(
      center.x + radius * 1.1, center.y - radius * 1.25, center.z + radius * 1.85)
    cam.look(at: center, up: SCNVector3(0, 0, 1), localFront: SCNVector3(0, 0, -1))
    scene.rootNode.enumerateChildNodes { n, _ in
      let m = SCNMaterial()
      m.diffuse.contents = NSColor.systemTeal
      m.lightingModel = .blinn
      n.geometry?.materials = [m]
    }
    scene.rootNode.addChildNode(cam)
    v.scene = scene
    v.pointOfView = cam
    v.allowsCameraControl = true
    v.defaultCameraController.target = center
    v.autoenablesDefaultLighting = true
    v.backgroundColor = NSColor(white: 0.085, alpha: 1)
    v.antialiasingMode = .multisampling4X
    return v
  }
  func updateNSView(_ view: SCNView, context: Context) {}
}

struct Studio: View {
  @State private var idea = demoIdea
  @State private var live: [Stage] = []
  @State private var generating = false
  @Environment(\.openWindow) private var open
  @State private var tab = Lab.build
  @State private var choices: [String] = []
  @State private var model = ""
  @State private var other = ""
  @State private var warning = ""
  @State private var prompt = "Which component is the bottleneck? Cite its lead time."
  @State private var documents =
    "MCU-7 has a lead time of 14 weeks.\n\nSensor A ships in 3 weeks.\n\nPanel B ships in 6 weeks."
  @State private var brief = "80 × 40 mm faceplate, 4 mm thick with a centered 20 × 10 mm opening."
  @State private var expected = "14"
  @State private var term = "4864"
  @State private var source = "Semiconductors"
  @State private var rag = true
  @State private var busy = false
  @State private var temp = 0.2
  @State private var topP = 0.9
  @State private var depth = 3
  @State private var ctx = 4096
  @State private var limit = 256
  @State private var seed = 42
  @State private var repeats = 1
  @State private var trace =
    "sequence,time_us,latency_us,temp_c\n1,0,6100,52\n2,16500,7200,54\n3,33000,8200,56\n4,49500,6800,57"
  @State private var interval = 20000
  @State private var deadline = 8000
  @State private var ceiling = 80
  @State private var chatgpt = ""
  @State private var claude = ""
  @State private var reviewPrompt =
    "Review this hardware design. Identify unverified assumptions, failure modes, missing measurements, units and reproducible acceptance tests. Cite the source for each limit."
  @State private var dims = [80.0, 40, 4, 20, 10]
  @State private var results: [Lab: Output] = [:]
  private let accent = Color(red: 0.36, green: 0.93, blue: 0.77)
  var body: some View {
    HStack(spacing: 0) {
      VStack(alignment: .leading, spacing: 8) {
        Label("RattleOS", systemImage: "waveform").font(.title2.bold()).padding(.bottom, 22)
        kicker("ENGINEERING")
        ForEach(Lab.allCases) { item in
          Button {
            tab = item
            if item == .history { run("History") }
          } label: {
            Label(item.rawValue, systemImage: item.icon).frame(
              maxWidth: .infinity, alignment: .leading
            ).padding(8)
              .foregroundStyle(tab == item ? accent : .white)
              .background(
                tab == item ? accent.opacity(0.13) : .clear, in: RoundedRectangle(cornerRadius: 10))
          }.buttonStyle(.plain)
        }
        Spacer()
        kicker("WORKSPACE")
        Button {
          open(id: "company")
        } label: {
          Label("Rattle OS desktop", systemImage: "building.2")
        }
        Button {
          open(id: "workspace")
        } label: {
          Label("System & proofs", systemImage: "cpu")
        }
        Divider().padding(.vertical, 8)
        Text("Rattle · Host projection").font(.caption.bold()).foregroundStyle(accent)
        Text("Models run on request").font(.caption).foregroundStyle(.secondary)
      }.padding(20).frame(width: 208).background(.ultraThinMaterial)
      if tab == .replay {
        Replay()
      } else if tab == .viewport {
        Viewport(
          file: results[.build]?.folder.map {
            URL(fileURLWithPath: $0).appendingPathComponent("base.stl")
          })
      } else if tab == .build {
        ProductStudio(
          idea: $idea, live: live, generating: generating, dims: $dims, tab: $tab,
          result: results[.build], busy: busy,
          review: { brief in
            prompt = brief
            rag = false
            tab = .ask
          }
        ) {
          execute($0, .build, false)
        }
      } else {
        VStack(spacing: 0) {
          HStack {
            Text(tab.rawValue).font(.title.bold())
            Spacer()
            if busy {
              ProgressView().controlSize(.small)
              Text("Running").foregroundStyle(accent)
            }
            Button {
              open(id: "workspace")
            } label: {
              Label("System", systemImage: "slider.horizontal.3")
            }
          }.padding(22)
          Divider()
          if tab == .history {
            history
          } else {
            HStack(alignment: .top, spacing: 0) {
              ScrollView { controls.padding(22) }.frame(minWidth: 355, maxWidth: 465)
              Divider()
              ScrollView { output.padding(22) }.frame(maxWidth: .infinity)
            }
          }
        }.background(Color(red: 0.055, green: 0.075, blue: 0.106))
      }
    }.frame(minWidth: 1040, minHeight: 700).tint(accent)
      .task {
        let args = ProcessInfo.processInfo.arguments
        if args.contains("--replay") { tab = .replay }
        if args.contains("--demo-product") {
          execute(["task": "Idea", "idea": demoIdea], .build, false)
        }
        if let i = args.firstIndex(of: "--indicator-run"), i + 1 < args.count,
          args[i + 1].range(of: "^[0-9a-f]{32}$", options: .regularExpression) != nil
        {
          execute(["task": "ReadIndicator", "id": args[i + 1]], .build, false)
        }
        await loadModels()
      }
      .alert(
        "Run unavailable",
        isPresented: Binding(get: { !warning.isEmpty }, set: { if !$0 { warning = "" } })
      ) {
        Button("OK") { warning = "" }
      } message: {
        Text(warning)
      }
  }
  func kicker(_ text: String) -> some View {
    Text(text).font(.caption.bold()).tracking(1.6).foregroundStyle(.secondary)
  }
  func editor(_ text: Binding<String>, _ height: CGFloat) -> some View {
    TextEditor(text: text).font(.body).scrollContentBackground(.hidden).padding(9).frame(
      height: height
    ).background(.white.opacity(0.065), in: RoundedRectangle(cornerRadius: 10))
  }
  func action(_ text: String, _ op: String) -> some View {
    Button {
      run(op)
    } label: {
      Label(text, systemImage: "play.fill").frame(maxWidth: .infinity)
    }
    .buttonStyle(.borderedProminent).foregroundStyle(.black).controlSize(.large).disabled(busy)
  }
  @ViewBuilder var controls: some View {
    VStack(alignment: .leading, spacing: 15) {
      if tab == .market {
        markets
      } else if tab == .trace {
        hardware
      } else if tab == .reviews {
        reviews
      } else {
        kicker("LOCAL INFERENCE")
        HStack {
          if choices.isEmpty {
            Text("No installed Ollama model found").foregroundStyle(.orange)
          } else {
            Picker("Model", selection: $model) { ForEach(choices, id: \.self) { Text($0) } }
          }
          Button {
            Task { await loadModels() }
          } label: {
            Image(systemName: "arrow.clockwise")
          }.help("Refresh installed models")
        }
        if tab == .design {
          Text("Describe a rectangular plate").font(.headline)
          editor($brief, 85)
          action("Draft dimensions locally", "Design").disabled(model.isEmpty)
          Divider()
          kicker("EDIT GEOMETRY  /  MM")
          ForEach(0..<5, id: \.self) { i in
            HStack {
              Text(["Width", "Depth", "Thickness", "Opening width", "Opening depth"][i])
              Spacer()
              TextField("mm", value: $dims[i], format: .number).frame(width: 90)
            }
          }
          action("Build STL and OpenSCAD", "Plate")
        } else {
          if tab == .compare {
            Picker("Compare with", selection: $other) { ForEach(choices, id: \.self) { Text($0) } }
            Stepper("Trials per model   \(repeats)", value: $repeats, in: 1...5)
            TextField("Required answer substring", text: $expected)
          }
          kicker("QUESTION")
          editor($prompt, 74)
          Toggle("Retrieval augmented generation", isOn: $rag).toggleStyle(.switch)
          if rag {
            HStack {
              Stepper("Top \(depth)", value: $depth, in: 1...8)
              Spacer()
              Button("Rank passages") { run("Retrieve") }.disabled(busy)
              Button("Import") { importFile() }
            }
            editor($documents, 107)
            Text("BM25 · Separate passages with blank lines. The initial records are examples.")
              .font(.caption).foregroundStyle(.secondary)
          }
          action(
            tab == .compare ? "Run comparison" : "Run locally", tab == .compare ? "Compare" : "Ask"
          ).disabled(model.isEmpty)
        }
        Divider()
        kicker("SAMPLING")
        HStack {
          Text("Temperature")
          Slider(value: $temp, in: 0...2, step: 0.05)
          Text(temp, format: .number.precision(.fractionLength(2))).monospacedDigit()
        }
        HStack {
          Text("Top P")
          Slider(value: $topP, in: 0.05...1, step: 0.05)
          Text(topP, format: .number.precision(.fractionLength(2))).monospacedDigit()
        }
        Picker("Context", selection: $ctx) {
          ForEach([2048, 4096, 8192, 16384], id: \.self) { Text(String($0)) }
        }.pickerStyle(.segmented)
        HStack {
          Stepper("Output \(limit)", value: $limit, in: 64...2048, step: 64)
          Spacer()
          Text("Seed")
          TextField("Seed", value: $seed, format: .number).frame(width: 72)
        }
      }
    }.textFieldStyle(.roundedBorder)
  }
  var markets: some View {
    VStack(alignment: .leading, spacing: 16) {
      kicker("PUBLIC SOURCES")
      ForEach(["Semiconductors", "Polymers", "Aluminum", "Parts", "Papers"], id: \.self) { s in
        Button {
          source = s
          if s == "Papers" {
            term = "additive manufacturing"
          } else if s == "Parts" {
            term = "4864"
          }
        } label: {
          HStack {
            Image(
              systemName: s == "Papers"
                ? "books.vertical" : s == "Parts" ? "cpu" : "chart.xyaxis.line"
            ).font(.title2).foregroundStyle(accent)
            VStack(alignment: .leading) {
              Text(s).font(.headline)
              Text(
                s == "Papers"
                  ? "Crossref · research metadata"
                  : s == "Parts"
                    ? "Adafruit · price and availability" : "FRED · US producer price index"
              ).font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            if s == source { Image(systemName: "checkmark.circle.fill").foregroundStyle(accent) }
          }.padding(13).background(
            .white.opacity(s == source ? 0.11 : 0.044), in: RoundedRectangle(cornerRadius: 12))
        }.buttonStyle(.plain)
      }
      if source == "Parts" || source == "Papers" {
        TextField(source == "Parts" ? "Adafruit product number" : "Public paper topic", text: $term)
      }
      Text(
        "Fetch sends only the selected public series, topic or product number to its provider. Keep proprietary queries out. Cached for one hour."
      ).font(.callout).foregroundStyle(.secondary)
      action("Fetch public data", "Market")
    }
  }
  var hardware: some View {
    VStack(alignment: .leading, spacing: 14) {
      kicker("THIS MAC")
      TimelineView(.periodic(from: .now, by: 5)) { _ in
        let gpu = MTLCreateSystemDefaultDevice()
        let info = ProcessInfo.processInfo
        let state =
          [0: "Nominal", 1: "Fair", 2: "Serious", 3: "Critical"][info.thermalState.rawValue]
          ?? "Unknown"
        Text(gpu?.name ?? "CPU").font(.title.bold())
        Text("Thermal state · " + state)
        Text(
          "Physical memory · "
            + ByteCountFormatter.string(
              fromByteCount: Int64(info.physicalMemory), countStyle: .memory))
        if let gpu {
          Text(
            "Recommended GPU working set · "
              + ByteCountFormatter.string(
                fromByteCount: Int64(gpu.recommendedMaxWorkingSetSize), countStyle: .memory))
        }
      }
      Divider()
      kicker("SENSOR REPLAY")
      Text("Example CSV · Replace with a trace. Limits below are illustrative.")
      editor($trace, 148)
      Button("Import trace") { importFile() }
      HStack {
        Text("Max gap (µs)")
        Spacer()
        TextField("Gap", value: $interval, format: .number).frame(width: 94)
      }
      HStack {
        Text("Deadline (µs)")
        Spacer()
        TextField("Deadline", value: $deadline, format: .number).frame(width: 94)
      }
      HStack {
        Text("Exclusive limit (°C)")
        Spacer()
        TextField("Threshold", value: $ceiling, format: .number).frame(width: 94)
      }
      action("Check trace with AnTT", "Trace")
    }
  }
  var reviews: some View {
    VStack(alignment: .leading, spacing: 12) {
      kicker("INDEPENDENT REVIEWS")
      Text("Use a public, redacted brief. Links open blank chats. Nothing is sent automatically.")
      editor($reviewPrompt, 100)
      Button("Copy brief") {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(reviewPrompt, forType: .string)
      }
      Link("Open ChatGPT ↗", destination: URL(string: "https://chatgpt.com/")!)
      editor($chatgpt, 108)
      Link("Open Claude ↗", destination: URL(string: "https://claude.ai/new")!)
      editor($claude, 108)
      action("Compare pasted figures", "Review").disabled(chatgpt.isEmpty || claude.isEmpty)
      Button("Review both in Playground") {
        prompt =
          "Identify conflicting measurements and propose a test to resolve them. " + reviewPrompt
        documents = "ChatGPT review\n" + chatgpt + "\n\nClaude review\n" + claude
        rag = true
        tab = .ask
      }.disabled(chatgpt.isEmpty || claude.isEmpty)
    }
  }
  @ViewBuilder var output: some View {
    VStack(alignment: .leading, spacing: 18) {
      if let r = results[tab] {
        kicker("RESULT")
        Text(r.title ?? "Run").font(.title.bold())
        if let stamp = r.stamp {
          Text(stamp).font(.callout.monospacedDigit()).foregroundStyle(.secondary)
        }
        if let points = r.points, !points.isEmpty {
          Chart(points, id: \.label) { p in
            if tab == .trace {
              LineMark(x: .value("Sample", p.label), y: .value("Latency µs", p.value))
                .foregroundStyle(accent)
            } else if tab == .market {
              LineMark(x: .value("Month", p.label), y: .value("Index", p.value)).foregroundStyle(
                accent)
            } else {
              BarMark(x: .value("ms", p.value), y: .value("Trial", p.label)).foregroundStyle(
                accent.gradient
              ).cornerRadius(5)
            }
          }.chartYScale(domain: .automatic(includesZero: tab != .market)).frame(height: 210)
        }
        if let folder = r.folder, r.dimensions != nil {
          PlateView(file: URL(fileURLWithPath: folder).appendingPathComponent("plate.stl")).id(
            folder
          ).frame(height: 280).clipShape(RoundedRectangle(cornerRadius: 15))
        }
        Text(r.text ?? "").lineSpacing(5).textSelection(.enabled).frame(
          maxWidth: .infinity, alignment: .leading)
        if let url = r.url, let link = URL(string: url), link.scheme == "https" {
          Link("Open source ↗", destination: link)
        }
        if let items = r.passages, !items.isEmpty {
          Divider()
          kicker("RETRIEVED EVIDENCE")
          ForEach(items, id: \.label) { p in
            VStack(alignment: .leading, spacing: 7) {
              Text("\(p.label)    ·    BM25 \(p.value, specifier:"%.3f")").foregroundStyle(accent)
                .font(.caption.monospaced())
              Text(p.text ?? "").textSelection(.enabled)
            }.frame(maxWidth: .infinity, alignment: .leading).padding(13).background(
              .white.opacity(0.055), in: RoundedRectangle(cornerRadius: 12))
          }
        }
        if let rule = r.rule {
          Divider()
          Label(rule, systemImage: "checkmark.shield").font(.callout.monospaced()).foregroundStyle(
            accent)
          Text(
            tab == .trace
              ? "Validity, count, gap and limit, latency and deadline, peak and ceiling. The rule checks these eight numbers only."
              : "Inputs are private, remote and consent. The check covers this decision only. Validate answers and geometry independently."
          ).font(.caption).foregroundStyle(.secondary)
        }
        HStack {
          if let dir = r.folder {
            Button("Show run files") { NSWorkspace.shared.open(URL(fileURLWithPath: dir)) }
          }
          if tab == .market {
            Button("Use in RAG") {
              documents = [r.title, r.stamp, r.text, r.url].compactMap { $0 }.joined(
                separator: "\n")
              prompt =
                "Summarize the evidence for \(r.title ?? source) and identify missing information."
              rag = true
              tab = .ask
            }
          }
        }
      } else {
        ZStack(alignment: .bottomLeading) {
          if let image = NSImage(contentsOf: project.appendingPathComponent("art/servers.jpg")) {
            Image(nsImage: image).resizable().scaledToFill()
          } else {
            Terrain()
          }
          LinearGradient(
            colors: [.clear, .black.opacity(0.93)], startPoint: .top, endPoint: .bottom)
          VStack(alignment: .leading, spacing: 12) {
            Image(systemName: tab.icon).font(.system(size: 34)).foregroundStyle(accent)
            Text(
              tab == .trace
                ? "Find missed deadlines"
                : tab == .reviews
                  ? "Compare engineering claims"
                  : tab == .design
                    ? "From brief to geometry"
                    : tab == .market
                      ? "Research with sources"
                      : tab == .compare ? "Compare local models" : "Trace every answer"
            ).font(.largeTitle.bold())
            Text(
              tab == .trace
                ? "Replay timestamped records without connecting to any actuators."
                : tab == .reviews
                  ? "Paste two answers and check where the figures disagree."
                  : tab == .design
                    ? "Export a plate as an editable model and a printable mesh."
                    : tab == .market
                      ? "Choose a source, then move the evidence into the Playground."
                      : tab == .compare
                        ? "Check an expected phrase and measure wall time on the same question."
                        : "Inspect retrieved passages before running an installed model."
            ).lineSpacing(3)
          }.padding(24)
        }.frame(height: 305).clipShape(RoundedRectangle(cornerRadius: 20))
        kicker("LOCAL BY DEFAULT")
        Text(
          "Run files stay in .local/studio. They include prompts, source text and model replies."
        ).foregroundStyle(.secondary)
      }
    }.frame(maxWidth: .infinity, alignment: .leading)
  }
  @ViewBuilder var history: some View {
    let list = results[.history]?.runs ?? []
    VStack(alignment: .leading, spacing: 14) {
      HStack {
        Label(
          "SQLite · " + (results[.history]?.text ?? "checking"), systemImage: "cylinder.split.1x2")
        Spacer()
        Text("\(list.filter{$0.status=="error"}.count) errors in last \(list.count) runs")
        Button("Refresh") { run("History") }.disabled(busy)
      }
      Chart(list.reversed()) { r in
        BarMark(x: .value("Run", r.id), y: .value("ms", r.ms ?? 0)).foregroundStyle(
          r.status == "ok" ? accent : .orange)
      }.chartXAxis(.hidden).frame(height: 140)
      Text("Wall time in ms · unfinished rows may indicate an interrupted process").foregroundStyle(
        .secondary)
      List(list) { r in
        HStack {
          Text(r.started).font(.callout.monospaced())
          Text(r.task).frame(width: 90)
          Text(r.status).foregroundStyle(r.status == "ok" ? accent : .orange)
          Spacer()
          Text(r.ms.map { String($0) + " ms" } ?? "Unfinished").monospacedDigit()
          Button("Inspect") { inspect(r) }.disabled(r.status == "running" || busy)
        }.padding(.vertical, 5)
      }
    }.padding(22)
  }
  func importFile() {
    let p = NSOpenPanel()
    guard p.runModal() == .OK, let url = p.url else { return }
    do {
      let file = try FileHandle(forReadingFrom: url)
      defer { try? file.close() }
      let data = try file.read(upToCount: 500001) ?? Data()
      guard data.count <= 500000, let s = String(data: data, encoding: .utf8) else {
        warning = "Choose UTF-8 text up to 500 KB."
        return
      }
      if tab == .trace { trace = s } else { documents = s }
    } catch { warning = error.localizedDescription }
  }
  func loadModels() async {
    let data = Data("{\"task\":\"Models\"}".utf8)
    let names = await Task.detached { try? studioCall(data).models }.value ?? []
    choices = names
    if !names.contains(model) { model = names.first ?? "" }
    if !names.contains(other) { other = names.last ?? "" }
  }
  func inspect(_ r: Experiment) {
    let target: Lab =
      [
        "Trace": .trace, "Review": .reviews, "Market": .market, "Compare": .compare,
        "Idea": .build, "Indicator": .build, "Measure": .build, "Build": .build, "Design": .design,
        "Plate": .design,
      ][r.task] ?? .ask
    execute(["task": "Read", "id": r.id], target, true)
  }
  func run(_ op: String) {
    var q: [String: Any] = ["task": op]
    if op == "Trace" {
      q["trace"] = trace
      q["deadline"] = deadline
      q["ceiling"] = ceiling
      q["interval"] = interval
    } else if op == "Review" {
      q["prompt"] = reviewPrompt
      q["chatgpt"] = chatgpt
      q["claude"] = claude
    } else if op == "Market" {
      q["source"] = source
      q["term"] = ["Parts", "Papers"].contains(source) ? term : ""
      q["consent"] = true
    } else if op == "Plate" {
      for (i, name) in ["width", "depth", "height", "cutWidth", "cutDepth"].enumerated() {
        q[name] = dims[i]
      }
    } else if op != "History" {
      q["prompt"] = op == "Design" ? brief : prompt
      q["rag"] = rag && op != "Design"
      if rag && op != "Design" { q["documents"] = documents }
      q["model"] = model
      q["other"] = other
      q["temperature"] = temp
      q["topP"] = topP
      q["limit"] = limit
      q["context"] = ctx
      q["seed"] = seed
      q["depth"] = depth
      if op == "Compare" {
        q["expected"] = expected
        q["repeats"] = repeats
      }
    }
    execute(q, tab, false)
  }
  func execute(_ q: [String: Any], _ target: Lab, _ show: Bool) {
    guard !busy, let data = try? JSONSerialization.data(withJSONObject: q) else { return }
    busy = true
    let streaming = q["task"] as? String == "Idea"
    if target == .build {
      live = []
      results[.build] = nil
      generating = streaming
    }
    Task {
      defer {
        busy = false
        generating = false
      }
      do {
        let receive: @Sendable (Stage) -> Void = { event in
          DispatchQueue.main.async { live.append(event) }
        }
        let out = try await Task.detached {
          try studioCall(data, progress: streaming ? receive : nil)
        }.value
        if let message = out.error {
          warning = message
          return
        }
        if out.title == "Product" {
          idea = out.idea ?? idea
          live = out.events ?? []
        } else if let d = out.dimensions, d.count == 5 {
          dims = d
        }
        results[target] = out
        if show { tab = target }
      } catch { warning = error.localizedDescription }
    }
  }
}
