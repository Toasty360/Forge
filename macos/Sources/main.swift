import AppKit
import Foundation
import WebKit

final class ForgeAppDelegate: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKUIDelegate, WKNavigationDelegate {
    private var window: NSWindow!
    private var webView: WKWebView!
    private var serverProcess: Process?
    private let port = 47821
    private var serverURL: URL { URL(string: "http://127.0.0.1:\(port)/")! }

    private var repoRoot: String {
        if let env = ProcessInfo.processInfo.environment["ROBLOX_FORGE_ROOT"], !env.isEmpty {
            return env
        }
        // Check Info.plist ForgeRepoRoot first, then walk up from .app bundle
        if let plistRoot = Bundle.main.object(forInfoDictionaryKey: "ForgeRepoRoot") as? String,
           FileManager.default.fileExists(atPath: plistRoot) {
            return plistRoot
        }
        return (NSHomeDirectory() as NSString).appendingPathComponent("Desktop/Projects/RobloxForge")
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.appearance = NSAppearance(named: .darkAqua)
        setupMenu()
        setupWindow()
        startBackendAndLoad()
    }

    func applicationWillTerminate(_ notification: Notification) {
        if let proc = serverProcess, proc.isRunning {
            proc.terminate()
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        return true
    }

    private func setupMenu() {
        let mainMenu = NSMenu()

        // App menu
        let appItem = NSMenuItem()
        mainMenu.addItem(appItem)
        let appMenu = NSMenu(title: "Roblox Forge")
        appMenu.addItem(withTitle: "About Roblox Forge", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Open Roblox Project…", action: #selector(openWorkspaceDialog), keyEquivalent: "o")
        appMenu.addItem(withTitle: "Reload Studio", action: #selector(reloadWebView), keyEquivalent: "r")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Quit Roblox Forge", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu

        // Edit menu (enables Cmd+C/V/X/A/Z inside inputs and AGY chat!)
        let editItem = NSMenuItem()
        mainMenu.addItem(editItem)
        let editMenu = NSMenu(title: "Edit")
        editMenu.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        editMenu.addItem(withTitle: "Redo", action: Selector(("redo:")), keyEquivalent: "Z")
        editMenu.addItem(.separator())
        editMenu.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = editMenu

        NSApp.mainMenu = mainMenu
    }

    private func setupWindow() {
        let config = WKWebViewConfiguration()
        config.userContentController.add(self, name: "forgeNative")
        config.preferences.setValue(true, forKey: "developerExtrasEnabled")

        let rect = NSRect(x: 0, y: 0, width: 1380, height: 880)
        window = NSWindow(
            contentRect: rect,
            styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
            backing: .buffered,
            defer: false
        )
        window.title = "Roblox Forge"
        window.titleVisibility = .hidden
        window.titlebarAppearsTransparent = true
        window.isMovableByWindowBackground = false
        window.backgroundColor = NSColor(calibratedRed: 0.06, green: 0.063, blue: 0.078, alpha: 1.0)
        window.setFrameAutosaveName("RobloxForgeMainWindow")
        window.center()

        webView = WKWebView(frame: rect, configuration: config)
        webView.uiDelegate = self
        webView.navigationDelegate = self
        webView.setValue(false, forKey: "drawsBackground")

        let loadingHTML = """
        <!doctype html><html><body style="margin:0;height:100vh;display:grid;place-items:center;
        background:#131417;color:#e6e8ec;font-family:-apple-system,BlinkMacSystemFont,sans-serif;">
        <div style="text-align:center">
          <div style="font-size:18px;font-weight:650;margin-bottom:8px;color:#f59e0b">Roblox Forge</div>
          <div style="font-size:12px;color:#9aa1ae">Starting local 3D pipeline &amp; AGY server…</div>
        </div></body></html>
        """
        webView.loadHTMLString(loadingHTML, baseURL: nil)

        window.contentView = webView
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    private let requiredVersion = "2.0.0"

    private func startBackendAndLoad() {
        checkHealth { [weak self] alive, version, oldPid in
            guard let self = self else { return }
            if alive && version == self.requiredVersion {
                DispatchQueue.main.async { self.webView.load(URLRequest(url: self.serverURL)) }
                return
            }
            if alive, let pid = oldPid, pid > 0 {
                kill(pid_t(pid), SIGTERM)
                DispatchQueue.global().asyncAfter(deadline: .now() + 0.45) {
                    self.launchPythonServer()
                    self.waitForHealth(attempts: 40)
                }
                return
            }
            self.launchPythonServer()
            self.waitForHealth(attempts: 40)
        }
    }

    private func launchPythonServer() {
        let root = repoRoot
        let pythonPath = (root as NSString).appendingPathComponent(".venv/bin/python")
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: pythonPath)
        proc.arguments = ["-m", "server.desktop_app", "--port", "\(port)"]
        proc.currentDirectoryURL = URL(fileURLWithPath: root)

        let logDir = (NSHomeDirectory() as NSString).appendingPathComponent(".cache/roblox-forge")
        try? FileManager.default.createDirectory(atPath: logDir, withIntermediateDirectories: true)
        let logPath = (logDir as NSString).appendingPathComponent("server.log")
        FileManager.default.createFile(atPath: logPath, contents: nil)
        if let fh = FileHandle(forWritingAtPath: logPath) {
            fh.seekToEndOfFile()
            proc.standardOutput = fh
            proc.standardError = fh
        }

        var env = ProcessInfo.processInfo.environment
        let home = NSHomeDirectory()
        env["PYTHONPATH"] = root
        env["ROBLOX_FORGE_APP_HTML"] = (root as NSString).appendingPathComponent("web/dist/index.html")
        env["PATH"] = "\(home)/.local/bin:/opt/homebrew/bin:/usr/local/bin:" + (env["PATH"] ?? "/usr/bin:/bin")
        proc.environment = env

        do {
            try proc.run()
            self.serverProcess = proc
        } catch {
            DispatchQueue.main.async {
                let alert = NSAlert()
                alert.messageText = "Failed to start Roblox Forge backend"
                alert.informativeText = "Could not launch \(pythonPath):\n\(error.localizedDescription)"
                alert.runModal()
            }
        }
    }

    private func checkHealth(completion: @escaping (Bool, String?, Int32?) -> Void) {
        var req = URLRequest(url: URL(string: "http://127.0.0.1:\(port)/api/health")!)
        req.timeoutInterval = 0.8
        URLSession.shared.dataTask(with: req) { data, resp, _ in
            if let http = resp as? HTTPURLResponse, http.statusCode == 200, let data = data,
               let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
                let ver = obj["version"] as? String
                let pid = (obj["pid"] as? NSNumber)?.int32Value
                completion(true, ver, pid)
            } else {
                completion(false, nil, nil)
            }
        }.resume()
    }

    private func waitForHealth(attempts: Int) {
        if attempts <= 0 {
            DispatchQueue.main.async {
                self.webView.loadHTMLString(
                    "<html><body style='background:#131417;color:#f87171;font-family:-apple-system;padding:32px'><h3>Backend timed out starting on 127.0.0.1:\(self.port)</h3><p>Check ~/.cache/roblox-forge/server.log</p></body></html>",
                    baseURL: nil
                )
            }
            return
        }
        checkHealth { [weak self] alive, _, _ in
            guard let self = self else { return }
            if alive {
                DispatchQueue.main.async { self.webView.load(URLRequest(url: self.serverURL)) }
            } else {
                DispatchQueue.global().asyncAfter(deadline: .now() + 0.25) {
                    self.waitForHealth(attempts: attempts - 1)
                }
            }
        }
    }

    @objc private func reloadWebView() {
        webView.reload()
    }

    @objc private func openWorkspaceDialog() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        panel.prompt = "Open Roblox Project"
        panel.beginSheetModal(for: window) { [weak self] response in
            guard response == .OK, let url = panel.url else { return }
            let escaped = url.path
                .replacingOccurrences(of: "\\", with: "\\\\")
                .replacingOccurrences(of: "'", with: "\\'")
            self?.webView.evaluateJavaScript("window.__forgeSelectWorkspace && window.__forgeSelectWorkspace('\(escaped)');")
        }
    }

    // JS -> Native bridge
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let body = message.body as? [String: Any],
              let action = body["action"] as? String else { return }
        if action == "pickWorkspace" {
            DispatchQueue.main.async { self.openWorkspaceDialog() }
        }
    }

    // Native file picker for <input type="file"> (importing ref images)
    func webView(
        _ webView: WKWebView,
        runOpenPanelWith parameters: WKOpenPanelParameters,
        initiatedByFrame frame: WKFrameInfo,
        completionHandler: @escaping ([URL]?) -> Void
    ) {
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.beginSheetModal(for: window) { response in
            completionHandler(response == .OK ? panel.urls : nil)
        }
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let delegate = ForgeAppDelegate()
app.delegate = delegate
app.run()
