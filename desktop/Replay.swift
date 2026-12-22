import Charts
import SwiftUI
import UniformTypeIdentifiers

struct Trial: Decodable {
  struct Load: Decodable { let p95, wait, late: Double }
  struct SearchTest: Decodable {
    let before, selected: Bool
    let question: String
  }
  struct Case: Decodable {
    let previous: String?
    let prompt, expected, base, prediction: String
    let ms, confidence: Double
  }
  struct Sector: Decodable, Identifiable {
    let name, source, owner, quote: String
    let fresh: [Case]?
    let cases: [Case]
    let target, decoys: Int
    let ms: Double
    let first: Bool
    let steady, burst, extra: Load
    let record: String?
    let checks: [SearchTest]?
    let previousLoad, recovery: Load?
    let scoped: Load?
    let auto: Bool?
    var id: String { name }
    var score: Int { cases.filter { $0.prediction == $0.expected }.count }
  }
  struct Gate: Decodable {
    let rule: String
    let result: Int
  }
  let rows: [Sector]
  let decisions: [Gate]
  let id, model, stage: String
  let staff, rate, top, total, rank, noise: Int
  let temperature, seconds: Double
  let loss: [Double]
  let training: Int?
  var fresh: [Case] { rows.flatMap { $0.fresh ?? [] } }
  var prior: Int { cases.filter { $0.previous == $0.expected }.count }
  var searches: [SearchTest] { rows.flatMap { $0.checks ?? [] } }
  let candidate: Bool?
  let p95, gateP95: Double?
  var cases: [Case] { rows.flatMap { $0.cases } }
  var score: Int { rows.map { $0.score }.reduce(0, +) }
}

