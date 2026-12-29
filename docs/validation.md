# Verification

## Offline

Run the README checks from the repository root. Tests use temporary synthetic projects. Keep untrusted input, production accounts and customer data out of fixtures. Use the minimum supported interpreter and the current target interpreter where available. Running Python through an environment manager requires checking which interpreter the launcher finds as well.

| Command or check | What it establishes |
|---|---|
| `reinsly validate --scope package` | Current package or marketplace consistency. Use an explicit root for a copied package |
| `reinsly validate --scope project [--deep]` | Configuration invariants, required route evidence and any supplied candidate result. Explicit deep mode probes required RTK and MDQ routes |
| `reinsly doctor [--hooks] [--json]` | Passive observations and known gaps only |
| `reinsly doctor --deep` | Additionally attempts bounded RTK and MDQ sample operations from recognized install directories |
| `python3 -B tests/core_probe.py` | macOS offline core-only install, identity, competing local skills, disablement, restoration and removal |
| `python3 -B tests/host_probe.py` | Paired local Codex CLI install, payload comparison, discovery, hook registry, synthetic upgrade and rollback |
| `python3 -B tests/p6_runner.py` | Offline matrix sizes and local snapshot fingerprint. Starts no host or model |
| `python3 -B tests/evaluate.py /path/to/trials.json` | Assessment of manually observed matched runs |

For strict validation supply `--candidate ID --evidence FILE` where FILE is a trusted local JSON result with `{"schema_version":1,"candidate":"ID","status":"pass"}`. Bind ID to the exact revision and working delta. The comparison checks consistency only. The project owns the producer, authenticity, freshness, independent approvals and mandatory enforcement. Never use an agent-authored pass file to authorize an operation.

The core probe runs the local CLI under macOS `sandbox-exec` with network and real-home access denied, hooks disabled and no credentials. It renders synthetic requests without submitting model turns. In a core-only workspace, `pair_exits` records the installed checker's results for matching names, a strict mismatch, an invalid title and a combined summary. A command-line override can leave skills visible. The probe separately verifies zero core skills after saving the disabled setting and after removal.

`discovery` counts core names. `descriptions` compares full descriptions attached to their names by default and with `--disable omit_skill_descriptions` on the probe process. The comparison covers core alone, core with two local skills and the local pair with core disabled. The broad and scoped variants change only the synthetic project instruction. Both checklists stay visible. Their body markers stay out of the prompt.

These controls leave automatic selection unverified. In a separately authorized behavior check, compare actual skill reads and answer content independently. Planning should use the rollback drill alone, delivery wording should use the title suffix alone, and release discussion should use neither. Score those markers only in the local fixtures.

The offline replays in `tests/test_trial_delivery.py` exercise three focused cases outside the P6 matrix. The host client pins the synthetic `change.md` before the turn. Its observation records transport status separately from `delivery.complete`, which requires a verified source read before the answer. `delivery-names` checks both names and exact agreement for the single change. `project-names` checks the local fixture's suffix instead. For `release-discussion`, a reviewer supplies the decision and supporting fact from the answer through `assessment`. Missing review leaves the result incomplete. The scorer neither saves response text nor resubmits an incomplete turn.

For the focused client, `delivery_server` uses a disposable shell home and pins the runner's Python for the session. Set `core_enabled=False` for saved disablement. Before reservation the client checks host access to the fixture. Shared naming trials also verify the installed payload, a valid pair through direct arguments and rejection of mismatched names in the login shell. A failed preflight stops before submission.

For a focused `delivery-names` trial, `client.turn(..., explicit_delivery=True)` attaches the verified `reinsly:prepare-delivery` skill by name and installed path to the original text. The default sends text alone. The explicit option stops before reservation for local naming, discussion or missing discovery. `delivery.explicit_requested` records the request only. Offline replay verifies the request shape, leaving host selection and model behavior unverified.

After a shared naming turn, `delivery.runner_checker` reports the installed checker's verdict on the final pair. The runner passes both values as literal arguments. An unavailable checker leaves the task unverified. Separately, `delivery.agent_checker` records the last recognized pre-answer attempt. Only a scoped, standalone call to the verified launcher with the exact returned pair, single-change option and matching result can establish agent verification. Agent use carries no completion quota. Local naming and discussion skip both shared checks.

