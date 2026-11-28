import AppKit
import WebKit

@MainActor
final class Workspace: NSObject, NSApplicationDelegate, NSWindowDelegate,
                       WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandlerWithReply {
    let runtime: Runtime
    let smoke: Bool
    let probePort: Int?
    private var api: (Service, Ready)?
    private var web: Service?
    private var origin: URL?
    private var window: NSWindow?
    private var view: WKWebView?
    private var preview: NSWindow?
    private var download: Download?
    private var tray: NSStatusItem?
    private var ruleIDs: [String] = []
    private var powerObservers: [NSObjectProtocol] = []
    private var starting = false
    private var retiring = false
    private var reopenRequested = false
    private var quitting = false
    private var smokePhase = 0
    private var saving = false
    private var locale = "en"
    private let messages: [String: [String: String]]

    init(runtime: Runtime, smoke: Bool, probePort: Int?) {
        self.runtime = runtime
        self.smoke = smoke
        self.probePort = probePort
        let file = runtime.directory.appendingPathComponent("native-messages.json")
        messages = (try? JSONDecoder().decode([String: [String: String]].self,
                                             from: Data(contentsOf: file))) ?? [:]
    }

    private func copy(_ key: String) -> String { messages[locale]?[key] ?? messages["en"]?[key] ?? key }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let center = NSWorkspace.shared.notificationCenter
        powerObservers = [
            center.addObserver(forName: NSWorkspace.willSleepNotification, object: nil, queue: .main) {
                [file = runtime.powerFile] _ in try? Data("suspended".utf8).write(to: file, options: .atomic)
            },
            center.addObserver(forName: NSWorkspace.didWakeNotification, object: nil, queue: .main) {
                [file = runtime.powerFile] _ in
                try? Data(String(Int(Date().timeIntervalSince1970 * 1000)).utf8)
                    .write(to: file, options: .atomic)
            },
        ]
        try? FileManager.default.removeItem(at: runtime.powerFile)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "Quit POOKA", action: #selector(NSApplication.terminate(_:)),
                        keyEquivalent: "q")
        let root = NSMenu()
        let item = NSMenuItem()
        item.submenu = appMenu
        root.addItem(item)
        let edits = NSMenu(title: "Edit")
        for (title, action, key, modifiers) in [
            ("Undo", "undo:", "z", NSEvent.ModifierFlags.command),
            ("Redo", "redo:", "z", [.command, .shift]),
            ("Cut", "cut:", "x", .command), ("Copy", "copy:", "c", .command),
            ("Paste", "paste:", "v", .command), ("Select All", "selectAll:", "a", .command),
        ] {
            edits.addItem(withTitle: title, action: NSSelectorFromString(action),
                          keyEquivalent: key).keyEquivalentModifierMask = modifiers
        }
        let editItem = NSMenuItem()
        editItem.submenu = edits
        root.addItem(editItem)
        NSApp.mainMenu = root
        tray = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        tray?.button?.title = "POOKA"
        updateMenu()
        open()
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        open()
        return false
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        quitting = true
        let services = [detachWeb(), api?.0].compactMap { $0 }
        for observer in powerObservers { NSWorkspace.shared.notificationCenter.removeObserver(observer) }
        // A pending AppKit quit runs a nested modal loop. Do not queue its reply on the main dispatch queue.
        DispatchQueue.concurrentPerform(iterations: services.count) { services[$0].stop() }
        return .terminateNow
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        if sender === window && !quitting {
            sender.orderOut(nil)
            return false
        }
        return true
    }

    private func updateMenu() {
        let menu = NSMenu()
        for (text, action) in [(copy("trayOpen"), #selector(open)),
                               (copy("trayUnload"), #selector(unload)),
                               (copy("trayQuit"), #selector(NSApplication.terminate(_:)))] {
            let item = menu.addItem(withTitle: text, action: action, keyEquivalent: "")
            item.target = action == #selector(NSApplication.terminate(_:)) ? NSApp : self
        }
        tray?.menu = menu
    }

    private func alert(_ message: String, detail: String? = nil, accept: String? = nil) -> Bool {
        let alert = NSAlert()
        alert.messageText = message
        alert.informativeText = detail ?? ""
        if let accept {
            alert.addButton(withTitle: copy("cancel"))
            alert.addButton(withTitle: accept).keyEquivalent = ""
            return alert.runModal() == .alertSecondButtonReturn
        }
        alert.addButton(withTitle: "OK")
        alert.runModal()
        return true
    }

    @objc private func open() {
        guard !starting, !quitting else { return }
        if retiring { reopenRequested = true; return }
        if let window {
            window.makeKeyAndOrderFront(nil)
            NSApp.activate(ignoringOtherApps: true)
            return
        }
        starting = true
        let runtime = runtime
        let previous = api
        DispatchQueue.global().async {
            var launchedAPI: Service?
            var launchedWeb: Service?
            do {
                let current: (Service, Ready)
                if let previous {
                    current = previous
                } else {
                    let child = try runtime.startAPI { [weak self] service in
                        DispatchQueue.main.async { self?.serviceStopped(service) }
                    }
                    launchedAPI = child
                    current = (child, try child.waitForReady())
                }
                let token = try randomSecret(32)
                let child = try runtime.startWeb(api: current.1, token: token) { [weak self] service in
                    DispatchQueue.main.async { self?.serviceStopped(service) }
                }
                launchedWeb = child
                let state = try child.waitForReady()
                DispatchQueue.main.async {
                    guard !self.quitting else {
                        DispatchQueue.global().async { child.stop(); current.0.stop() }
                        return
                    }
                    self.api = current
                    self.web = child
                    Task {
                        do {
                            try await self.mount(port: state.port, token: token, api: current.1)
                            self.starting = false
                        } catch {
                            self.starting = false
                            self.fail(copyKey: "startupError")
                        }
                    }
                }
            } catch {
                launchedWeb?.stop()
                launchedAPI?.stop()
                DispatchQueue.main.async {
                    self.starting = false
                    if !self.quitting { self.fail(copyKey: "startupError") }
                }
            }
        }
    }

    private func serviceStopped(_ service: Service) {
        guard !quitting else { return }
        if api?.0 === service {
            api = nil
            fail(copyKey: "serviceExit")
        } else if web === service {
            _ = detachWeb()
            if smoke { fail(copyKey: "workspaceExit") }
            else { _ = alert(copy("workspaceExit")) }
        }
    }

    private func fail(copyKey: String) {
        if smoke {
            FileHandle.standardError.write(Data("WK_FAILURE \(copyKey)\n".utf8))
            let services = [detachWeb(), api?.0].compactMap { $0 }
            for service in services { service.stop() }
            exit(1)
        }
        _ = alert(copy(copyKey))
        NSApp.terminate(nil)
    }

    private func restrict(_ configuration: WKWebViewConfiguration, filters: [String]) async throws {
        let rules = [["trigger": ["url-filter": ".*"], "action": ["type": "block"]]] +
            (filters + ["^blob:", "^data:", "^about:"]).map {
                ["trigger": ["url-filter": $0], "action": ["type": "ignore-previous-rules"]]
            }
        let json = String(decoding: try JSONSerialization.data(withJSONObject: rules), as: UTF8.self)
        let id = "pooka-" + UUID().uuidString
        guard let list = try await WKContentRuleListStore.default().compileContentRuleList(
            forIdentifier: id, encodedContentRuleList: json) else { throw RuntimeError.configuration }
        configuration.userContentController.add(list)
        ruleIDs.append(id)
    }

    private func mount(port: Int, token: String, api: Ready) async throws {
        guard let base = URL(string: "http://127.0.0.1:\(port)"),
              let sessionURL = URL(string: "http://127.0.0.1:\(api.port)/__pooka/desktop-session") else {
            throw RuntimeError.configuration
        }
        struct Credentials: Decodable {
            let access: String
            let refresh: String
        }
        var request = URLRequest(url: sessionURL, timeoutInterval: 15)
        request.httpMethod = "POST"
        request.setValue(runtime.secret, forHTTPHeaderField: "x-agent-kit-session")
        if smoke {
            let (_, denied) = try await constrainedSession.data(for: request)
            guard (denied as? HTTPURLResponse)?.statusCode == 403 else { throw RuntimeError.launch }
        }
        request.setValue(runtime.nativeSessionKey, forHTTPHeaderField: "x-pooka-native-key")
        let (body, response) = try await constrainedSession.data(for: request)
        guard (response as? HTTPURLResponse)?.statusCode == 200 else { throw RuntimeError.launch }
        let credentials = try JSONDecoder().decode(Credentials.self, from: body)
        origin = base
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        try await restrict(config, filters: ["^http://127\\.0\\.0\\.1:\(port)/", "^ws://127\\.0\\.0\\.1:\(port)/"])
        guard !quitting, web?.process.isRunning == true else { throw RuntimeError.launch }
        config.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "pooka")
        let script = """
        (() => {
          if (location.origin !== 'http://127.0.0.1:\(port)' || location.pathname.startsWith('/api/')) return;
          const request = async (method, body) => {
            const r = await fetch('/__pooka/workspace-view', {
              method, headers: body ? {'Content-Type': 'application/json'} : {},
              body: body ? JSON.stringify(body) : undefined
            });
            if (!r.ok) throw Error('Workspace preference failed');
            return r.json();
          };
          const native = Object.freeze({
            socketOrigin: 'ws://' + location.host,
            getWorkspaceView: () => request('GET'),
            setWorkspaceView: async (view) => {
              await request('PUT', view);
              await window.webkit.messageHandlers.pooka.postMessage({type:'reloadMenu'});
            },
            saveApprovedDocument: (room, run, filename) =>
              window.webkit.messageHandlers.pooka.postMessage({type:'save', room, run, filename})
          });
          Object.defineProperty(window, 'agentKitDesktop', {value: native});
        })();
        """
        config.userContentController.addUserScript(WKUserScript(source: script,
            injectionTime: .atDocumentStart, forMainFrameOnly: true))

        for (name, value) in [("pooka_webkit_session", token), ("access_token", credentials.access),
                              ("refresh_token", credentials.refresh)] {
            guard let cookie = HTTPCookie(properties: [.originURL: base, .domain: "127.0.0.1",
                .path: "/", .name: name, .value: value, .version: "0", .sameSitePolicy: "Strict",
                HTTPCookiePropertyKey(rawValue: "HttpOnly"): "TRUE",
                .discard: "TRUE"]), cookie.isHTTPOnly else { throw RuntimeError.configuration }
            await config.websiteDataStore.httpCookieStore.setCookie(cookie)
        }
        guard !quitting, web?.process.isRunning == true else { throw RuntimeError.launch }
        refreshMenu()
        let newView = WKWebView(frame: .zero, configuration: config)
        newView.navigationDelegate = self
        newView.uiDelegate = self
        let newWindow = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1320, height: 860),
            styleMask: [.titled, .closable, .resizable, .miniaturizable], backing: .buffered, defer: false)
        newWindow.title = "POOKA"
        newWindow.minSize = NSSize(width: 720, height: 520)
        newWindow.isReleasedWhenClosed = false
        newWindow.delegate = self
        newWindow.contentView = newView
        window = newWindow
        view = newView
        newWindow.center()
        newWindow.makeKeyAndOrderFront(nil)
        if !smoke { NSApp.activate(ignoringOtherApps: true) }
        newView.load(URLRequest(url: base.appendingPathComponent("chat")))
    }

    private func refreshMenu() {
        let file = runtime.profile.appendingPathComponent("workspace-view.json")
        if let data = try? Data(contentsOf: file),
           let values = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
           let preferred = values["locale"] as? String, ["en","ko"].contains(preferred) {
            locale = preferred
            updateMenu()
        }
    }

    @objc private func unload() {
        guard web != nil, !starting, !retiring,
              alert(copy("unloadQuestion"), detail: copy("unloadDetail"), accept: copy("unload")) else { return }
        retire { }
    }

    private func detachWeb() -> Service? {
        preview?.close()
        preview = nil
        view?.configuration.userContentController.removeScriptMessageHandler(forName: "pooka", contentWorld: .page)
        view?.stopLoading()
        view?.navigationDelegate = nil
        view?.uiDelegate = nil
        window?.contentView = nil
        window?.orderOut(nil)
        view = nil
        window = nil
        origin = nil
        for id in ruleIDs { WKContentRuleListStore.default().removeContentRuleList(forIdentifier: id) { _ in } }
        ruleIDs.removeAll()
        let old = web
        web = nil
        return old
    }

    private func retire(_ after: @escaping () -> Void) {
        guard let child = detachWeb() else { return }
        retiring = true
        DispatchQueue.global().async {
            child.stop()
            DispatchQueue.main.async {
                self.retiring = false
                if !self.quitting {
                    after()
                    if self.reopenRequested {
                        self.reopenRequested = false
                        self.open()
                    }
                }
            }
        }
    }

    private func local(_ url: URL) -> Bool {
        guard let origin else { return false }
        return url.scheme == origin.scheme && url.host == origin.host && url.port == origin.port &&
            url.user == nil && url.password == nil
    }

    private func openExternal(_ url: URL) {
        guard ["http", "https"].contains(url.scheme), url.user == nil, url.password == nil,
              alert(copy("browserQuestion"), detail: url.absoluteString, accept: copy("open")) else { return }
        NSWorkspace.shared.open(url)
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else { decisionHandler(.cancel); return }
        if webView === preview?.contentView {
            decisionHandler(url == webView.url || webView.url == nil && local(url) ? .allow : .cancel)
        } else if local(url) {
            decisionHandler(action.shouldPerformDownload ? .download : .allow)
        } else if action.shouldPerformDownload, url.absoluteString.hasPrefix("blob:" + (origin?.absoluteString ?? "") + "/") {
            decisionHandler(.download)
        } else if ["blob","data","about"].contains(url.scheme), action.targetFrame?.isMainFrame == false {
            decisionHandler(.allow)
        } else {
            decisionHandler(.cancel)
            if action.navigationType == .linkActivated && action.sourceFrame.isMainFrame && action.targetFrame?.isMainFrame == true {
                openExternal(url)
            }
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        let download = response.response is HTTPURLResponse &&
            ((response.response as? HTTPURLResponse)?.value(forHTTPHeaderField: "Content-Disposition")?
                .lowercased().hasPrefix("attachment") == true || !response.canShowMIMEType)
        decisionHandler(download ? .download : .allow)
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        guard webView === view, action.sourceFrame.isMainFrame, action.navigationType == .linkActivated,
              let url = action.request.url else { return nil }
        if local(url), url.path.range(of: #"^/api/(files/[a-fA-F0-9-]{36}|conversations/[a-fA-F0-9-]{36}/workspace/[^/]+(?:/preview)?)$"#,
                                      options: .regularExpression) != nil {
            Task { await openPreview(url) }
        } else if !local(url) {
            openExternal(url)
        }
        return nil
    }

    private func openPreview(_ url: URL) async {
        guard let main = view else { return }
        let config = WKWebViewConfiguration()
        config.websiteDataStore = main.configuration.websiteDataStore
        config.defaultWebpagePreferences.allowsContentJavaScript = false
        let escaped = NSRegularExpression.escapedPattern(for: url.absoluteString)
        guard (try? await restrict(config, filters: ["^" + escaped + "$"])) != nil, view === main else { return }
        preview?.close()
        let viewer = WKWebView(frame: .zero, configuration: config)
        viewer.navigationDelegate = self
        viewer.uiDelegate = self
        let panel = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 980, height: 760),
            styleMask: [.titled, .closable, .resizable], backing: .buffered, defer: false)
        panel.isReleasedWhenClosed = false
        panel.title = copy("preview")
        panel.contentView = viewer
        preview = panel
        panel.center()
        panel.makeKeyAndOrderFront(nil)
        viewer.load(URLRequest(url: url))
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage,
        replyHandler: @escaping (Any?, String?) -> Void) {
        guard message.frameInfo.isMainFrame, message.webView === view,
              let url = message.frameInfo.request.url, local(url), !url.path.hasPrefix("/api/"),
              let body = message.body as? [String: Any], let type = body["type"] as? String else {
            replyHandler(nil, "Workspace required")
            return
        }
        switch type {
        case "reloadMenu":
            refreshMenu()
            replyHandler(true, nil)
        case "save":
            guard !saving, let room = body["room"] as? String, let run = body["run"] as? String,
                  let roomID = UUID(uuidString: room), let runID = UUID(uuidString: run),
                  let filename = body["filename"] as? String, filename.count <= 255 else {
                replyHandler(nil, "Invalid approved document")
                return
            }
            saving = true
            Task {
                let result = await saveApproved(room: roomID, run: runID, filename: filename)
                saving = false
                replyHandler(result, nil)
            }
        default:
            replyHandler(nil, "Unsupported workspace message")
        }
    }

    private func saveApproved(room: UUID, run: UUID, filename: String) async -> [String: Any] {
        guard let main = view, let api else { return ["cancelled": true] }
        let version = run.uuidString.lowercased()
        let stem = String(filename.dropLast(filename.lowercased().hasSuffix(".xlsx") ? 5 : 0))
        let panel = NSSavePanel()
        panel.title = copy("exportTitle") + " · " + version.prefix(8)
        panel.nameFieldStringValue = safeName(stem) + "-" + version.prefix(8) + ".xlsx"
        guard await panel.begin() == .OK, let target = panel.url, view === main else {
            return ["cancelled": true]
        }
        guard let access = await main.configuration.websiteDataStore.httpCookieStore.allCookies()
                .first(where: { $0.name == "access_token" })?.value, view === main,
              let url = URL(string: "http://127.0.0.1:\(api.1.port)/api/v1/conversations/\(room.uuidString.lowercased())/documents/runs/\(version)/approved-file") else {
            return ["error": copy("exportFailure")]
        }
        var request = URLRequest(url: url, timeoutInterval: 60)
        request.setValue("Bearer " + access, forHTTPHeaderField: "Authorization")
        request.setValue(runtime.secret, forHTTPHeaderField: "x-agent-kit-session")
        do {
            let (file, response) = try await constrainedSession.download(for: request)
            guard view === main, let result = response as? HTTPURLResponse,
                  result.statusCode == 200,
                  result.mimeType == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" else {
                return ["error": copy("exportFailure")]
            }
            let resultPath = try publishDownload(file: file, target: target, profile: runtime.profile)
            return ["cancelled": false, "path": resultPath]
        } catch let error as NSError {
            if error.domain == NSPOSIXErrorDomain && error.code == Int(EEXIST) {
                return ["error": copy("exportExists")]
            }
            return ["error": copy("exportFailure")]
        }
    }

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        attach(download)
    }

    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
        attach(download)
    }

    private func attach(_ job: WKDownload) {
        guard download == nil else { job.cancel { _ in }; return }
        let tracker = Download(profile: runtime.profile) { [weak self] success in
            self?.download = nil
            if !success, let self, !self.quitting { _ = self.alert(self.copy("exportFailure")) }
        }
        download = tracker
        job.delegate = tracker
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard smoke, webView === view, smokePhase < 2 else { return }
        smokePhase += 1
        Task { await verifySmoke(webView, phase: smokePhase) }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        let failure = error as NSError
        guard smoke, webView === view, failure.code != NSURLErrorCancelled else { return }
        FileHandle.standardError.write(Data("WK_NAVIGATION \(failure.domain) \(failure.code)\n".utf8))
        fail(copyKey: "smokeFailed")
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        guard webView === view, !quitting else { return }
        if smoke { fail(copyKey: "smokeFailed") }
        else { retire { _ = self.alert(self.copy("workspaceExit")) } }
    }

    func webView(_ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin,
                 initiatedByFrame frame: WKFrameInfo, type: WKMediaCaptureType,
                 decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        decisionHandler(.deny)
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        guard webView === view, frame.isMainFrame, let window,
              let frameURL = frame.request.url, local(frameURL), !frameURL.path.hasPrefix("/api/") else {
            completionHandler(nil)
            return
        }
        let panel = NSOpenPanel()
        panel.canChooseFiles = !parameters.allowsDirectories
        panel.canChooseDirectories = parameters.allowsDirectories
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.beginSheetModal(for: window) { [weak self, weak webView] result in
            guard let self, let webView, webView === self.view, result == .OK else {
                completionHandler(nil)
                return
            }
            completionHandler(panel.urls.filter { outsideProfile($0, profile: self.runtime.profile) })
        }
    }

    private func verifySmoke(_ webView: WKWebView, phase: Int) async {
        do {
            let result = try await webView.callAsyncJavaScript("""
              const auth = await fetch('/api/auth/me');
              const missed = await fetch('/api/workbench/schedules/missed');
              if (!auth.ok || !missed.ok) throw Error('Local session unavailable');
              for (let attempt = 0; attempt < 20 && !document.querySelector('[data-chat-room-heading]'); attempt++) {
                await new Promise(resolve => setTimeout(resolve, 200));
              }
              if (!document.querySelector('[data-chat-room-heading]')) throw Error('Chat did not render');
              const user = await auth.json();
              await new Promise((resolve, reject) => {
                let socket;
                try {
                  socket = new WebSocket(window.agentKitDesktop.socketOrigin + '/api/v1/ws/agent',
                    ['access_token.' + user.access_token, 'chat']);
                } catch {
                  reject(Error('Agent socket unavailable'));
                  return;
                }
                const timeout = setTimeout(() => reject(Error('Agent socket timed out')), 3000);
                socket.onopen = () => { clearTimeout(timeout); socket.close(); resolve(); };
                socket.onerror = () => { clearTimeout(timeout); reject(Error('Agent socket unavailable')); };
              });
              const saved = await window.agentKitDesktop.getWorkspaceView();
              if (phase === 1) {
                await window.agentKitDesktop.setWorkspaceView({...saved, theme:'dark', locale:'ko'});
              } else if (saved.theme !== 'dark' || saved.locale !== 'ko') {
                throw Error('Settings were not restored');
              }
              if (probe) {
                await fetch('http://127.0.0.1:' + probe + '/probe').catch(() => {});
                await new Promise(resolve => {
                  let s;
                  try { s = new WebSocket('ws://127.0.0.1:' + probe + '/probe'); }
                  catch { resolve(); return; }
                  s.onerror = s.onclose = resolve; setTimeout(() => {s.close(); resolve()}, 700);
                });
              }
              return user.id;
            """, arguments: ["phase": phase, "probe": probePort ?? 0], in: nil, contentWorld: .page)
            guard let user = result as? String, let api, let origin else { throw RuntimeError.launch }
            print("WK_READY \(phase) \(api.1.port) \(origin.port!) \(user)")
            fflush(stdout)
            if phase == 1 {
                DispatchQueue.main.asyncAfter(deadline: .now() + 7) {
                    self.retire {
                        print("WK_RETIRED")
                        fflush(stdout)
                        DispatchQueue.main.asyncAfter(deadline: .now() + 5) { self.open() }
                    }
                }
            } else {
                DispatchQueue.main.asyncAfter(deadline: .now() + 3) { NSApp.terminate(nil) }
            }
        } catch {
            let failure = error as NSError
            let messages = ["Local session unavailable", "Agent socket unavailable", "Agent socket timed out",
                            "Settings were not restored", "Chat did not render"]
            let message = failure.userInfo["WKJavaScriptExceptionMessage"] as? String ?? ""
            let diagnostic = messages.first(where: { message.contains($0) }) ?? "code \(failure.code)"
            FileHandle.standardError.write(Data("WK_SCRIPT \(diagnostic)\n".utf8))
            fail(copyKey: "smokeFailed")
        }
    }
}

