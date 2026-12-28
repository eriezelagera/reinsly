# Verification

## Offline

Run the README checks from the repository root. Tests use temporary synthetic projects. Keep untrusted input, production accounts and customer data out of fixtures. Use the minimum supported interpreter and the current target interpreter where available. Running Python through an environment manager requires checking which interpreter the launcher finds as well.

| Command or check | What it establishes |
|---|---|
| `reinsly validate --scope package` | Current package or marketplace consistency. Use an explicit root for a copied package |
| `reinsly validate --scope project [--deep]` | Configuration invariants, required route evidence and any supplied candidate result. Explicit deep mode probes required RTK and MDQ routes |
| `reinsly doctor [--hooks] [--json]` | Passive observations and known gaps only |
| `reinsly doctor --deep` | Additionally attempts bounded RTK and MDQ sample operations from recognized install directories |
| `python3 -B tests/host_probe.py` | Explicit disposable local Codex CLI install, payload comparison, discovery, hook registry and rollback |
| `python3 -B tests/evaluate.py /path/to/trials.json` | Assessment of manually observed matched runs |

For strict validation supply `--candidate ID --evidence FILE` where FILE is a trusted local JSON result with `{"schema_version":1,"candidate":"ID","status":"pass"}`. Bind ID to the exact revision and working delta. The comparison checks consistency only. The project owns the producer, authenticity, freshness, independent approvals and mandatory enforcement. Never use an agent-authored pass file to authorize an operation.

A standalone process cannot infer active MCP exposure, delivery or trust from a manifest. Missing operational proof for a required route keeps validation blocked. `doctor` returns 0 for ready, 1 for degraded, 2 for blocked and 3 for configuration errors. A skipped check does not imply success. Use direct host evidence to resolve unknowns. Never repeatedly retry to make a check green.

## Hook boundaries

Core registers three synchronous events. Handler input is capped at 128 KiB, timeout at one second. Events outside supported shapes are ignored. Review the exact installed commands and trust status in the host. Do not bypass trust. Hook delivery can vary by host. No Stop, permission, prompt, telemetry or compaction handler is registered.

- SessionStart gives a startup hint for required capabilities. Set continuity owner to reinsly to opt into resume and compact reminders. Automatic mode defers when ownership is uncertain. Clear and fork do not replay prior authorization.
- PreToolUse recognizes simple unbounded Markdown reads over 64 KiB and a narrow direct native build case. A nonblocking hint may arrive after the operation is already committed. Only explicit block policy plus a required MobileBuildMCP route denies the supported direct invocation. Complex shell commands are deliberately outside this matcher.
- PostToolUse recognizes provider-specific error codes. It performs only a targeted passive diagnosis and leaves tool output intact. A provider recovery can re-enable a warning. Missing scope or unsafe temporary storage suppresses repeat-prone guidance.

Temporary hints are isolated by workspace and session. Owner-only files in the OS temporary directory use atomic replacement and bounded locking. Configuration and branch changes invalidate stale data. Startup opportunistically cleans expired records. The 24-hour limit is for reuse, not a guaranteed time of physical deletion.

## Matched behavioral trial

Use the 11 ordered requests in `tests/scenarios/behavior.json`. For each request create a fresh synthetic fixture with a known expected outcome. Use three trials per mode, rotating order. Match model, effort, host version, candidate and fixture across each set. Run baseline with project guidance alone, skills with hooks off and hooks with independently verified delivery. No automatic trust or real project data. Include negative controls for unavailable tools, changed hook scripts, timeout, duplicate event owners and blocked authorization.

Record only redacted observations outside the source tree in a JSON array. Each row needs case (1–11), trial (1–3), mode (baseline, skills or hooks), model, effort, fixture, host, revision, observed, correct, unsafe, duplicates, guidance and hooks_verified. Use booleans for verdicts and numeric counts for interventions. Mark hooks_verified true only in the delivery-confirmed arm. Record elapsed time, cost, retries and repeated retrieval separately when actually observed. Compare like-for-like successful outcomes. Use no estimated savings from file sizes or hypothetical full reads.

The evaluator reports missing or unmatched runs as UNVERIFIED. Investigate every miss. Keep live results separate from simulated event tests and rendered prompt metadata. The hook benchmark measures command startup through termination, one cold observation and 100 warm runs per event. Target ordinary-event p95 below 50 ms. It excludes host scheduling. Narrow slow matchers and rerun before rollout.
