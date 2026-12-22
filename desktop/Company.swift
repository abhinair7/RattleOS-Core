import SwiftUI
import WebKit

// Only the business apps use WebKit. No bridge from JavaScript to the shell.
@MainActor final class CompanySession: ObservableObject {
    @Published var url: URL?
    @Published var failed = false
    private var server: Process?
    private var lifetime: Pipe?

    func start() async {
        guard server == nil else { return }
        failed = false
        let process = Process(), output = Pipe(), input = Pipe()
        process.currentDirectoryURL = project
        process.environment = ["HOME": NSHomeDirectory(), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"]
        process.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        process.arguments = ["-I", project.appendingPathComponent("desktop/workspace.py").path]
        process.standardOutput = output
        process.standardInput = input
        do {
            try process.run()
            server = process
            lifetime = input
            let data = await Task.detached { output.fileHandleForReading.availableData }.value
            guard server === process else { return }
            guard let link = String(data: data, encoding: .utf8),
                  let target = URL(string: link.trimmingCharacters(in: .whitespacesAndNewlines)),
                  target.scheme == "http", target.host == "127.0.0.1",
                  target.port != nil, target.fragment?.count == 32 else {
                stop()
                failed = true
                return
            }
            url = target
        } catch { failed = true }
    }

    func stop() {
        url = nil
        try? lifetime?.fileHandleForWriting.close()
        lifetime = nil
        server = nil
    }
}

struct CompanyView: NSViewRepresentable {
    let url: URL
    final class Navigation: NSObject, WKNavigationDelegate {
        let port: Int?
        init(_ url: URL) { port = url.port }
        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                     decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            let target = action.request.url
            let local = target?.scheme == "http" && target?.host == "127.0.0.1" && target?.port == port
            decisionHandler(local ? .allow : .cancel)
        }
    }
    func makeCoordinator() -> Navigation { Navigation(url) }
    func makeNSView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.userContentController.addUserScript(WKUserScript(
            source: "window.rattleManualOnly = true", injectionTime: .atDocumentStart, forMainFrameOnly: false))
        let view = WKWebView(frame: .zero, configuration: config)
        view.navigationDelegate = context.coordinator
        view.load(URLRequest(url: url))
        return view
    }
    func updateNSView(_ view: WKWebView, context: Context) {}
}

struct CompanyWindow: View {
    @Environment(\.openWindow) private var open
    @StateObject private var session = CompanySession()
    var body: some View {
        VStack(spacing: 0) {
            if let url = session.url {
                CompanyView(url: url)
            } else if session.failed {
                Text("Company apps unavailable in this checkout.")
            } else {
                ProgressView()
            }
        }.toolbar {
            ToolbarItem(placement:.navigation) {
                Label("Local · Models off · Setup read-only",systemImage:"lock.shield")
                    .font(.caption).foregroundStyle(.secondary)
            }
            ToolbarItem(placement:.primaryAction) {
                Button {open(id:"workspace")} label: {
                    Label("System",systemImage:"cpu").labelStyle(.titleAndIcon)
                }.keyboardShortcut(",",modifiers:.command)
            }
        }.frame(minWidth: 960, minHeight: 680)
            .task { await session.start() }
            .onDisappear { session.stop() }
    }
}
