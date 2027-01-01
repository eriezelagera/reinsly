import CryptoKit
import Foundation

func blocked(_ work: () throws -> Void) throws {
    do { try work() } catch { return }
    throw Failure.blocked
}

final class Memory: Witness {
    var entries: [String: Data] = [:]
    func read(_ slot: String) throws -> Data? { entries[slot] }
    func insert(_ slot: String, _ value: Data) throws {
        try check(entries[slot] == nil)
        entries[slot] = value
    }
}

struct Local: Channel {
    let process: (String, Data) throws -> Data
    func call(_ operation: String, _ data: Data) throws -> Data { try process(operation, data) }
}

final class Clock {
    var now = 1_800_000_000
    var revoked = false
    func read(_ profile: Profile) throws -> Int {
        try check(!revoked)
        return now
    }
}

extension PrivateGit {
    func advance(_ ref: String, from: String, to: String, revalidate: () throws -> Void) throws {
        try advance(ref, from: from, to: to, transaction: Wire.digest(UUID().uuidString), revalidate: revalidate)
    }
}

// The protected write below must wait for an in-flight public read.
struct BusyChannel: BrokerChannel, @unchecked Sendable {
    let journal: Journal
    let channel: PrivateChannel
    func take(_ action: Action, binding: String, observeOnly: Bool) throws -> Ticket {
        try channel.take(action, binding: binding, observeOnly: observeOnly)
    }
    func finish(_ action: Action, _ proof: Proof) throws {
        let entered = DispatchSemaphore(value: 0)
        let release = DispatchSemaphore(value: 0)
        DispatchQueue.global().async {
            try? journal.access(write: false) { _, _ in
                entered.signal()
                _ = release.wait(timeout: .now() + 5)
            }
        }
        try check(entered.wait(timeout: .now() + 5) == .success)
        DispatchQueue.global().asyncAfter(deadline: .now() + 0.15) { release.signal() }
        try channel.finish(action, proof)
    }
}

struct LostReply: BrokerChannel {
    let channel: PrivateChannel
    func take(_ action: Action, binding: String, observeOnly: Bool) throws -> Ticket {
        try channel.take(action, binding: binding, observeOnly: observeOnly)
    }
    var persist = false
    func finish(_ action: Action, _ proof: Proof) throws {
        if persist { try channel.finish(action, proof) }
        throw Failure.blocked
    }
}

final class Probe: NSObject, VerifierPort {
    var received = false
    func ping(reply: @escaping (Bool) -> Void) { reply(true) }
    func request(_ operation: String, data: Data, reply: @escaping (Data?) -> Void) {
        received = true
        reply(data)
    }
}

@main
struct Trials {
    static func output(_ data: Data) {
        FileHandle.standardOutput.write(data + Data([10]))
    }

    static func main() { do { try run() } catch { FileHandle.standardError.write(Data("Trial error: \(error)\n".utf8)); exit(1) } }