private let runsDir = project.appendingPathComponent(".local/replay")
private func readTrial() -> Trial? {
  guard let fh = try? FileHandle(forReadingFrom: runsDir.appendingPathComponent("latest.json"))
  else { return nil }
  defer { try? fh.close() }
  guard let data = try? fh.read(upToCount: 512000) else { return nil }
  return try? JSONDecoder().decode(Trial.self, from: data)
}
struct Replay: View {
  @State private var report = readTrial()
  @State private var selected = "Open models"
  @State private var staff = 10
  @State private var rate = 4
  @State private var rank = 16
  @State private var top = 3
  @State private var noise = 100
  @State private var temp = 1.0
  @State private var custom: URL?
  @State private var executing = false
  @State private var error = ""
  @State private var configure = false
  private let box = Color(white: 0.115)
  private let tint = Color(red: 0.42, green: 0.84, blue: 0.73)
  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 16) {
        HStack {
          VStack(alignment: .leading, spacing: 4) {
            Text("Workflow lab").font(.title.bold())
            Text("Local experiment   /   Synthetic records   /   No external actions")
              .foregroundStyle(.secondary)
          }
          Spacer()
          Button("Configure") { configure.toggle() }.popover(isPresented: $configure) {
            settings.padding(22).frame(width: 385)
          }
          Button(executing ? "Running…" : "Run replay · $0", action: start).disabled(executing)
            .buttonStyle(.borderedProminent)
        }
        if !error.isEmpty { Text(error).foregroundStyle(.orange) }
        if let r = report {
          HStack {
            Text(r.model).bold()
            Text("Rank \(r.rank)   ·   Top \(r.top)   ·   \(r.rate)/min   ·   \(r.staff) reviewers")
              .foregroundStyle(.secondary)
            Spacer()
            if let ok = r.candidate {
              Label(
                ok ? "Ready for review" : "Release held",
                systemImage: ok ? "checkmark.circle" : "pause.circle"
              ).foregroundStyle(ok ? tint : .orange)
            } else if r.stage == "Failed" {
              Text("Stopped · incomplete").foregroundStyle(.orange)
            } else {
              Text("\(r.rows.count)/\(r.total)   \(r.stage)").foregroundStyle(tint)
            }
          }.font(.callout)
          HStack {
            stat("Prior → current", "\(r.prior) → \(r.score) / \(r.cases.count)")
            stat(
              "Search → selected",
              "\(r.searches.filter{$0.before}.count) → \(r.searches.filter{$0.selected}.count) / \(r.searches.count)"
            )
            stat("AnTT decisions", "\(r.decisions.count) checked")
            stat(
              "New prompts",
              "\(r.fresh.filter{$0.previous==$0.expected}.count) → \(r.fresh.filter{$0.prediction==$0.expected}.count) / \(r.fresh.count)"
            )
          }
          if !r.loss.isEmpty {
            HStack(spacing: 22) {
              VStack(alignment: .leading) {
                Text("Training loss").font(.headline)
                Text(String(format: "%.3f → %.3f", r.loss.first ?? 0, r.loss.last ?? 0))
                  .monospacedDigit()
                Text("\(r.training ?? 32) examples · 120 steps").font(.caption).foregroundStyle(
                  .secondary)
              }
              Chart(r.loss.indices, id: \.self) { i in
                LineMark(x: .value("Step", i + 1), y: .value("Loss", r.loss[i])).foregroundStyle(
                  tint)
              }.frame(height: 80)
            }.padding(14).background(box, in: RoundedRectangle(cornerRadius: 6))
          }
          if let row = r.rows.first(where: { $0.id == selected }) ?? r.rows.first {
            HStack(alignment: .top, spacing: 14) {
              VStack(alignment: .leading, spacing: 4) {
                Text("PROFILE     /     ROUTING").font(.caption.bold()).foregroundStyle(.secondary)
                  .padding(8)
                ForEach(r.rows) { entry in
                  Button {
                    selected = entry.id
                  } label: {
                    HStack {
                      Text(entry.name).lineLimit(1)
                      Spacer()
                      Text("\(entry.score)/4").foregroundStyle(entry.score == 4 ? tint : .orange)
                        .monospacedDigit()
                    }.padding(8).background(
                      entry.id == row.id ? Color.blue.opacity(0.18) : .clear,
                      in: RoundedRectangle(cornerRadius: 5))
                  }.buttonStyle(.plain)
                }
              }.frame(width: 243)
              detail(row, r)
            }
          }
          HStack {
            Text(
              String(format: "%.1f s   ·   ", r.seconds) + String(r.id.prefix(10))
                + "   ·   Host projection with AnTT decisions"
            ).foregroundStyle(.secondary)
            Spacer()
            Button("Show evidence") {
              if r.id.range(of: "^[a-f0-9]{32}$", options: .regularExpression) != nil {
                NSWorkspace.shared.selectFile(
                  runsDir.appendingPathComponent(r.id + "/report.json").path,
                  inFileViewerRootedAtPath: runsDir.path)
              }
            }
          }
        } else {
          Text("Run the bundled profiles or choose a local profile file in Configure.")
        }
      }.padding(24)
    }.background(Color(white: 0.073)).task {
      while !Task.isCancelled {
        report = readTrial()
        try? await Task.sleep(for: .seconds(1))
      }
    }
  }
  func stat(_ label: String, _ value: String) -> some View {
    VStack(alignment: .leading, spacing: 6) {
      Text(label).foregroundStyle(.secondary)
      Text(value).font(.title2.weight(.medium)).monospacedDigit().lineLimit(1).minimumScaleFactor(
        0.75)
    }.frame(maxWidth: .infinity, alignment: .leading).padding(12).background(
      box, in: RoundedRectangle(cornerRadius: 6))
  }
  func detail(_ row: Trial.Sector, _ trial: Trial) -> some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack {
        Text(row.name).font(.headline)
        Spacer()
        Text(row.owner).foregroundStyle(.secondary)
      }
      Text(row.source + "   /   " + (row.quote.isEmpty ? "No source found" : row.quote))
        .textSelection(.enabled)
      Divider()
      if let checks = row.checks, let first = checks.first {
        Text(first.question).italic()
        Text(
          "Free text  \(checks.filter{$0.before}.count)/2    ·    Selected record  \(checks.filter{$0.selected}.count)/2    ·    Fixed and echoing distractors"
        ).font(.caption).foregroundStyle(tint)
      }
      if trial.stage == "Complete" {
        Probe(run: trial.id, sector: row).id(trial.id + row.id)
        Divider()
      }
      Text("ORIGINAL REQUESTS     /     EXPECTED → PREDICTED").font(.caption.bold())
        .foregroundStyle(.secondary)
      ForEach(row.cases.indices, id: \.self) { i in
        let c = row.cases[i]
        HStack {
          Text(c.prompt).lineLimit(2).help(c.prompt)
          Spacer()
          Text(c.expected + " → " + c.prediction).foregroundStyle(
            c.expected == c.prediction ? tint : .orange
          ).fixedSize()
        }.frame(minHeight: 24)
      }
      Divider()
      if let fresh = row.fresh, !fresh.isEmpty {
        DisclosureGroup(
          "New prompts · " + String(fresh.filter { $0.prediction == $0.expected }.count) + " / "
            + String(fresh.count)
        ) {
          ForEach(fresh.indices, id: \.self) { i in
            let c = fresh[i]
            HStack {
              Text(c.prompt)
              Spacer()
              Text(c.expected + " → " + c.prediction).foregroundStyle(
                c.expected == c.prediction ? tint : .orange)
            }
          }
        }
      }
      Text("SIMULATED RESPONSE TIME   /   P95   ·   TARGET \(row.target) MIN").font(.caption.bold())
        .foregroundStyle(.secondary)
      let loads: [(String, Trial.Load)] = [
        ("Prior burst", row.previousLoad ?? row.burst), ("Scoped reads", row.scoped ?? row.burst),
        ("With reserve", row.recovery ?? row.extra),
      ]
      ForEach(loads.indices, id: \.self) { idx in
        let (label, item) = loads[idx]
        HStack {
          Text(label).frame(width: 130, alignment: .leading)
          ProgressView(value: item.p95, total: max(Double(row.target), item.p95, row.burst.p95))
            .tint(item.p95 > Double(row.target) ? .orange : tint)
          Text(String(format: "%.1f min  ·  %.1f%% late", item.p95, item.late)).monospacedDigit()
            .frame(width: 164, alignment: .trailing)
        }
      }
      Text(
        "600 requests · 3× burst · Three simulated reserve reviewers join when the wait exceeds 30 s."
      ).font(.caption).foregroundStyle(.secondary)
    }.padding(16).frame(maxWidth: .infinity, alignment: .leading).background(
      box, in: RoundedRectangle(cornerRadius: 6))
  }
  var settings: some View {
    VStack(alignment: .leading, spacing: 14) {
      Text("Next experiment").font(.title2.bold())
      Stepper("Requests per minute   \(rate)", value: $rate, in: 1...60)
      Stepper("Reviewers   \(staff)", value: $staff, in: 1...64)
      Stepper("Adapter rank   \(rank)", value: $rank, in: 1...16)
      Stepper("Retrieval depth   \(top)", value: $top, in: 1...10)
      Stepper("Distractor records   \(noise)", value: $noise, in: 0...500, step: 10)
      Text(String(format: "Confidence temperature   %.1f", temp))
      Slider(value: $temp, in: 0.1...2, step: 0.1)
      Divider()
      Text(custom?.lastPathComponent ?? "13 built-in industry profiles")
      HStack {
        Button("Load JSON") {
          let panel = NSOpenPanel()
          panel.allowedContentTypes = [.json]
          if panel.runModal() == .OK { custom = panel.url }
        }
        Button("Save template") {
          let panel = NSSavePanel()
          panel.nameFieldStringValue = "profiles.json"
          if panel.runModal() == .OK, let dest = panel.url {
            do {
              try Data(contentsOf: project.appendingPathComponent("desktop/sectors.json")).write(
                to: dest, options: .atomic)
            } catch { self.error = error.localizedDescription }
          }
        }
        Button("Reset") { custom = nil }
      }
      Text(
        "Use synthetic data only. Local reports retain profile text. Profiles cannot grant access."
      ).foregroundStyle(.secondary)
      Button("Done") { configure = false }
    }
  }
  func start() {
    executing = true
    error = ""
    let child = Process()
    child.executableURL = URL(fileURLWithPath: "/bin/bash")
    child.arguments =
      [
        project.appendingPathComponent("desktop/replay.sh").path, "--staff", String(staff),
        "--rate", String(rate), "--rank", String(rank), "--temperature", String(temp), "--noise",
        String(noise), "--top", String(top),
      ] + (custom.map { ["--profiles", $0.path] } ?? [])
    child.currentDirectoryURL = project
    child.environment = ["HOME": NSHomeDirectory(), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"]
    child.terminationHandler = { p in
      DispatchQueue.main.async {
        executing = false
        if p.terminationStatus != 0 {
          error =
            "Replay failed. Check the profile, local weights and whether another run is active."
        }
      }
    }
    do { try child.run() } catch {
      executing = false
      self.error = error.localizedDescription
    }
  }
}

