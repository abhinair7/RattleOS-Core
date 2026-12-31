import SwiftUI
import WebKit

/// Runs Rattle OS beside the app and says where it is. It ends with this window. If it stops by itself, it is started again.
@MainActor final class CompanySession: ObservableObject {
  @Published var url: URL?
  @Published var trouble: String?
  private var server: Process?
  private var lifetime: Pipe?
  private var began = Date()
  private var said = ""

  func start() {
    guard server == nil else { return }
    trouble = nil
    said = ""
    began = Date()
    let process = Process()
    let output = Pipe()
    let errors = Pipe()
    let input = Pipe()
    process.currentDirectoryURL = project
    process.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
    process.arguments = ["-I", project.appendingPathComponent("desktop/workspace.py").path]
    process.standardInput = input
    process.standardOutput = output
    process.standardError = errors
    output.fileHandleForReading.readabilityHandler = { [weak self] file in
      let data = file.availableData
      if data.isEmpty { file.readabilityHandler = nil }
      let lines = String(decoding: data, as: UTF8.self).split(whereSeparator: \.isNewline)
      guard let link = lines.compactMap({ Self.link(String($0)) }).last else { return }
      Task { @MainActor in if self?.url != link { self?.url = link } }
    }
    errors.fileHandleForReading.readabilityHandler = { [weak self] file in
      let data = file.availableData
      if data.isEmpty { file.readabilityHandler = nil }
      let text = String(decoding: data, as: UTF8.self)
      Task { @MainActor in if let self { self.said = String((self.said + text).suffix(4000)) } }
    }
    process.terminationHandler = { [weak self] ended in
      Task { @MainActor in self?.ended(ended) }
    }
    do {
      try process.run()
      server = process
      lifetime = input
    } catch { trouble = error.localizedDescription }
  }

  /// Only Rattle OS on this computer, with its private key.
  nonisolated private static func link(_ line: String) -> URL? {
    guard let url = URL(string: line.trimmingCharacters(in: .whitespaces)), url.scheme == "http",
      url.host == "127.0.0.1", url.port != nil, url.fragment?.count == 32
    else { return nil }
    return url
  }

  private func ended(_ process: Process) {
    guard server === process else { return }  // It was asked to end.
    server = nil
    lifetime = nil
    if url != nil, Date().timeIntervalSince(began) > 10 { return start() }
    url = nil
    let last = said.split(whereSeparator: \.isNewline).last.map(String.init)
    trouble = last ?? "It ended without saying why."
  }

  func stop() {
    let input = lifetime
    server = nil
    lifetime = nil
    url = nil
    try? input?.fileHandleForWriting.close()
  }
}

/// The desktop itself. No bridge from its scripts to the app. Links to other places open in the browser.
struct CompanyView: NSViewRepresentable {
  let url: URL

  @MainActor final class Keeper: NSObject, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    var shown: URL?
    private var saved: URL?

    private func ours(_ url: URL?) -> Bool {
      url?.scheme == "http" && url?.host == "127.0.0.1" && url?.port == shown?.port
    }

    private func outside(_ url: URL?) {
      if let url, ["http", "https"].contains(url.scheme ?? "") { NSWorkspace.shared.open(url) }
    }

    func webView(
      _ view: WKWebView, decidePolicyFor action: WKNavigationAction,
      decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
    ) {
      if action.shouldPerformDownload { return decisionHandler(.download) }
      if ours(action.request.url) { return decisionHandler(.allow) }
      if action.navigationType == .linkActivated { outside(action.request.url) }
      decisionHandler(.cancel)
    }

    func webView(
      _ view: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
      for action: WKNavigationAction, windowFeatures: WKWindowFeatures
    ) -> WKWebView? {
      outside(action.request.url)
      return nil
    }

