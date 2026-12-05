import AppKit
import WebKit

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate {
    var window: NSWindow!
    var webView: WKWebView!
    var server: Process?
    var readyFile: URL!
    var logHandle: FileHandle?
    var attempts = 0
    var support: URL!
    let demo = CommandLine.arguments.contains("--demo") || (Bundle.main.bundleIdentifier?.hasSuffix(".demo") ?? false)

    func applicationDidFinishLaunching(_ notification: Notification) {
        let title = demo ? "Andromeda Access · Demo" : "Andromeda Access"
        let menu = NSMenu()
        let appItem = NSMenuItem()
        menu.addItem(appItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "About Andromeda Access", action: #selector(about), keyEquivalent: "")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "Quit Andromeda Access", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        let editItem = NSMenuItem(title: "Edit", action: nil, keyEquivalent: "")
        let editMenu = NSMenu(title: "Edit")
        for (name, action, key) in [("Undo", "undo:", "z"), ("Cut", "cut:", "x"), ("Copy", "copy:", "c"), ("Paste", "paste:", "v"), ("Select All", "selectAll:", "a")] {
            editMenu.addItem(withTitle: name, action: Selector(action), keyEquivalent: key)
        }
        editItem.submenu = editMenu
        menu.addItem(editItem)
        let fileItem = NSMenuItem(title: "File", action: nil, keyEquivalent: "")
        let fileMenu = NSMenu(title: "File")
        fileMenu.addItem(withTitle: "Show Workspace Folder", action: #selector(showWorkspace), keyEquivalent: "")
        fileItem.submenu = fileMenu
        menu.addItem(fileItem)
        NSApplication.shared.mainMenu = menu
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1240, height: 800),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = title
        window.minSize = NSSize(width: 800, height: 600)
        window.center()
        webView = WKWebView(frame: .zero)
        webView.navigationDelegate = self
        webView.uiDelegate = self
        window.contentView = webView
        window.makeKeyAndOrderFront(nil)
        NSApplication.shared.activate(ignoringOtherApps: true)
        do {
            support = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("Andromeda Access")
            let runtime = support.appendingPathComponent(demo ? "demo/runtime" : "runtime")
            try FileManager.default.createDirectory(at: runtime, withIntermediateDirectories: true)
            readyFile = runtime.appendingPathComponent("launch.json")
            try? FileManager.default.removeItem(at: readyFile)
            let log = runtime.appendingPathComponent("application.log")
            FileManager.default.createFile(atPath: log.path, contents: nil)
            logHandle = try FileHandle(forWritingTo: log)
            let process = Process()
            process.executableURL = Bundle.main.resourceURL!.appendingPathComponent("server/andromeda-server")
            var args = ["--data-dir", support.path, "serve", "--launch-info", readyFile.path]
            if demo { args.append("--demo") }
            process.arguments = args
            process.standardOutput = logHandle
            process.standardError = logHandle
            try process.run()
            server = process
            waitForServer()
        } catch { failure(error.localizedDescription) }
    }

    func waitForServer() {
        if let data = try? Data(contentsOf: readyFile),
           let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let address = json["url"] as? String, let url = URL(string: address) {
            webView.load(URLRequest(url: url))
            return
        }
        attempts += 1
        if attempts > 150 || server?.isRunning == false {
            failure("Could not start the application. Details are saved in " + support.path + "/runtime/application.log")
            return
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.1) { self.waitForServer() }
    }

    func failure(_ text: String) {
        let alert = NSAlert()
        alert.messageText = "Andromeda Access"
        alert.informativeText = text
        alert.runModal()
        NSApplication.shared.terminate(nil)
    }

    @objc func about() {
        let alert = NSAlert()
        alert.messageText = "Andromeda Access 0.1"
        alert.informativeText = "Local card and access-controller management."
        alert.runModal()
    }

    @objc func showWorkspace() {
        NSWorkspace.shared.open(demo ? support.appendingPathComponent("demo") : support)
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.beginSheetModal(for: window) { response in
            completionHandler(response == .OK ? panel.urls : nil)
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ notification: Notification) {
        if server?.isRunning == true { server?.terminate() }
        try? logHandle?.close()
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
