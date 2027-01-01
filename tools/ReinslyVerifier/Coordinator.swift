import Foundation
import CryptoKit
import LocalAuthentication
import os

struct TaskInput<T: Codable>: Codable {
    let context: Context<T>
    let job: Challenge
    let evidence: [Proof]
}

struct Coordinator {
    let service: Verifier
    let inspector, reviewer, runner, owner: any Channel

    private func collect<T>(_ channel: any Channel, _ role: Role, _ context: Context<T>,
                            _ job: Challenge, evidence: [Proof] = []) throws -> Proof {
        let data = try Wire.encode(TaskInput(context: context, job: job, evidence: evidence))
        return try Wire.read(Proof.self, channel.call(role.rawValue, data))
    }

    func tests(_ input: Data) throws -> Data {
        let context = try Wire.read(Context<Snapshot>.self, input)
        let job = try service.beginTests(context)
        let proof = try collect(runner, .runner, context, job)
        try service.finishTests(context, proof)
        return try service.lookup("tests", input)
    }

    // Trusted scheduler only. A failed collection leaves its challenge pending.
    // Repeated reads use the public interface. No automatic redispatch after denial.
    func phase(_ input: Data) throws -> Data {
        let context = try Wire.read(Context<Request>.self, input)
        let job = try service.begin(context)
        var proofs = [try collect(inspector, .inspector, context, job)]
        if context.request.checks.contains("independent_review") {
            proofs.append(try collect(reviewer, .reviewer, context, job))
        }
        var grant: Proof?
        if let plan = context.request.delivery, plan.through != "postflight" {
            let challenge = try service.authorize(context, proofs)
            grant = try collect(owner, .owner, context, challenge, evidence: proofs)
        }
        let receipt = try service.finish(context, proofs, grant: grant)
        return try Wire.encode(Verification(receipt: receipt))
    }
}

// Run only in the independently provisioned owner application. The signed
// grant binds the exact challenge and the separately selected action set.
struct OwnerDecision {
    let profile: Profile
    let key: Curve25519.Signing.PrivateKey
    let time: (Profile) throws -> Int

    func respond(_ input: Data, confirm: (String) throws -> Void) throws -> Data {
        let task = try Wire.read(TaskInput<Request>.self, input)
        let context = task.context
        let request = context.request
        let job = task.job
        try profile.validate(context)
        try check(try job.profile == Wire.digest(profile) && job.binding == Wire.digest(context))
        try check(try job.previous == Wire.digest(task.evidence) && task.evidence.count == 2)
        try check(profile.keys["owner"] == key.publicKey.rawRepresentation)
        guard let plan = request.delivery, let head = plan.head, let message = request.message,
              let tree = request.tree, let title = request.title else { throw Failure.blocked }
        let actions = try plan.actions()
        try check(!actions.isEmpty && request.phase == "postflight")
        let start = try time(profile)
        try check(job.started <= start && start - job.started < 120)
        let details = """
        Reinsly • \(actions.joined(separator: " + "))
        \(origin) • \(request.branch) • \(request.scope) • \(request.risk)
        \(message)
        PR title: \(title)
        Parent: \(request.base)
        Tree: \(tree)
        Commit: \(head)
        Remote old: \(plan.old ?? "no push")
        Review: \(task.evidence[1].statement.sources["independent_review"] ?? "")
        Request: \(job.binding)
        No PR, merge or release permission.
        """
        try confirm(details)
        let issued = try time(profile)
        try check(issued >= start && issued - job.started < 120)
        var permissions = [String: String]()
        for action in actions { permissions[action] = try Wire.digest([job.binding, action]) }
        let value = Assertion(challenge: job, role: .owner, issued: issued, sources: permissions)
        return try Wire.encode(Proof(statement: value, signature: key.signature(for: Wire.encode(value))))
    }

    // Enrollment and its continuing validity must be checked by the protected
    // host policy. Require fresh biometrics with no password fallback.
    @available(macOS 15, *)
    static func authenticate(_ details: String) throws {
        let context = LAContext()
        defer { context.invalidate() }
        context.localizedFallbackTitle = ""
        context.touchIDAuthenticationAllowableReuseDuration = 0
        try check(context.canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: nil))
        let result = DispatchSemaphore(value: 0)
        let authenticated = OSAllocatedUnfairLock(initialState: false)
        context.evaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, localizedReason: details) { ok, _ in
            authenticated.withLock { $0 = ok }
            result.signal()
        }
        try check(result.wait(timeout: .now() + 90) == .success && authenticated.withLock { $0 })
    }
}