    // The microphone, for speaking to it. macOS asks the person once as well.
    func webView(
      _ view: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin,
      initiatedByFrame frame: WKFrameInfo, type: WKMediaCaptureType,
      decisionHandler: @escaping (WKPermissionDecision) -> Void
    ) {
      let here = origin.host == "127.0.0.1" && origin.port == shown?.port
      decisionHandler(here && type == .microphone ? .grant : .deny)
    }

    func webView(
      _ view: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
      initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void
    ) {
      let panel = NSOpenPanel()
      panel.allowsMultipleSelection = parameters.allowsMultipleSelection
      panel.canChooseDirectories = parameters.allowsDirectories
      panel.canChooseFiles = !parameters.allowsDirectories
      panel.begin { completionHandler($0 == .OK ? panel.urls : nil) }
    }

    // Files go to Downloads, as in a browser. Nothing there is replaced.
    func webView(
      _ view: WKWebView, navigationAction action: WKNavigationAction, didBecome download: WKDownload
    ) { download.delegate = self }

    func download(
      _ download: WKDownload, decideDestinationUsing response: URLResponse,
      suggestedFilename name: String, completionHandler: @escaping (URL?) -> Void
    ) {
      let files = FileManager.default
      guard let folder = files.urls(for: .downloadsDirectory, in: .userDomainMask).first else {
        return completionHandler(nil)
      }
      let given = URL(fileURLWithPath: (name as NSString).lastPathComponent)
      var file = folder.appendingPathComponent(given.lastPathComponent)
      var n = 2
      while files.fileExists(atPath: file.path) {
        let stem = given.deletingPathExtension().lastPathComponent + " \(n)"
        file = folder.appendingPathComponent(stem).appendingPathExtension(given.pathExtension)
        n += 1
      }
      saved = file
      completionHandler(file)
    }

    func downloadDidFinish(_ download: WKDownload) {
      guard let saved else { return }
      DistributedNotificationCenter.default().post(
        name: .init("com.apple.DownloadFileFinished"), object: saved.path)
    }

    // If the page's own process ends, for example because memory ran out, the page comes back by itself.
    func webViewWebContentProcessDidTerminate(_ view: WKWebView) {
      if let shown { view.load(URLRequest(url: shown)) }
    }
  }

  func makeCoordinator() -> Keeper { Keeper() }

  func makeNSView(context: Context) -> WKWebView {
    let config = WKWebViewConfiguration()
    config.mediaTypesRequiringUserActionForPlayback = []
    config.userContentController.addUserScript(
      WKUserScript(
        source: "window.rattleApp = true", injectionTime: .atDocumentStart, forMainFrameOnly: true))
    let view = WKWebView(frame: .zero, configuration: config)
    view.navigationDelegate = context.coordinator
    view.uiDelegate = context.coordinator
    return view
  }

  func updateNSView(_ view: WKWebView, context: Context) {
    guard context.coordinator.shown != url else { return }
    context.coordinator.shown = url
    view.load(URLRequest(url: url))
  }
}

struct CompanyWindow: View {
  @Environment(\.openWindow) private var open
  @StateObject private var session = CompanySession()
  var body: some View {
    Group {
      if let url = session.url {
        CompanyView(url: url)
      } else if let trouble = session.trouble {
        VStack(spacing: 14) {
          Text("Rattle OS didn’t start").font(.title2)
          Text(trouble).foregroundStyle(.secondary).textSelection(.enabled).frame(maxWidth: 520)
          Button("Try again") { session.start() }.keyboardShortcut(.defaultAction)
        }.multilineTextAlignment(.center).padding(40)
      } else {
        ProgressView()
      }
    }.frame(maxWidth: .infinity, maxHeight: .infinity)
      .frame(minWidth: 960, minHeight: 680)
      .onAppear {
        // What belongs to the engineering studio is asked for when the app is opened with it.
        let studio: Set = ["--replay", "--indicator-run", "--demo-product"]
        if !studio.isDisjoint(with: ProcessInfo.processInfo.arguments) { open(id: "studio") }
        session.start()
      }
      .onDisappear { session.stop() }
  }
}