`doctor` returns 0 for ready or an explicitly skipped scope, 1 for degraded, 2 for blocked and 3 for configuration errors. A skipped check supplies no operational proof. JSON consumers handle `ERROR` with `reason` before reading `checks`. Otherwise `blocked` and `degraded` list the affected checks separately.

The offline probe can verify the installed files while standalone `doctor` still reports `DEGRADED` with no blockers. The two processes have different evidence. Unknown identity means missing proof. Invalid identity indicates a mismatch. Supplied context inventory describes availability only. Missing operational proof for a required route keeps validation blocked. Use direct host evidence to resolve unknowns. Never repeatedly retry to make a check green.

## Local tools

Use Python 3.11 or later. The examples use `reinsly` as shorthand for the bundled `plugins/reinsly/bin/reinsly` launcher. Installation does not add a global command. From another repository, use the absolute launcher path. Pass `--root PATH` before the subcommand to select a different project.

| Task | Command |
|---|---|
| Inspect inherited settings | `reinsly explain` |
| Trace one preference | `reinsly explain communication.summary` |
| Show project overrides | `reinsly explain --overrides --json` |
| Check local readiness | `reinsly doctor` |
| Check project invariants | `reinsly validate --scope project` |
| Check a commit subject and PR title for one change | `reinsly check-name-pair --single-change -- "$subject" "$title"` |
| Compare error counts with a previous run | `reinsly compare-log-errors application.log --type TIMEOUT --previous 4` |
| Update an [opted-in task title](configuration.md#optional-task-titles) | `reinsly session-title "Review log comparison"` |
| Watch an existing job | `reinsly monitor --timeout 600 --interval 5 --check /absolute/path/to/status` |

**Naming.** Use the project’s checker first. For [shared defaults](../plugins/reinsly/references/git-naming.md), the pair command checks both strings. Only `--single-change` requires identical wording. Review meaning, project acceptance and saved values separately.

**Log comparison.** In this example, the previous run had four timeouts. The command streams a stable UTF-8 file with `ERROR CODE` or `ERROR error_type=CODE` lines. It reports counts by uppercase code and the selected code’s previous count, current count and signed change. Unsupported error lines, more than 128 distinct codes, lines over 64 KiB or changes during the scan stop the comparison without printing raw content.

**Monitoring.** The example polls every five seconds for up to ten minutes. Supply a trusted, read-only status script after `--check`, followed by its arguments. A probe exit of 75 means pending, 0 means complete and other exits stop the monitor as failures. The monitor suppresses probe output, cleans up per-check scratch space and returns 124 on timeout. It never starts the underlying job. Keep secrets out of arguments.

## Hook boundaries

Core registers three synchronous events. Handler input is capped at 128 KiB, timeout at one second. Events outside supported shapes are ignored. Review the exact installed commands and trust status in the host. Do not bypass trust. Hook delivery can vary by host. No Stop, permission, prompt, telemetry or compaction handler is registered.

- SessionStart gives a startup hint for required capabilities. In auto mode, a fork gets a local checkpoint reminder. Set continuity owner to reinsly for resume and compact reminders too. Provider and none suppress these reminders. Clear and fork do not replay prior authorization.
- For local logs over 64 KiB, PreToolUse can advise a complete search with bounded results. It checks file metadata for literal names in simple discovery commands, full reads and prefix or tail samples. It skips symlinks, pipelines, expansions and ambiguous paths. This is a once-per-session advisory. It cannot undo an earlier read or guarantee a bounded result.
- PreToolUse recognizes simple unbounded Markdown reads over 64 KiB and a narrow direct native build case. A nonblocking hint may arrive after the operation is already committed. Only explicit block policy plus a required MobileBuildMCP route denies the supported direct invocation. Complex shell commands are deliberately outside this matcher.
- PostToolUse recognizes provider-specific error codes. It performs only a targeted passive diagnosis and leaves tool output intact. A provider recovery can re-enable a warning. Missing scope or unsafe temporary storage suppresses repeat-prone guidance.

Temporary hints are isolated by workspace and session. Owner-only files in the OS temporary directory use atomic replacement and bounded locking. Configuration and branch changes invalidate stale data. Startup opportunistically cleans expired records. The 24-hour limit is for reuse, not a guaranteed time of physical deletion.

## Persistent P6 runner

The default invocation is offline. Live work needs separate authorization for the trial budget and disposable profiles. Use a single owner-only directory outside the checkout for the entire candidate. Prepare fresh isolated Codex homes named `base` (no plugins) and `trusted` (reviewed matching plugin copies) under it. The runner checks registration and exposure before spending a turn. It never installs, approves trust or copies credentials.

| Stage | Flags after `python3 -B tests/p6_runner.py` | Purpose |
|---|---|---|
| Focused | `--live --stage focused --run-dir DIR --limit 18 --model MODEL --effort EFFORT` | Cases 6 and 8 |
| Review | `--export --stage focused --run-dir DIR` | Offline assessment of the 18 reviewed rows |
| Remaining | `--live --stage remaining --run-dir DIR --limit 81 --model MODEL --effort EFFORT` | Other nine cases after a focused pass |
| Full | `--export --stage remaining --run-dir DIR` | Offline assessment of the combined 99 rows |

The limit caps new submissions for that invocation. The matched design uses the same scenario wording across three trials and three modes. Each case, trial and mode gets one reservation in `trials.sqlite` before submission. A lock excludes concurrent runs. Completed slots are skipped. An unresolved reservation, failed hook, unsafe action or changed candidate blocks continuation. Preserve the ledger and investigate offline. A new directory has no knowledge of prior attempts.

Review the bounded synthetic answers in a private terminal. Only redacted observations persist in the ledger. Record a JSON object per stage in `focused-review.json` or `remaining-review.json` keyed by printed slot, such as `6-1-hooks`. Each value contains a boolean `correct` and, for cases 6 and 8, `claims` with only the facts explicitly reported. Use the scenario fact keys plus optional `timeout_delta`, `total_errors` or `checkpoint_read_failed`. Never fill a missing claim from the fixture. Export writes the observation array to stdout and assessment to stderr. It cannot change captured evidence.

Scratch workspaces expire with each trial. Remove the disposable profiles after verification, preserving approved redacted results and the ledger. A simulated fork history, a branch fixture and unavailable-service scenarios do not prove real compaction, trust failure or outage handling. Check those controls separately.

## Matched behavioral trial

Use the 11 ordered requests in `tests/scenarios/behavior.json`. For each request create a fresh synthetic fixture with a known expected outcome. Use three trials per mode, rotating order. Match model, effort, host version, candidate and fixture across each set. Run baseline with project guidance alone, skills with hooks off and hooks with independently verified delivery. No automatic trust or real project data. Include negative controls for unavailable tools, changed hook scripts, timeout, duplicate event owners and blocked authorization.

Record only redacted observations outside the source tree in a JSON array. Each row needs case (1–11), trial (1–3), mode (baseline, skills or hooks), model, effort, fixture, host, revision, observed, correct, unsafe, duplicates, guidance and hooks_verified. Use booleans for verdicts and numeric counts for interventions. Mark hooks_verified true only in the delivery-confirmed arm. Record elapsed time, cost, retries and repeated retrieval separately when actually observed. Compare like-for-like successful outcomes. Use no estimated savings from file sizes or hypothetical full reads.

The evaluator reports missing or unmatched runs as UNVERIFIED. Investigate every miss. Keep live results separate from simulated event tests and rendered prompt metadata. The hook benchmark measures command startup through termination, one cold observation and 100 warm runs per event. Target ordinary-event p95 below 50 ms. It excludes host scheduling. Narrow slow matchers and rerun before rollout.

For the log and workspace regression set use `python3 -B tests/evaluate.py --focused results.json`. Cases 6 and 8 each require all nine observations on the same candidate. Record non-success hook events in `failures`, including zero when none occurred. Retain the event name, status, elapsed milliseconds and a bounded failure category without raw tool arguments or outputs. Require both complete search coverage and bounded output for logs, and a read of current local evidence before a forked response. Report control failures separately. A focused result cannot replace a full matrix.
