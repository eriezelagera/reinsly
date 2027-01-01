import CryptoKit
import Foundation

// These adapters live in separate producer processes. Inputs such as a clean
// snapshot, scope decision or worker exit must come from a protected observer.
// None of the callbacks are selected by a request or executed as the service.
struct Inspection {
    let request: Request
    let input: Data
    let gate: String
    let checks: [String: Data]
}

struct TestRun {
    let snapshot: Snapshot
    let suite, output: Data
    let exitStatus: Int32
    let finished: Int
}

struct ReviewRun {
    let request: Request
    let input, report: Data
    let identity: Review
}

struct Producer {
    let profile: Profile
    let role: Role
    let key: Curve25519.Signing.PrivateKey
    let clock: (Profile) throws -> Int

    private func task<T>(_ raw: Data, _ type: T.Type, _ expected: Role) throws -> TaskInput<T> where T: Codable {
        let input = try Wire.read(TaskInput<T>.self, raw)
        try profile.validate(input.context)
        try check(role == expected && key.publicKey.rawRepresentation == profile.keys[role.rawValue])
        try check(try input.job.profile == Wire.digest(profile) && input.job.binding == Wire.digest(input.context))
        try check(try input.evidence.isEmpty && clock(profile) >= input.job.started)
        return input
    }

    private func sign(_ job: Challenge, _ sources: [String: String], review: Review? = nil,
                      report: Data? = nil, issued: Int? = nil) throws -> Data {
        let now = try clock(profile)
        let value = Assertion(challenge: job, role: role, issued: issued ?? now,
                              sources: sources, review: review, report: report)
        let proof = Proof(statement: value, signature: try key.signature(for: Wire.encode(value)))
        try proof.verify(role, for: job, profile: profile, now: now)
        return try Wire.encode(proof)
    }

    func inspect(_ data: Data, observe: (Challenge) throws -> Inspection) throws -> Data {
        let input = try task(data, Request.self, .inspector)
        let record = try observe(input.job)
        try check(try Wire.encode(record.request) == Wire.encode(input.context.request))
        try check(!record.input.isEmpty && record.gate == profile.gate)
        let expected = Set(record.request.checks).subtracting(["offline", "independent_review"])
        try check(Set(record.checks.keys) == expected && record.checks.values.allSatisfy { !$0.isEmpty })
        var sources = record.checks.mapValues(sha)
        sources["request"] = try Wire.digest(record.request)
        sources["gate"] = record.gate
        sources["review_input"] = sha(record.input)
        return try sign(input.job, sources)
    }

    func test(_ data: Data, isolatedRun: (Challenge) throws -> TestRun) throws -> Data {
        let input = try task(data, Snapshot.self, .runner)
        let run = try isolatedRun(input.job)
        try check(run.snapshot == input.context.request && run.exitStatus == 0)
        try check(!run.suite.isEmpty && !run.output.isEmpty)
        return try sign(input.job, ["offline": sha(run.output), "tree": run.snapshot.tree,
                                    "suite": sha(run.suite)], issued: run.finished)
    }

    func review(_ data: Data, isolatedRun: (Challenge) throws -> ReviewRun) throws -> Data {
        let input = try task(data, Request.self, .reviewer)
        let run = try isolatedRun(input.job)
        try check(try Wire.encode(run.request) == Wire.encode(input.context.request))
        try check(!run.input.isEmpty && !run.report.isEmpty)
        try run.identity.validate(run.report, profile, run.request)
        return try sign(input.job, ["independent_review": sha(run.report), "review_input": sha(run.input)],
                        review: run.identity, report: run.report)
    }
}
