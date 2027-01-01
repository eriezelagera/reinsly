import Foundation
import Security

@objc protocol Discovery {
    func locate(reply: @escaping (NSXPCListenerEndpoint) -> Void)
}

@objc protocol VerifierPort {
    func ping(reply: @escaping (Bool) -> Void)
    func request(_ operation: String, data: Data, reply: @escaping (Data?) -> Void)
}

struct Peer {
    let name: String
    let uid: uid_t
    let requirement: String

    init(service: String, uid: uid_t, team: String, identifier: String, codeHash: String) throws {
        try check(uid > 0 && matches(service, "[A-Za-z0-9.-]+") && matches(team, "[A-Z0-9]{10}"))
        try check(matches(identifier, "[A-Za-z0-9.-]+") && matches(codeHash, "[0-9a-f]{40}"))
        name = service
        self.uid = uid
        requirement = "anchor apple generic and identifier \"\(identifier)\" and " +
            "certificate leaf[subject.OU] = \"\(team)\" and cdhash H\"\(codeHash)\""
        var parsed: SecRequirement?
        try check(SecRequirementCreateWithString(requirement as CFString, [], &parsed) == errSecSuccess)
    }
}

// Instantiate separate listeners and exact code/UID pins per role. No operation
// can select a role. Launchd provisioning is deliberately outside this package.
@available(macOS 15, *)
final class Endpoint: NSObject, NSXPCListenerDelegate, Discovery, VerifierPort {
    private let session = NSXPCListener.anonymous()
    func locate(reply: @escaping (NSXPCListenerEndpoint) -> Void) { reply(session.endpoint) }
    func ping(reply: @escaping (Bool) -> Void) { reply(true) }
    let caller: Peer
    let handle: (String, Data) throws -> Data

    init(_ peer: Peer, handle: @escaping (String, Data) throws -> Data) {
        caller = peer
        self.handle = handle
    }

    func start() -> NSXPCListener {
        let listener = NSXPCListener(machServiceName: caller.name)
        session.setConnectionCodeSigningRequirement(caller.requirement)
        session.delegate = self
        session.activate()
        listener.setConnectionCodeSigningRequirement(caller.requirement)
        listener.delegate = self
        listener.activate()
        return listener
    }

    func listener(_ listener: NSXPCListener, shouldAcceptNewConnection connection: NSXPCConnection) -> Bool {
        guard connection.effectiveUserIdentifier == caller.uid else { return false }
        connection.exportedInterface = NSXPCInterface(with: listener === session ? VerifierPort.self : Discovery.self)
        connection.exportedObject = self
        connection.activate()
        return true
    }

    func request(_ operation: String, data: Data, reply: @escaping (Data?) -> Void) {
        guard NSXPCConnection.current()?.effectiveUserIdentifier == caller.uid, operation.utf8.count <= 32, data.count <= 65536,
              let answer = try? handle(operation, data), answer.count <= 65536 else { return reply(nil) }
        reply(answer)
    }
}

protocol Channel {
    func call(_ operation: String, _ data: Data) throws -> Data
}

@available(macOS 15, *)
struct Remote: Channel {
    let peer: Peer

    func call(_ operation: String, _ data: Data) throws -> Data {
        try check(data.count <= 65536)
        // The named connection can reconnect. Never send payloads over it.
        let discovery = NSXPCConnection(machServiceName: peer.name, options: .privileged)
        discovery.setCodeSigningRequirement(peer.requirement)
        discovery.remoteObjectInterface = NSXPCInterface(with: Discovery.self)
        discovery.activate()
        defer { discovery.invalidate() }
        let resolver = discovery.synchronousRemoteObjectProxyWithErrorHandler { _ in }
        var endpoint: NSXPCListenerEndpoint?
        (resolver as? Discovery)?.locate { endpoint = $0 }
        guard let endpoint, discovery.effectiveUserIdentifier == peer.uid else { throw Failure.blocked }

        // A restarted service cannot inherit the anonymous listener endpoint.
        let link = NSXPCConnection(listenerEndpoint: endpoint)
        link.interruptionHandler = { [weak link] in link?.invalidate() }
        link.setCodeSigningRequirement(peer.requirement)
        link.remoteObjectInterface = NSXPCInterface(with: VerifierPort.self)
        link.activate()
        defer { link.invalidate() }
        let proxy = link.synchronousRemoteObjectProxyWithErrorHandler { _ in }
        guard let port = proxy as? VerifierPort else { throw Failure.blocked }
        return try Self.exchange(port, operation, data, peer.uid) { link.effectiveUserIdentifier }
    }

    static func exchange(_ port: VerifierPort, _ operation: String, _ data: Data,
                         _ expected: uid_t, uid: () -> uid_t) throws -> Data {
        var ready = false
        port.ping { ready = $0 }
        try check(ready && uid() == expected)
        var answer: Data?
        port.request(operation, data: data) { answer = $0 }
        guard let answer, answer.count <= 65536, uid() == expected else {
            throw Failure.blocked
        }
        return answer
    }
}

struct BrokerQuery: Codable {
    let action: Action
    let binding: String
}

struct Completion: Codable {
    let action: Action
    let proof: Proof
}

extension Verifier {
    // Bind only to the broker's listener. The public port exports lookup alone.
    func brokerRequest(_ operation: String, _ data: Data) throws -> Data {
        if operation == "complete" {
            let reply = try Wire.read(Completion.self, data)
            try complete(reply.action, reply.proof)
            return Data()
        }
        try check(operation == "take" || operation == "observe")
        let query = try Wire.read(BrokerQuery.self, data)
        return try Wire.encode(ticket(query.action, binding: query.binding, observeOnly: operation == "observe"))
    }
}

struct PrivateChannel: BrokerChannel {
    let service: any Channel

    func take(_ action: Action, binding: String, observeOnly: Bool) throws -> Ticket {
        let query = BrokerQuery(action: action, binding: binding)
        return try Wire.read(Ticket.self, service.call(observeOnly ? "observe" : "take", Wire.encode(query)))
    }

    func finish(_ action: Action, _ proof: Proof) throws {
        let data = try Wire.encode(Completion(action: action, proof: proof))
        try check(try service.call("complete", data).isEmpty)
    }
}

// Construct each endpoint inside its own provisioned process. Retain both the
// endpoint and the listener. Only the protected scheduler reaches the broker.
@available(macOS 15, *)
extension Endpoint {
    static func owner(caller: Peer, decision: OwnerDecision, witness: any Witness) throws -> Endpoint {
        try check(caller.uid != geteuid() && geteuid() != 0)
        return Endpoint(caller) { op, bytes in
            try check(op == Role.owner.rawValue)
            return try decision.respond(bytes) { details in
                // A failed or interrupted UI attempt also closes its challenge.
                try witness.insert("owner." + sha(bytes), Data([1]))
                try OwnerDecision.authenticate(details)
            }
        }
    }

    static func delivery(scheduler: Peer, broker: Broker) throws -> Endpoint {
        try check(scheduler.uid != geteuid() && geteuid() != 0)
        return Endpoint(scheduler) { op, bytes in
            try check(op == "deliver" || op == "reconcile")
            let request = try Wire.read(BrokerQuery.self, bytes)
            try broker.deliver(request.action, binding: request.binding, observeOnly: op == "reconcile")
            return Data()
        }
    }
}
