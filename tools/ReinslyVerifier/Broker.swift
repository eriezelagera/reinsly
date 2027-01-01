import Foundation
import CryptoKit

enum Action: String, Codable {
    case commit, push
}

struct Ticket: Codable {
    let challenge: Challenge
    let context: Context<Request>
    let action: Action
    let expires: Int
    let completed: Bool
}

// Exposed only on the broker's authenticated interface. The broker receives
// a plan from protected state, never a command or destination from the caller.
extension Verifier {
    func ticket(_ action: Action, binding: String, observeOnly: Bool) throws -> Ticket {
        try journal.access(write: !observeOnly) { run, now in
            guard let pre = run.pre, let post = run.post, post.receipt.binding == binding,
                  let grant = post.receipt.authority[action.rawValue], run.pending == nil else { throw Failure.blocked }
            let completion = run.completed[action.rawValue]
            if action == .push { try check(run.completed["commit"] != nil) }
            let challenge: Challenge
            if observeOnly {
                guard let existing = run.spent[action.rawValue] else { throw Failure.blocked }
                try completion?.verify(.broker, for: existing, profile: profile, now: now)
                challenge = existing
            } else {
                try check(completion == nil && run.spent[action.rawValue] == nil)
                challenge = Challenge(profile: run.profile, binding: binding, nonce: UUID().uuidString,
                                      started: now, previous: grant)
                run.spent[action.rawValue] = challenge
            }
            return Ticket(challenge: challenge, context: post.context, action: action,
                          expires: pre.job.started + 86400, completed: completion != nil)
        }
    }

    func complete(_ action: Action, _ proof: Proof) throws {
        try journal.access(write: true) { run, now in
            guard let job = run.spent[action.rawValue], let head = run.post?.context.request.delivery?.head,
                  run.completed[action.rawValue] == nil else { throw Failure.blocked }
            try proof.verify(.broker, for: job, profile: profile, now: now)
            try check(proof.statement.sources == [action.rawValue: head])
            run.completed[action.rawValue] = proof
        }
    }
}

protocol BrokerChannel {
    func take(_ action: Action, binding: String, observeOnly: Bool) throws -> Ticket
    func finish(_ action: Action, _ proof: Proof) throws
}

// Installed receiver implementations must authenticate the endpoint and enforce
// the exact old value at the destination. This package includes no live credentials.
protocol RefStore {
    func read(_ ref: String) throws -> String
    func advance(_ ref: String, from: String, to: String, transaction: String, revalidate: () throws -> Void) throws
    func applied(_ transaction: String, head: String) throws -> Bool
}

struct Broker {
    let profile: Profile
    let channel: any BrokerChannel
    let repository: PrivateGit
    let receiver: any RefStore
    let key: Curve25519.Signing.PrivateKey
    let identity: Identity
    let authorizedTime: (Profile) throws -> Int

    func deliver(_ action: Action, binding: String, observeOnly: Bool = false) throws {
        try profile.validate()
        try check(profile.keys[Role.broker.rawValue] == key.publicKey.rawRepresentation)
        let ticket = try channel.take(action, binding: binding, observeOnly: observeOnly)
        let context = ticket.context
        let request = context.request
        guard let plan = request.delivery, let head = plan.head, let tree = request.tree else {
            throw Failure.blocked
        }
        try profile.validate(context)
        try check(try ticket.challenge.profile == Wire.digest(profile) && ticket.action == action &&
                  ticket.challenge.binding == binding && Wire.digest(context) == binding)
        try check(request.branch == profile.branch && request.base == profile.base &&
                  request.identities == profile.identities && oid(head) && oid(tree))
        let ref = "refs/heads/" + profile.branch
        func current() throws -> Int {
            let now = try authorizedTime(profile)
            try check(now >= ticket.challenge.started && now < ticket.expires)
            return now
        }
        _ = try current()
        let bytes = try identity.commit(request)
        let local = action == .commit
        let store: any RefStore = local ? repository : receiver
        try check(!ticket.completed || observeOnly)
        let transaction = try Wire.digest([action.rawValue, Wire.digest(ticket.challenge)])
        if !observeOnly {
            if local {
                try repository.materialize(bytes, head: head, tree: tree, base: request.base)
            } else {
                try check(try repository.read(ref) == head && plan.through == "push")
                try check(plan.old == zero || plan.old == request.base)
            }
            let expected = local ? request.base : plan.old!
            try store.advance(ref, from: expected, to: head, transaction: transaction) { _ = try current() }
        }
        try check(try store.applied(transaction, head: head) && repository.read(ref) == head && store.read(ref) == head)
        let now = try current()
        if ticket.completed { return }
        let record = Assertion(challenge: ticket.challenge, role: .broker, issued: now,
                               sources: [action.rawValue: head])
        try channel.finish(action, Proof(statement: record, signature: key.signature(for: Wire.encode(record))))
    }
}

struct Identity {
    let name, email: String

    func hashes() throws -> [String] {
        try check(matches(name, "[^<>\\p{C}]{1,100}") &&
                  matches(email, "([0-9]+\\+)?[a-zA-Z0-9-]+@users\\.noreply\\.github\\.com"))
        let account = String(email.lowercased().split(separator: "+").last!)
        return try [name, account, email].map(Wire.digest)
    }

    func commit(_ request: Request) throws -> Data {
        guard let plan = request.delivery, let tree = request.tree, let message = request.message,
              let timestamp = plan.timestamp else { throw Failure.blocked }
        let person = try hashes()
        try check(request.identities == [person, person] && matches(timestamp, "[0-9]{1,12}"))
        let who = "\(name) <\(email)> \(timestamp) +0000"
        let bytes = Data("tree \(tree)\nparent \(request.base)\nauthor \(who)\ncommitter \(who)\n\n\(message)\n".utf8)
        try check(sha(Data("commit \(bytes.count)\0".utf8) + bytes) == plan.head)
        return bytes
    }
}
