import Foundation
import CryptoKit

enum Role: String, CaseIterable, Codable {
    case inspector, runner, reviewer, owner, broker
}

// One protected generation per authorized scope. These pins come from administration,
// never from the request, local Git configuration, a reviewer label or an environment variable.
struct Profile: Codable {
    let epoch, trial, gate, policy, main, base, branch, scope, risk, checkout: String
    let author, reviewer: String
    let identities: [[String]]
    let keys: [String: Data]

    func validate() throws {
        try check([epoch, trial, gate, policy, main, base].allSatisfy { oid($0) && $0 != zero })
        try check(checkout.hasPrefix("/") && matches(branch, "(feat|fix|hotfix|chore|release)/[a-z0-9]+(-[a-z0-9]+)*"))
        try check([scope, author, reviewer].allSatisfy { matches($0, "[a-z][a-z0-9_-]{0,63}") })
        try check(author != reviewer && identities.count == 2)
        try check(identities.allSatisfy { $0.count == 3 && $0.allSatisfy(oid) })
        try check(Set(keys.values).count == Role.allCases.count && keys.count == Role.allCases.count)
        for role in Role.allCases {
            guard let key = keys[role.rawValue] else { throw Failure.blocked }
            _ = try Curve25519.Signing.PublicKey(rawRepresentation: key)
        }
        _ = try rows(pre: true)
    }

    // Match the mandatory repository rows exactly. A policy change needs a new trusted baseline.
    func rows(pre: Bool) throws -> [String] {
        let rows: ([String], [String])
        switch risk {
        case "low": rows = (["scope"], ["documentation"])
        case "medium": rows = (["scope", "impact"], ["focused_tests", "primary_review"])
        case "high": rows = (["scope", "impact", "design"], ["regression", "primary_review"])
        case "very_high":
            rows = (["scope", "impact", "design", "direction", "independent_review"],
                    ["regression", "primary_review", "host_applicability"])
        default: throw Failure.blocked
        }
        return pre ? rows.0 : rows.1 + ["offline", "independent_review"]
    }

    func validate<T>(_ context: Context<T>) throws {
        try check(context.version == 1 && context.project == "reinsly" && context.origin == origin)
        try check(context.checkout.utf8.elementsEqual(checkout.utf8))
    }

    func validate(_ snapshot: Snapshot, pre: Receipt) throws {
        try check(snapshot.branch == branch && snapshot.base == base && snapshot.main == main &&
                  snapshot.policy == policy && snapshot.scope == scope && snapshot.risk == risk)
        try check(snapshot.preflight == Wire.digest(pre) && oid(snapshot.tree) && snapshot.tree != zero)
    }

    func validate(_ request: Request, tests: Tests?) throws -> [String] {
        try check(request.branch == branch && request.scope == scope && request.risk == risk &&
                  request.policy == policy && request.main == main && request.base == base)
        try check(request.checks == rows(pre: tests == nil))
        guard let tests else {
            try check(request.phase == "preflight" && request.tree == nil && request.preflight == nil &&
                      request.tests == nil && request.message == nil && request.title == nil &&
                      request.identities == nil && request.delivery == nil)
            return []
        }
        guard let plan = request.delivery, let message = request.message, let title = request.title else {
            throw Failure.blocked
        }
        try check(request.phase == "postflight" && request.identities == identities)
        try check(try request.snapshot() == tests.snapshot && request.tests == Wire.digest(tests))
        try check([message, title].allSatisfy { matches($0, "[ -~]{1,200}") })
        let actions = try plan.actions()
        if !actions.isEmpty {
            try check(oid(plan.head ?? "") && plan.head != zero && plan.timestamp == String(tests.issued))
            if actions.contains("push") { try check(plan.old == base || plan.old == zero) }
        }
        return actions
    }
}

// A producer signs the exact challenge and source facts with its own protected key.
// A digest alone cannot substitute for a producer response.
struct Challenge: Codable {
    let profile, binding, nonce: String
    let started: Int
    let previous: String?
}

struct Assertion: Codable {
    let challenge: Challenge
    let role: Role
    let issued: Int
    let sources: [String: String]
    var review: Review?
    var report: Data?
}

struct Proof: Codable {
    let statement: Assertion
    let signature: Data

    func verify(_ role: Role, for job: Challenge, profile: Profile, now: Int) throws {
        let value = statement
        guard let key = profile.keys[role.rawValue] else { throw Failure.blocked }
        let publicKey = try Curve25519.Signing.PublicKey(rawRepresentation: key)
        try check(publicKey.isValidSignature(signature, for: Wire.encode(value)))
        try check(try Wire.digest(value.challenge) == Wire.digest(job) && value.role == role)
        try check(value.issued >= job.started && value.issued <= now && now - job.started < 86400)
        try check(value.sources.values.allSatisfy { oid($0) && $0 != zero })
        if role != .reviewer { try check(value.review == nil && value.report == nil) }
    }

    func verifiedReview(_ profile: Profile, _ request: Request) throws -> Review {
        guard let review = statement.review, let bytes = statement.report else { throw Failure.blocked }
        try review.validate(bytes, profile, request)
        try check(statement.sources["independent_review"] == sha(bytes))
        return review
    }
}

extension Review {
    func validate(_ bytes: Data, _ profile: Profile, _ request: Request) throws {
        try check(self.author == profile.author && self.reviewer == profile.reviewer &&
                  self.fresh && self.eligible && self.isolated && self.outstanding == 0)
        try check(matches(self.provenance, "[a-z][a-z0-9_-]{0,63}") && bytes.count <= 65536)
        let token = try Wire.digest(request)
        let marker = "Reinsly-Review: \(token) \(self.author) \(self.reviewer) \(self.provenance)"
        // A successful machine report has exactly one verdict, subject and attribution.
        let expected = Data("PASS\n\(request.tree ?? request.base)\n\(marker)".utf8)
        try check(bytes == expected || bytes == expected + Data([10]))
    }
}