    nonisolated static func run() throws {
        let root = URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
        let identity = Identity(name: "Fixture", email: "1+fixture@users.noreply.github.com")
        let keys = Dictionary(uniqueKeysWithValues: Role.allCases.map { ($0.rawValue, Curve25519.Signing.PrivateKey()) })
        let raw = Data(readLine()!.utf8)
        let context = try Wire.read(Context<Request>.self, raw)
        let pre = context.request
        let profile = Profile(epoch: sha(Data("epoch".utf8)), trial: sha(Data("trial".utf8)),
                              gate: sha(Data("gate".utf8)), policy: pre.policy, main: pre.main, base: pre.base,
                              branch: pre.branch, scope: pre.scope, risk: pre.risk, checkout: context.checkout,
                              author: "author", reviewer: "reviewer", identities: try [identity.hashes(), identity.hashes()],
                              keys: keys.mapValues { $0.publicKey.rawRepresentation })
        let clock = Clock()
        let witness = Memory()
        let state = root.appendingPathComponent("state")
        let journal = Journal(directory: state, witness: witness, profile: profile, authorize: clock.read)
        let verifier = Verifier(journal: journal)
        let pack = try Data(contentsOf: root.appendingPathComponent("pack"))
        func bare(_ name: String) throws -> PrivateGit {
            let path = root.appendingPathComponent(name)
            let pin = try sha(Data(contentsOf: path.appendingPathComponent("config")))
            let repo = PrivateGit(directory: path, configDigest: pin)
            try blocked { try repo.ingest(pack, expected: zero) }
            try repo.ingest(pack, expected: sha(pack))
            return repo
        }
        let repo = try bare("broker")
        let remote = try bare("remote")
        let data = Data("Full independently captured review input".utf8)
        func producer(_ role: Role) -> Producer {
            Producer(profile: profile, role: role, key: keys[role.rawValue]!, clock: clock.read)
        }
        var challengeCount = 0
        var observed = pre
        var source: Snapshot?
        var captured: Data?
        let inspector = Local { _, bytes in
            try blocked { _ = try producer(.runner).inspect(bytes) { _ in throw Failure.blocked } }
            return try producer(.inspector).inspect(bytes) { _ in
                var checks: [String: Data] = [:]
                for name in observed.checks where !["independent_review", "offline"].contains(name) {
                    checks[name] = Data("verified fixture \(name)".utf8)
                }
                return Inspection(request: observed, input: try observed.tree == nil ? data : repo.reviewInput(observed), gate: profile.gate, checks: checks)
            }
        }
        let runner = Local { _, bytes in
            func run(_ status: Int32) throws -> Data {
                try producer(.runner).test(bytes) { _ in
                    TestRun(snapshot: source!, suite: data, output: data, exitStatus: status, finished: clock.now)
                }
            }
            try blocked { _ = try run(1) }
            return try run(0)
        }
        let reviewer = Local { _, bytes in
            let proof = try producer(.reviewer).review(bytes) { _ in
                let token = try Wire.digest(observed)
                let marker = "Reinsly-Review: \(token) author reviewer independent"
                let report = Data("PASS\n\(observed.tree ?? observed.base)\n\(marker)\n".utf8)
                let meta = Review(author: "author", reviewer: "reviewer", provenance: "independent",
                                  eligible: true, isolated: true, fresh: true, outstanding: 0)
                return ReviewRun(request: observed, input: try observed.tree == nil ? data : remote.reviewInput(observed), report: report, identity: meta)
            }
            if observed.delivery?.through == "push" {
                let request = try Wire.read(TaskInput<Request>.self, bytes)
                let inspectorProof = try Wire.read(Proof.self, inspector.call("inspector", bytes))
                let run = try Wire.read(Proof.self, proof).statement
                for verdict in ["FAIL", "BLOCKED", "PASS"] {
                    let malformed = Data((verdict + "\n").utf8) + run.report!
                    let full = try remote.reviewInput(observed)
                    try blocked {
                        _ = try producer(.reviewer).review(bytes) { _ in
                            ReviewRun(request: observed, input: full, report: malformed, identity: run.review!)
                        }
                    }
                    let invalid = Assertion(challenge: run.challenge, role: .reviewer, issued: run.issued,
                        sources: ["independent_review": sha(malformed), "review_input": sha(full)],
                        review: run.review, report: malformed)
                    let other = Proof(statement: invalid, signature: try keys["reviewer"]!.signature(for: Wire.encode(invalid)))
                    try blocked { _ = try verifier.authorize(request.context, [inspectorProof, other]) }
                    try check(challengeCount == 0)
                }
            }
            captured = proof
            return proof
        }
        let decision = OwnerDecision(profile: profile, key: keys["owner"]!, time: clock.read)
        let owner = Local { _, bytes in
            try decision.respond(bytes) { text in
                try check(text.contains("commit + push") && text.contains(observed.tree!))
                challengeCount += 1
            }
        }
        let service = Coordinator(service: verifier, inspector: inspector, reviewer: reviewer,
                                  runner: runner, owner: owner)
        try blocked { _ = try verifier.lookup("verify", raw) }
        try blocked { _ = try Wire.read(Context<Request>.self, raw + Data([32])) }
        try blocked { _ = try Wire.read(Context<Request>.self, Data(repeating: 32, count: 65537)) }
        let wrongKey = Producer(profile: profile, role: .inspector, key: keys["reviewer"]!, clock: clock.read)
        let sample = Challenge(profile: try Wire.digest(profile), binding: try Wire.digest(context),
                               nonce: "fixture", started: clock.now, previous: nil)
        let packet = try Wire.encode(TaskInput(context: context, job: sample, evidence: []))
        try blocked { _ = try wrongKey.inspect(packet) { _ in fatalError("untrusted producer reached observer") } }
        let real = try Wire.read(Proof.self, inspector.call("inspector", packet))
        let corrupt = Proof(statement: real.statement, signature: Data(repeating: 0, count: 64))
        try blocked { try corrupt.verify(.inspector, for: sample, profile: profile, now: clock.now) }
        try blocked { try real.verify(.reviewer, for: sample, profile: profile, now: clock.now) }
        try blocked { _ = try service.phase(Data("{\"version\": 1, ".utf8) + raw.dropFirst()) }
        var altered = context
        altered.request.checks.removeLast()
        try blocked { _ = try service.phase(Wire.encode(altered)) }
        altered = context
        altered.request.policy = zero
        try blocked { _ = try service.phase(Wire.encode(altered)) }
        altered = context
        altered.origin += "/other"
        try blocked { _ = try service.phase(Wire.encode(altered)) }
        let before = try service.phase(raw)
        try check(try verifier.lookup("verify", raw) == before && challengeCount == 0)
        try blocked { _ = try service.phase(raw) }
        output(before)
        let input = Data(readLine()!.utf8)
        let test = try Wire.read(Context<Snapshot>.self, input)
        source = test.request
        clock.now += 2
        var superseded = test
        superseded.request.tree = sha(Data("earlier tree".utf8))
        source = superseded.request
        _ = try service.tests(Wire.encode(superseded))
        try blocked { _ = try service.tests(input) }
        try verifier.supersede(Wire.digest(superseded))
        try blocked { _ = try verifier.lookup("tests", input) }
        try blocked { _ = try service.tests(Wire.encode(superseded)) }
        source = test.request
        let result = try service.tests(input)
        try blocked { _ = try service.tests(input) }
        output(result)
        let postData = Data(readLine()!.utf8)
        let post = try Wire.read(Context<Request>.self, postData)
        observed = post.request
        let complete = try repo.reviewInput(observed)
        try check(complete.suffix(8) == Data("+after\r\n".utf8))
        try blocked { _ = try repo.reviewInput(observed, limit: complete.count - 1) }
        var wrong = post
        wrong.request.tests = zero
        try blocked { _ = try service.phase(Wire.encode(wrong)) }
        let stale = captured!
        let replay = Coordinator(service: verifier, inspector: inspector, reviewer: Local { _, _ in stale },
                                 runner: runner, owner: owner)
        var earlier = post
        earlier.request.delivery!.through = "commit"
        earlier.request.delivery!.old = nil
        observed = earlier.request
        try blocked { _ = try replay.phase(Wire.encode(earlier)) }
        try check(challengeCount == 0)
        try blocked { _ = try service.phase(postData) }
        try verifier.supersede(Wire.digest(earlier))
        try blocked { _ = try verifier.lookup("tests", input) }
        _ = try service.tests(input)
        try blocked { _ = try service.phase(Wire.encode(earlier)) }
        var different = post
        different.request.delivery = Plan(through: "postflight")
        observed = different.request
        let partial = Local { _, bytes in
            try producer(.reviewer).review(bytes) { _ in
                let token = try Wire.digest(observed)
                let marker = "Reinsly-Review: \(token) author reviewer independent"
                let report = Data("PASS\n\(observed.tree!)\n\(marker)\n".utf8)
                return ReviewRun(request: observed, input: data, report: report,
                                 identity: Review(author: "author", reviewer: "reviewer", provenance: "independent",
                                                  eligible: true, isolated: true, fresh: true, outstanding: 0))
            }
        }
        let incomplete = Coordinator(service: verifier, inspector: inspector, reviewer: partial, runner: runner, owner: owner)
        try blocked { _ = try incomplete.phase(Wire.encode(different)) }
        try verifier.supersede(Wire.digest(different))
        _ = try service.tests(input)
        observed = post.request
        clock.now += 2
        let binding = try Wire.digest(post)
        let answer = try service.phase(postData)
        try check(challengeCount == 1)
        let restarted = Verifier(journal: journal)
        try check(try restarted.lookup("verify", postData) == answer)
        try blocked { _ = try service.phase(postData) }
        try check(challengeCount == 1)
        for op in ["consume-commit", "take", "observe", "complete", "status"] {
            try blocked { _ = try restarted.lookup(op, postData) }
        }
        clock.revoked = true
        try blocked { _ = try verifier.lookup("verify", raw) }
        clock.revoked = false
        clock.now -= 5
        try blocked { _ = try verifier.lookup("verify", postData) }
        clock.now += 86405
        try blocked { _ = try verifier.lookup("verify", postData) }
        clock.now -= 86400

        let ref = "refs/heads/" + pre.branch
        try repo.advance(ref, from: zero, to: pre.base) {}
        let channel = PrivateChannel(service: Local(process: restarted.brokerRequest))
        func broker(_ api: any BrokerChannel) -> Broker {
            Broker(profile: profile, channel: api, repository: repo, receiver: remote,
                   key: keys["broker"]!, identity: identity, authorizedTime: clock.read)
        }
        let ledger = state.appendingPathComponent(profile.epoch + ".json")
        let backup = try Data(contentsOf: ledger)
        if #available(macOS 15, *) {
            let peer = Probe()
            try blocked { _ = try Remote.exchange(peer, "take", postData, 701) { 702 } }
            try check(try !peer.received && Data(contentsOf: ledger) == backup)
            try check(try Remote.exchange(peer, "verify", postData, 701) { 701 } == postData)
        }
        try blocked { _ = try channel.take(.commit, binding: binding, observeOnly: true) }
        try blocked { try broker(channel).deliver(.push, binding: binding) }
        try blocked { try broker(channel).deliver(.commit, binding: zero) }
        try blocked { try broker(LostReply(channel: channel)).deliver(.commit, binding: binding) }
        let head = observed.delivery!.head!
        try check(try repo.read(ref) == head)
        try blocked { try broker(channel).deliver(.commit, binding: binding) }
        try blocked { try verifier.supersede(binding) }
        // First recovery records completion but its reply is lost. Further
        // authenticated observation checks live refs without spending again.
        try blocked {
            try broker(LostReply(channel: channel, persist: true)).deliver(.commit, binding: binding, observeOnly: true)
        }
        let saved = try Data(contentsOf: ledger)
        try broker(channel).deliver(.commit, binding: binding, observeOnly: true)
        try check(try Data(contentsOf: ledger) == saved)