struct Probe: View {
  let run: String
  let sector: Trial.Sector
  @State private var text = ""
  @State private var answer = ""
  @State private var running = false
  func perform(_ value: String, _ action: String) {
    running = true
    Task {
      answer =
        await Task.detached { try? checkProbe(run, sector.name, value, action) }.value
        ?? "Request failed · no access"
      running = false
    }
  }
  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      HStack {
        Text("Try a request").bold()
        Spacer()
        if let key = sector.record, sector.checks?.isEmpty == false {
          Button("Read " + key) { perform(key, "select") }.disabled(running)
          Button("Revoke for run") { perform(key, "revoke") }.disabled(running)
        }
        Menu("Examples") {
          ForEach(sector.cases.indices, id: \.self) { i in
            Button(sector.cases[i].expected) {
              text = sector.cases[i].prompt
              answer = ""
            }
          }
        }.fixedSize().disabled(running)
      }
      HStack {
        TextField("Synthetic request", text: $text).textFieldStyle(.roundedBorder).disabled(running)
          .onChange(of: text) { _, _ in answer = "" }
        Button(running ? "Checking…" : "Test locally") {
          perform(text, "ask")
        }.disabled(running || !(1...180).contains(text.utf8.count))
      }
      Text(
        answer.isEmpty
          ? "Read uses the selected fixture only. It ignores typed text. Revoke blocks future reads in this run."
          : answer
      ).font(.callout).foregroundStyle(answer.isEmpty ? Color.secondary : Color.primary)
        .textSelection(.enabled)
    }.onAppear { text = sector.cases.first?.prompt ?? "" }
  }
}
private func checkProbe(_ run: String, _ sector: String, _ text: String, _ action: String) throws
  -> String
{
  struct Reply: Decodable {
    let predicted, outcome: String
    let decisions: [Trial.Gate]
  }
  let child = Process()
  let input = Pipe()
  let output = Pipe()
  child.executableURL = URL(fileURLWithPath: "/bin/bash")
  child.arguments = [project.appendingPathComponent("desktop/replay.sh").path, "--probe"]
  child.environment = ["HOME": NSHomeDirectory(), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"]
  child.currentDirectoryURL = project
  child.standardInput = input
  child.standardOutput = output
  try child.run()
  try input.fileHandleForWriting.write(
    contentsOf: JSONEncoder().encode([run, sector, text, action]))
  try input.fileHandleForWriting.close()
  let data = output.fileHandleForReading.readDataToEndOfFile()
  child.waitUntilExit()
  guard child.terminationStatus == 0 else { throw CocoaError(.executableRuntimeMismatch) }
  let response = try JSONDecoder().decode(Reply.self, from: data)
  return response.predicted + "   /   " + response.outcome + "   /   "
    + String(response.decisions.count) + " AnTT checks"
}
