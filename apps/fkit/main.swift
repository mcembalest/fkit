// app: FKit
// FKit: a menu bar palette over fkit's tools, shown as the word "fkit" (a dot while a tool runs). Click the icon or press ⌥⌘K to search and run tools;
// drop a file on the icon to see the tools that take it. Runs fkit's GUI server (server.ts) for the palette.
import AppKit
import Carbon.HIToolbox
import WebKit

let fkit = Bundle.main.bundleURL.deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
let port = ProcessInfo.processInfo.environment["FK_PORT"] ?? "4747"
let palette = URL(string: "http://localhost:\(port)/palette")!

// The page can't see dropped files' paths: take the drop here and hand the paths to it.
final class Web: WKWebView {
    var onDrop: ([String]) -> Void = { _ in }
    override func performDragOperation(_ s: NSDraggingInfo) -> Bool {
        let urls = s.draggingPasteboard.readObjects(forClasses: [NSURL.self]) as? [URL] ?? []
        evaluateJavaScript("document.body.classList.remove('dragging')")
        onDrop(urls.filter(\.isFileURL).map(\.path))
        return !urls.isEmpty
    }
}

// Drops on the menu bar icon; clicks pass through to the app.
final class DropView: NSView {
    var onDrop: ([String]) -> Void = { _ in }
    var onClick: (NSEvent) -> Void = { _ in }
    override init(frame: NSRect) { super.init(frame: frame); registerForDraggedTypes([.fileURL]); autoresizingMask = [.width, .height] }
    required init?(coder: NSCoder) { nil }
    override func draggingEntered(_ s: NSDraggingInfo) -> NSDragOperation { .copy }
    override func performDragOperation(_ s: NSDraggingInfo) -> Bool {
        let urls = s.draggingPasteboard.readObjects(forClasses: [NSURL.self]) as? [URL] ?? []
        onDrop(urls.filter(\.isFileURL).map(\.path)); return !urls.isEmpty
    }
    override func mouseDown(with e: NSEvent) { onClick(e) }
    override func rightMouseDown(with e: NSEvent) { onClick(e) }
}

final class App: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKNavigationDelegate {
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    let popover = NSPopover()
    var web: Web!
    var server: Process?
    var pending: [String]?

    func applicationDidFinishLaunching(_ n: Notification) {
        startServer()
        let cfg = WKWebViewConfiguration()
        for name in ["copy", "close", "busy"] { cfg.userContentController.add(self, name: name) }
        web = Web(frame: NSRect(x: 0, y: 0, width: 820, height: 620), configuration: cfg)
        web.setValue(false, forKey: "drawsBackground")
        web.navigationDelegate = self
        web.onDrop = { [weak self] in self?.drop($0) }
        load()
        let vc = NSViewController(); vc.view = web
        popover.contentViewController = vc
        popover.contentSize = web.frame.size
        popover.behavior = .transient

        let b = item.button!
        b.image = menuBarImage("fkit")
        let dv = DropView(frame: b.bounds)
        dv.onDrop = { [weak self] in self?.drop($0) }
        dv.onClick = { [weak self] e in self?.click(e) }
        b.addSubview(dv)
        hotKey()
    }

    // reuse a server that is already up (fk gui), else start one and stop it on quit
    func startServer() {
        if let u = URL(string: "http://localhost:\(port)/api/tools"), (try? Data(contentsOf: u)) != nil { return }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/zsh")
        p.arguments = ["-lc", "exec bun server.ts"]
        p.currentDirectoryURL = fkit
        var env = ProcessInfo.processInfo.environment; env["FK_NO_OPEN"] = "1"; p.environment = env
        p.standardOutput = FileHandle.nullDevice; p.standardError = FileHandle.nullDevice
        try? p.run(); server = p
    }
    func applicationWillTerminate(_ n: Notification) { server?.terminate() }

    func load() { web.load(URLRequest(url: palette)) }
    // the server may still be starting: retry
    func webView(_ w: WKWebView, didFailProvisionalNavigation n: WKNavigation!, withError e: Error) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { self.load() }
    }
    func webView(_ w: WKWebView, didFinish n: WKNavigation!) {
        if let p = pending { pending = nil; send(p) }
    }

    func click(_ e: NSEvent) {
        if e.type == .rightMouseDown || e.modifierFlags.contains(.control) {
            let m = NSMenu()
            m.addItem(withTitle: "Open Tools Folder", action: #selector(openTools), keyEquivalent: "").target = self
            m.addItem(withTitle: "Reload Tools", action: #selector(reloadTools), keyEquivalent: "r").target = self
            m.addItem(.separator())
            m.addItem(withTitle: "Quit FKit", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
            item.menu = m; item.button?.performClick(nil); item.menu = nil
        } else { toggle() }
    }
    @objc func openTools() { NSWorkspace.shared.open(fkit.appendingPathComponent("tools")) }
    @objc func reloadTools() { web.evaluateJavaScript("window.reload && window.reload()") }

    func toggle() { popover.isShown ? popover.performClose(nil) : show() }
    func show() {
        guard let b = item.button else { return }
        if !popover.isShown { popover.show(relativeTo: b.bounds, of: b, preferredEdge: .minY) }
        NSApp.activate(ignoringOtherApps: true)
        web.window?.makeFirstResponder(web)
        web.evaluateJavaScript("window.reload && window.reload(); window.focusSearch && window.focusSearch()")
    }
    func drop(_ paths: [String]) {
        guard !paths.isEmpty else { return }
        show()
        web.isLoading ? (pending = paths) : send(paths)
    }
    func send(_ paths: [String]) {
        guard let j = try? JSONSerialization.data(withJSONObject: paths), let s = String(data: j, encoding: .utf8) else { return }
        web.evaluateJavaScript("window.drop && window.drop(\(s))")
    }

    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) {
        switch m.name {
        case "copy": if let s = m.body as? String { NSPasteboard.general.clearContents(); NSPasteboard.general.setString(s, forType: .string) }
        case "close": popover.performClose(nil)
        case "busy": item.button?.image = menuBarImage("fkit", dot: (m.body as? Bool) ?? false)   // a tool is running
        default: break
        }
    }

    // ⌥⌘K from anywhere (Carbon hot keys need no Accessibility permission)
    func hotKey() {
        var spec = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        InstallEventHandler(GetApplicationEventTarget(), { _, _, ctx in
            let me = Unmanaged<App>.fromOpaque(ctx!).takeUnretainedValue()
            DispatchQueue.main.async { me.toggle() }
            return noErr
        }, 1, &spec, Unmanaged.passUnretained(self).toOpaque(), nil)
        var ref: EventHotKeyRef?
        RegisterEventHotKey(UInt32(kVK_ANSI_K), UInt32(cmdKey | optionKey), EventHotKeyID(signature: OSType(0x464B4954), id: 1),
                            GetApplicationEventTarget(), 0, &ref)
    }
}

let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
