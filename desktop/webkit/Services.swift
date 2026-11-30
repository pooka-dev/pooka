import Darwin
import Foundation
import Security

enum RuntimeError: Error {
    case configuration
    case profileBusy
    case launch
    case timeout
}

func randomSecret(_ count: Int) throws -> String {
    var bytes = [UInt8](repeating: 0, count: count)
    guard SecRandomCopyBytes(kSecRandomDefault, count, &bytes) == errSecSuccess else {
        throw RuntimeError.configuration
    }
    return bytes.map { String(format: "%02x", $0) }.joined()
}

struct Ready: Decodable, Sendable {
    let port: Int
}

// Readiness state is locked. Process ownership and shutdown are serialized by Workspace.
final class Service: @unchecked Sendable {
    let process = Process()
    private let input = Pipe()
    private let output = Pipe()
    private let announced = DispatchSemaphore(value: 0)
    private let exited = DispatchSemaphore(value: 0)
    private let lock = NSLock()
    private var ready: Ready?
    private var pending = Data()

    init(executable: URL, script: URL, directory: URL, environment: [String: String],
         onExit: @escaping (Service) -> Void) throws {
        process.executableURL = executable
        process.arguments = [script.path]
        process.currentDirectoryURL = directory
        process.environment = environment
        process.standardInput = input
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice

        output.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let bytes = handle.availableData
            if bytes.isEmpty {
                handle.readabilityHandler = nil
            } else {
                self?.receive(bytes)
            }
        }
        process.terminationHandler = { [weak self] _ in
            guard let self else { return }
            self.announced.signal()
            self.exited.signal()
            onExit(self)
        }
        try process.run()
    }

    private func receive(_ bytes: Data) {
        lock.lock()
        defer { lock.unlock() }
        guard ready == nil else { return }
        pending.append(bytes)
        let prefix = Data("AGENTKIT_READY ".utf8)
        while let newline = pending.firstIndex(of: 10) {
            let line = pending[..<newline]
            if line.starts(with: prefix),
               let record = try? JSONDecoder().decode(Ready.self, from: line.dropFirst(prefix.count)),
               (1...65535).contains(record.port) {
                ready = record
                pending.removeAll()
                announced.signal()
                return
            }
            pending.removeSubrange(...newline)
        }
        if pending.count > 128 * 1024 { pending.removeAll() }
    }

    func waitForReady() throws -> Ready {
        guard announced.wait(timeout: .now() + 120) == .success else { throw RuntimeError.timeout }
        lock.lock()
        defer { lock.unlock() }
        guard process.isRunning, let ready else { throw RuntimeError.launch }
        return ready
    }

    func stop() {
        try? input.fileHandleForWriting.close()
        if process.isRunning, exited.wait(timeout: .now() + 4) == .timedOut, process.isRunning {
            kill(process.processIdentifier, SIGKILL)
            process.waitUntilExit()
        }
        output.fileHandleForReading.readabilityHandler = nil
    }
}

final class Runtime: Sendable {
    let profile: URL
    let directory: URL
    let secret: String
    let nativeSessionKey: String
    private let signingKey: String
    private let descriptor: Int32
    private let demo: Bool
    private let baseEnvironment: [String: String]

