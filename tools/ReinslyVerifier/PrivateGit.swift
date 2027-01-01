import Foundation

// Bare repository provisioned in the broker's private container. No checkout,
// mutable index, smudge filters, user credentials, or inherited Git settings.
struct PrivateGit: RefStore {
    let directory: URL
    let configDigest: String

    private func capture(_ args: [String], input: Data? = nil, limit: Int) throws -> Data {
        guard let canonical = realpath(directory.path, nil) else { throw Failure.blocked }
        defer { free(canonical) }
        try check(geteuid() != 0 && String(cString: canonical).utf8.elementsEqual(directory.path.utf8))
        var info = stat()
        try check(lstat(directory.path, &info) == 0 && info.st_uid == geteuid() && info.st_mode & 0o077 == 0)
        for name in ["objects/info/alternates", "objects/info/http-alternates", "commondir", "shallow"] {
            try check(lstat(directory.appendingPathComponent(name).path, &info) == -1 && errno == ENOENT)
        }
        let config = try Data(contentsOf: directory.appendingPathComponent("config"))
        try check(sha(config) == configDigest)
        let git = Process()
        git.executableURL = URL(fileURLWithPath: "/usr/bin/git")
        git.currentDirectoryURL = directory
        git.environment = ["PATH": "/usr/bin:/bin", "HOME": "/var/empty", "GIT_CONFIG_NOSYSTEM": "1",
                           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_NO_REPLACE_OBJECTS": "1",
                           "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"]
        git.arguments = ["--git-dir=.", "-c", "core.hooksPath=/dev/null",
                         "-c", "core.fsmonitor=false", "-c", "gc.auto=0"] + args
        let output = Pipe()
        git.standardOutput = output
        git.standardError = FileHandle.nullDevice
        git.standardInput = FileHandle.nullDevice
        let pipe = Pipe()
        if input != nil { git.standardInput = pipe }
        try git.run()
        if let input {
            do {
                try pipe.fileHandleForWriting.write(contentsOf: input)
                try pipe.fileHandleForWriting.close()
            } catch {
                git.terminate()
                throw error
            }
        }
        var bytes = Data()
        let reader = output.fileHandleForReading
        do {
            while let chunk = try reader.read(upToCount: min(65536, limit - bytes.count + 1)), !chunk.isEmpty {
                try check(bytes.count + chunk.count <= limit)
                bytes.append(chunk)
            }
        } catch {
            try? reader.close()
            if git.isRunning { git.terminate() }
            git.waitUntilExit()
            throw error
        }
        git.waitUntilExit()
        try check(git.terminationStatus == 0)
        return bytes
    }

    private func run(_ args: [String], input: Data? = nil) throws -> String {
        let bytes = try capture(args, input: input, limit: 65536)
        guard let text = String(data: bytes, encoding: .utf8) else { throw Failure.blocked }
        return text.trimmingCharacters(in: .newlines)
    }

    // The observer and reviewer independently build this input from their own
    // immutable stores. Do not accept a patch, path list or sample from the caller.
    func reviewInput(_ request: Request, limit: Int = 8_388_608) throws -> Data {
        guard let tree = request.tree, oid(tree), oid(request.base), oid(request.main) else {
            throw Failure.blocked
        }
        try check(try run(["cat-file", "-t", tree]) == "tree")
        var result = try Wire.encode(request)
        let bases = request.main == request.base ? [request.base] : [request.main, request.base]
        for base in bases {
            result.append(Data(("\n" + base + "\n").utf8))
            try check(result.count < limit && limit <= 8_388_608)
            let diff = try capture(["diff", "--binary", "--full-index", "--no-ext-diff", "--no-textconv",
                                "--no-renames", "--no-color", "--ignore-submodules=none",
                                base, tree, "--"], limit: limit - result.count)
            try check(!diff.isEmpty)
            result.append(diff)
        }
        return result
    }

    // Data and expected digest originate at the protected immutable snapshot store.
    func ingest(_ pack: Data, expected: String) throws {
        try check(!pack.isEmpty && pack.count <= 268435456 && sha(pack) == expected)
        _ = try run(["index-pack", "--strict", "--stdin"], input: pack)
    }

    func materialize(_ bytes: Data, head: String, tree: String, base: String) throws {
        try check(try run(["cat-file", "-t", tree]) == "tree" && run(["cat-file", "-t", base]) == "commit")
        try check(try run(["hash-object", "-w", "-t", "commit", "--stdin"], input: bytes) == head)
        _ = try run(["fsck", "--strict", "--no-dangling", head])
    }

    func read(_ ref: String) throws -> String {
        let row = try run(["for-each-ref", "--format=%(refname) %(objectname) %(symref)", ref])
        if row.isEmpty { return zero }
        let fields = row.components(separatedBy: " ")
        try check(fields.count == 3 && fields[0] == ref && oid(fields[1]) && fields[2].isEmpty)
        return fields[1]
    }

    func applied(_ transaction: String, head: String) throws -> Bool {
        try check(oid(transaction))
        return try read("refs/reinsly/transactions/" + transaction) == head
    }

    func advance(_ ref: String, from old: String, to new: String,
                 transaction: String, revalidate: () throws -> Void) throws {
        try check(oid(transaction) && matches(ref, "refs/heads/[a-z0-9/-]+"))
        try check(oid(old) && oid(new) && old != new && new != zero)
        try check(try read(ref) == old)
        if old != zero { _ = try run(["merge-base", "--is-ancestor", old, new]) }
        // Both refs live in the broker-only store. Require this action-specific
        // marker and the intended head, even when recovering after a lost reply.
        let changes = "update \(ref) \(new) \(old)\ncreate refs/reinsly/transactions/\(transaction) \(new)\n"
        try revalidate()
        _ = try run(["update-ref", "--no-deref", "--stdin"], input: Data(changes.utf8))
    }
}