        // Disposable receiving end verifies object contents before accepting an exact CAS.
        let bytes = try identity.commit(observed)
        try remote.materialize(bytes, head: head, tree: observed.tree!, base: pre.base)
        try blocked { try remote.advance(ref, from: pre.base, to: head) {} }
        try blocked { try remote.advance(ref, from: zero, to: head) { throw Failure.blocked } }
        try check(try remote.read(ref) == zero)
        // A conflicting change between inspection and CAS must not be overwritten.
        let other = "refs/heads/feat/race"
        try blocked {
            try remote.advance(other, from: zero, to: head) {
                try remote.advance(other, from: zero, to: pre.base) {}
            }
        }
        try check(try remote.read(other) == pre.base)
        if CommandLine.arguments[1] == "1" {
            try remote.advance(ref, from: zero, to: head) {}
            try blocked { try broker(channel).deliver(.push, binding: binding) }
            try blocked { try broker(channel).deliver(.push, binding: binding, observeOnly: true) }
            try blocked { _ = try restarted.lookup("status", postData) }
            output(answer)
            return
        }
        try broker(BusyChannel(journal: journal, channel: channel)).deliver(.push, binding: binding)
        try blocked { try broker(channel).deliver(.push, binding: binding) }
        let status = try Wire.read(Status.self, restarted.lookup("status", postData))
        try check(status.committed == head && status.pushed == head)
        try backup.write(to: ledger)
        try blocked { _ = try restarted.lookup("verify", postData) }
        output(answer)
    }
}