@MainActor
func runApplication() {
    let app = NSApplication.shared
    let args = CommandLine.arguments
    func argument(_ name: String) -> String? {
        guard let index = args.firstIndex(of: name), index + 1 < args.count else { return nil }
        return args[index + 1]
    }
    let explicit = argument("--user-data-dir")
    let smoke = args.contains("--smoke")
    let fallback = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("POOKA WebKit")
    let profile = explicit.map { URL(fileURLWithPath: $0, isDirectory: true) } ?? fallback
    do {
        guard !smoke || explicit != nil, let resources = Bundle.main.resourceURL else { throw RuntimeError.configuration }
        let runtime = try Runtime(profile: profile, directory: resources.appendingPathComponent("runtime"), demo: smoke)
        let delegate = Workspace(runtime: runtime, smoke: smoke,
                                 probePort: smoke ? argument("--probe-port").flatMap(Int.init) : nil)
        app.setActivationPolicy(.regular)
        app.delegate = delegate
        app.run()
    } catch {
        if case RuntimeError.profileBusy = error {
            FileHandle.standardError.write(Data("POOKA profile is open in another WebKit process.\n".utf8))
        } else {
            FileHandle.standardError.write(Data("Could not open the POOKA WebKit profile.\n".utf8))
        }
        exit(1)
    }
}

MainActor.assumeIsolated { runApplication() }