    init(profile: URL, directory: URL, demo: Bool) throws {
        self.profile = profile.resolvingSymlinksInPath()
        self.directory = directory
        self.demo = demo
        secret = try randomSecret(32)
        nativeSessionKey = try randomSecret(32)
        let fs = FileManager.default
        try fs.createDirectory(at: self.profile, withIntermediateDirectories: true,
                               attributes: [.posixPermissions: 0o700])
        let lockURL = self.profile.appendingPathComponent(".webkit.lock")
        let fd = open(lockURL.path, O_CREAT | O_RDWR | O_NOFOLLOW | O_CLOEXEC, 0o600)
        guard fd >= 0 else { throw RuntimeError.configuration }
        guard flock(fd, LOCK_EX | LOCK_NB) == 0 else {
            close(fd)
            throw RuntimeError.profileBusy
        }
        do {
            let file = self.profile.appendingPathComponent("signing-key")
            if !fs.fileExists(atPath: file.path) {
                try Data(randomSecret(48).utf8).write(to: file, options: .withoutOverwriting)
                try fs.setAttributes([.posixPermissions: 0o600], ofItemAtPath: file.path)
            }
            signingKey = try String(contentsOf: file, encoding: .utf8)
            guard signingKey.range(of: "^[a-f0-9]{96}$", options: .regularExpression) != nil else {
                throw RuntimeError.configuration
            }
        } catch {
            close(fd)
            throw error
        }
        descriptor = fd
        let home = fs.homeDirectoryForCurrentUser.path
        let path = [home + "/.local/bin", "/opt/homebrew/bin", "/usr/local/bin",
                    "/usr/bin", "/bin", "/usr/sbin", "/sbin"]
        baseEnvironment = [
            "HOME": home, "USER": NSUserName(), "PATH": path.joined(separator: ":"),
            "TMPDIR": fs.temporaryDirectory.path, "LANG": "en_US.UTF-8",
            "AGENT_KIT_SESSION": secret, "DEBUG": "false", "COOKIE_SECURE": "false",
            "NEXT_TELEMETRY_DISABLED": "1",
        ]
    }

    deinit { close(descriptor) }

    private var backend: URL { directory.appendingPathComponent("backend") }
    var powerFile: URL { profile.appendingPathComponent("monitor-power") }

    func startAPI(_ onExit: @escaping (Service) -> Void) throws -> Service {
        let media = profile.appendingPathComponent("media")
        let database = media.appendingPathComponent("pooka.sqlite3")
        let legacy = media.appendingPathComponent("agent_kit.sqlite3")
        let fs = FileManager.default
        let selected = !fs.fileExists(atPath: database.path) && fs.fileExists(atPath: legacy.path)
            ? legacy : database
        var env = baseEnvironment
        let bin = backend.appendingPathComponent(".bin")
        env.merge([
            "SECRET_KEY": signingKey, "API_KEY": String(signingKey.prefix(42)),
            "ENVIRONMENT": "local", "AI_MODEL": demo ? "demo" : "cli",
            "PII_MODE": "rules", "PII_STRICT": "true",
            "MEDIA_DIR": media.path, "OFFICE_WORKSPACE_DIR": media.appendingPathComponent("workspaces").path,
            "SQLITE_DB_PATH": selected.path, "POOKA_MONITOR_POWER_STATE": powerFile.path,
            "POOKA_WEBKIT_SESSION_SECRET": nativeSessionKey,
            "OFFICECLI_BIN": bin.appendingPathComponent("officecli").path,
            "KORDOC_DIR": bin.appendingPathComponent("kordoc").path,
            "ARCHIFY_DIR": bin.appendingPathComponent("archify").path,
            "NODE_BIN": directory.appendingPathComponent("node").path,
            "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1", "PYTHONNOUSERSITE": "1",
            "ORT_DISABLE_TELEMETRY": "1",
        ]) { _, value in value }
        return try Service(executable: directory.appendingPathComponent("python/bin/python3"),
                           script: directory.appendingPathComponent("sidecar.py"),
                           directory: backend, environment: env, onExit: onExit)
    }

    func startWeb(api: Ready, token: String, onExit: @escaping (Service) -> Void) throws -> Service {
        var env = baseEnvironment
        env.merge([
            "BACKEND_URL": "http://127.0.0.1:\(api.port)", "NODE_ENV": "production",
            "AGENT_KIT_WEB_SESSION": token, "POOKA_WEBKIT_PROFILE": profile.path,
            "POOKA_SMOKE_DEMO": demo ? "1" : "0",
        ]) { _, value in value }
        return try Service(executable: directory.appendingPathComponent("node"),
                           script: directory.appendingPathComponent("web.cjs"),
                           directory: directory.appendingPathComponent("web"),
                           environment: env, onExit: onExit)
    }
}
