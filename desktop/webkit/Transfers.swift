import AppKit
import Darwin
import WebKit

func safeName(_ proposed: String) -> String {
    let invalid = CharacterSet(charactersIn: "/\\:*?\"<>|").union(.controlCharacters)
    let name = proposed.components(separatedBy: invalid).joined(separator: "_")
    return name.isEmpty || name == "." || name == ".." ? "POOKA" : String(name.prefix(180))
}

func outsideProfile(_ url: URL, profile: URL) -> Bool {
    let privatePath = profile.resolvingSymlinksInPath().standardizedFileURL.path
    let path = url.resolvingSymlinksInPath().standardizedFileURL.path
    return path != privatePath && !path.hasPrefix(privatePath + "/")
}

func permittedTarget(_ selection: URL, profile: URL) throws -> URL {
    let dir = selection.deletingLastPathComponent().resolvingSymlinksInPath()
    guard outsideProfile(dir, profile: profile) else {
        throw RuntimeError.configuration
    }
    return dir.appendingPathComponent(selection.lastPathComponent)
}

func publishDownload(file: URL, target selection: URL, profile: URL) throws -> String {
    let target = try permittedTarget(selection, profile: profile)
    let pending = target.deletingLastPathComponent().appendingPathComponent(".pooka-copy-" + UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: pending) }
    try FileManager.default.copyItem(at: file, to: pending)
    guard chmod(pending.path, 0o600) == 0 else {
        throw NSError(domain: NSPOSIXErrorDomain, code: Int(errno))
    }
    guard link(pending.path, target.path) == 0 else {
        throw NSError(domain: NSPOSIXErrorDomain, code: Int(errno))
    }
    return target.path
}

final class NoRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

let constrainedSession: URLSession = {
    let configuration = URLSessionConfiguration.ephemeral
    configuration.httpShouldSetCookies = false
    configuration.urlCache = nil
    configuration.connectionProxyDictionary = ["HTTPEnable": 0, "HTTPSEnable": 0, "SOCKSEnable": 0]
    return URLSession(configuration: configuration, delegate: NoRedirect(), delegateQueue: nil)
}()

@MainActor
final class Download: NSObject, WKDownloadDelegate {
    let profile: URL
    let completed: (Bool) -> Void
    private var work: URL?
    private var target: URL?
    private var pending: URL?

    init(profile: URL, completed: @escaping (Bool) -> Void) {
        self.profile = profile
        self.completed = completed
    }

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse,
                  suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = safeName(suggestedFilename)
        guard panel.runModal() == .OK, let destination = panel.url else {
            completionHandler(nil)
            completed(true)
            return
        }
        do {
            target = try permittedTarget(destination, profile: profile)
            let scratch = FileManager.default.temporaryDirectory
                .appendingPathComponent("pooka-download-" + UUID().uuidString)
            try FileManager.default.createDirectory(at: scratch, withIntermediateDirectories: false,
                                                    attributes: [.posixPermissions: 0o700])
            work = scratch
            pending = scratch.appendingPathComponent("download")
            completionHandler(pending)
        } catch {
            completionHandler(nil)
            completed(false)
        }
    }

    func downloadDidFinish(_ download: WKDownload) {
        defer { cleanup() }
        guard let pending, let target else { completed(false); return }
        completed((try? publishDownload(file: pending, target: target, profile: profile)) != nil)
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        cleanup()
        completed(false)
    }

    private func cleanup() {
        if let work { try? FileManager.default.removeItem(at: work) }
    }
}
