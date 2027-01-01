import Foundation

#if REINSLY_CLIENT
// Installed alongside the verifier client by the administrator. Only these
// read-only operations cross the public port. No endpoint overrides or shell.
@main
struct Reader {
    struct Settings: Codable {
        let service, identifier, team, codeHash: String
        let uid: uid_t
    }

    static func main() {
        do {
            guard #available(macOS 15, *), CommandLine.arguments.count == 2,
                  let binary = Bundle.main.executableURL?.resolvingSymlinksInPath() else { throw Failure.blocked }
            let op = CommandLine.arguments[1]
            try check(["verify", "status", "tests"].contains(op))
            let directory = binary.deletingLastPathComponent()
            try check(matches(directory.path, "/Library/ReinslyShipping/[a-f0-9]{64}"))
            let file = directory.appendingPathComponent("server.json")
            for url in [directory.deletingLastPathComponent(), directory, file] {
                var info = stat()
                try check(lstat(url.path, &info) == 0 && info.st_uid == 0 && info.st_mode & 0o022 == 0)
                try check(info.st_mode & S_IFMT == (url == file ? S_IFREG : S_IFDIR))
            }
            let settings = try Wire.read(Settings.self, Data(contentsOf: file))
            let peer = try Peer(service: settings.service, uid: settings.uid, team: settings.team,
                                identifier: settings.identifier, codeHash: settings.codeHash)
            var input = Data()
            while let chunk = try FileHandle.standardInput.read(upToCount: 65537), !chunk.isEmpty {
                input.append(chunk)
                try check(input.count <= 65536)
            }
            let result = try Remote(peer: peer).call(op, input)
            try FileHandle.standardOutput.write(contentsOf: result)
        } catch {
            exit(1)
        }
    }
}
#endif

@available(macOS 15, *)
final class Service {
    private let endpoints: [Endpoint]
    private var listeners: [NSXPCListener] = []

    init(coordinator: Coordinator, reader: Peer, scheduler: Peer, broker: Peer) throws {
        let peers = [reader, scheduler, broker]
        try check(Set(peers.map(\.uid)).count == 3 && !peers.contains { $0.uid == geteuid() })
        try check(Set(peers.map(\.name)).count == 3 && Set(peers.map(\.requirement)).count == 3)
        try check(geteuid() != 0)
        endpoints = [
            Endpoint(reader, handle: coordinator.service.lookup),
            Endpoint(broker, handle: coordinator.service.brokerRequest),
            Endpoint(scheduler) { op, data in
                if op == "tests" { return try coordinator.tests(data) }
                guard op == "phase" else { throw Failure.blocked }
                return try coordinator.phase(data)
            }
        ]
    }

    func start() throws {
        try check(listeners.isEmpty)
        listeners = endpoints.map { $0.start() }
    }
}
