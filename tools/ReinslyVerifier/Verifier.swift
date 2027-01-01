import Foundation

// Only the authenticated coordinator may start work. Public lookup never creates
// a challenge, triggers an interactive confirmation or spends a grant.
struct Verifier {
    let journal: Journal
    var profile: Profile { journal.profile }

    private func reserve(_ run: inout Run, _ binding: String, _ now: Int,
                         previous: String?) throws -> Challenge {
        try check(run.pending == nil && run.spent.isEmpty && !run.retired.contains(binding))
        let job = Challenge(profile: run.profile, binding: binding, nonce: UUID().uuidString,
                            started: now, previous: previous)
        run.pending = job
        return job
    }

    func begin(_ context: Context<Request>) throws -> Challenge {
        try profile.validate(context)
        return try journal.access(write: true) { run, now in
            let pre = context.request.phase == "preflight"
            try check(pre ? run.pre == nil : run.pre != nil && run.suite != nil && run.post == nil)
            _ = try profile.validate(context.request, tests: run.tests)
            return try reserve(&run, Wire.digest(context), now, previous: run.suite.map(Wire.digest))
        }
    }

    func beginTests(_ context: Context<Snapshot>) throws -> Challenge {
        try profile.validate(context)
        return try journal.access(write: true) { run, now in
            guard let pre = run.pre, run.tests == nil else { throw Failure.blocked }
            try profile.validate(context.request, pre: pre.receipt)
            return try reserve(&run, Wire.digest(context), now, previous: Wire.digest(pre.receipt))
        }
    }

    func finishTests(_ context: Context<Snapshot>, _ proof: Proof) throws {
        try journal.access(write: true) { run, now in
            guard let job = run.pending, let pre = run.pre else { throw Failure.blocked }
            try check(try job.binding == Wire.digest(context) && job.previous == Wire.digest(pre.receipt))
            try proof.verify(.runner, for: job, profile: profile, now: now)
            let facts = proof.statement.sources
            try check(Set(facts.keys) == ["offline", "tree", "suite"] && facts["tree"] == context.request.tree)
            run.tests = Tests(issued: proof.statement.issued, snapshot: context.request)
            run.suite = proof
            run.pending = nil
        }
    }

    // The owner grant binds the actual report, inspector evidence, test run and
    // action plan. An owner cannot be prompted until all quality checks pass.
    func authorize(_ context: Context<Request>, _ proofs: [Proof]) throws -> Challenge {
        try journal.access(write: true) { run, now in
            let (job, actions, _, _) = try quality(run, context, proofs, now)
            try check(!actions.isEmpty)
            try check(try run.pending.map(Wire.digest) == Wire.digest(job))
            run.pending = nil
            return try reserve(&run, job.binding, now, previous: Wire.digest(proofs))
        }
    }

    private func quality(_ run: Run, _ context: Context<Request>, _ proofs: [Proof], _ now: Int)
        throws -> (Challenge, [String], [String: String], Review?) {
        guard let first = proofs.first else { throw Failure.blocked }
        let job = first.statement.challenge
        try check(try job.binding == Wire.digest(context) && job.profile == run.profile)
        let req = context.request
        let actions = try profile.validate(req, tests: run.tests)
        let reviewRequired = req.checks.contains("independent_review")
        try check(proofs.count == (reviewRequired ? 2 : 1))
        try first.verify(.inspector, for: job, profile: profile, now: now)
        var facts = first.statement.sources
        let subject = try Wire.digest(req)
        try check(facts.removeValue(forKey: "request") == subject)
        try check(facts.removeValue(forKey: "gate") == profile.gate)
        let input = facts.removeValue(forKey: "review_input")
        try check(input != nil)
        try check(Set(facts.keys) == Set(req.checks).subtracting(["offline", "independent_review"]))
        if let suite = run.suite {
            try check(try job.previous == Wire.digest(suite))
            facts["offline"] = suite.statement.sources["offline"]
        } else { try check(job.previous == nil) }
        var review: Review?
        if reviewRequired {
            let second = proofs[1]
            try second.verify(.reviewer, for: job, profile: profile, now: now)
            let sources = second.statement.sources
            try check(Set(sources.keys) == ["independent_review", "review_input"] &&
                      sources["review_input"] == input && second.statement.issued >= first.statement.issued)
            review = try second.verifiedReview(profile, req)
            facts["independent_review"] = sources["independent_review"]
        }
        try check(Set(facts.keys) == Set(req.checks))
        return (job, actions, facts, review)
    }

    func finish(_ context: Context<Request>, _ proofs: [Proof], grant: Proof? = nil) throws -> Receipt {
        try journal.access(write: true) { run, now in
            guard let pending = run.pending else { throw Failure.blocked }
            let (job, actions, facts, review) = try quality(run, context, proofs, now)
            var records = proofs
            var authority = [String: String]()
            if actions.isEmpty {
                try check(try grant == nil && Wire.digest(job) == Wire.digest(pending))
            } else {
                guard let grant else { throw Failure.blocked }
                try check(try pending.binding == job.binding && pending.previous == Wire.digest(proofs))
                try grant.verify(.owner, for: pending, profile: profile, now: now)
                try check(Set(grant.statement.sources.keys) == Set(actions))
                for action in actions {
                    try check(try grant.statement.sources[action] == Wire.digest([pending.binding, action]))
                    authority[action] = try Wire.digest(grant)
                }
                records.append(grant)
            }
            let receipt = Receipt(binding: job.binding, issued: now, trial: profile.trial,
                                  passed: context.request.checks, evidence: facts, authority: authority, review: review)
            let phase = Phase(context: context, job: job, proofs: records, receipt: receipt)
            if context.request.phase == "preflight" { run.pre = phase } else { run.post = phase }
            run.pending = nil
            return receipt
        }
    }

    // Explicit trusted reconciliation only. Never clear a spent or uncertain action.
    func supersede(_ binding: String) throws {
        try journal.access(write: true) { run, _ in
            try check(run.pre != nil && run.spent.isEmpty)
            guard let active = run.pending?.binding ?? run.post?.job.binding ?? run.suite?.statement.challenge.binding
            else { throw Failure.blocked }
            try check(active == binding)
            run.retired.append(binding)
            run.pending = nil
            run.post = nil
            run.tests = nil
            run.suite = nil
        }
    }

    func lookup(_ operation: String, _ data: Data) throws -> Data {
        try journal.access(write: false) { run, _ in
            if operation == "tests" {
                let context = try Wire.read(Context<Snapshot>.self, data)
                try profile.validate(context)
                guard let tests = run.tests, tests.snapshot == context.request else { throw Failure.blocked }
                return try Wire.encode(TestResult(issued: tests.issued, snapshot: tests.snapshot))
            }
            let context = try Wire.read(Context<Request>.self, data)
            let binding = try Wire.digest(context)
            let pre = context.request.phase == "preflight"
            guard let result = pre ? run.pre : run.post, result.receipt.binding == binding else {
                throw Failure.blocked
            }
            if operation == "verify" { return try Wire.encode(Verification(receipt: result.receipt)) }
            guard operation == "status", !pre, let plan = context.request.delivery, let head = plan.head,
                  run.completed["commit"] != nil else { throw Failure.blocked }
            let push = plan.through == "push"
            try check(!push || run.completed["push"] != nil)
            return try Wire.encode(Status(binding: binding, committed: head, pushed: push ? head : nil))
        }
    }
}
