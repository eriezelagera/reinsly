# Verification

## Offline

Run the [applicable checks](../README.md#verify-the-checkout) from the repository root. Tests use temporary synthetic projects. Keep untrusted input, production accounts and customer data out of fixtures. Use the minimum supported interpreter and the current target interpreter where available. Running Python through an environment manager requires checking which interpreter the launcher finds as well.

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

**Size and suffix.** With [project settings](configuration.md#project-checks), use `reinsly change-size --base HEAD --json` for the working tree or pass two explicit revisions with `--base` and `--head`. Choose the immediate parent for stacked work. The working comparison includes staged, unstaged and eligible untracked content once. Use repository-relative patterns, with `*` within a component and `**` across directories. Exclusions win. Exact moves within scope cancel out. A move across the boundary counts on its production side. Counts over the reference are advisory. Binary, linked, submodule or ambiguous changes can produce PARTIAL and exit 2. Missing scope, unsafe filters or inaccessible revisions block a reliable count. A configured naming suffix must appear once at the end of each subject and title, separated by one space. Branch syntax is independent.

**Cleanup.** Keep requested results and reusable scripts outside probe directories. Core removes empty directories and its own temporary files on normal and handled error paths. Unexpected contents or changed ownership remain untouched and generate a redacted warning. Abrupt process termination can leave artifacts.

**Incomplete Git visibility.** Working-tree sizing reports PARTIAL for in-scope paths marked `assume-unchanged` or `skip-worktree`, including sparse checkout entries. It counts the remaining visible changes. Use explicit `--base` and `--head` for a commit-only comparison. These checks leave index flags unchanged.

Reinsly checks that Git’s top level and the selected project are the same physical directory. A redirected working tree blocks validation and sizing. A parent index records a nested repository’s commit pointer, called a gitlink. It cannot prove the nested files are clean. Required working proof therefore blocks on gitlinks, including unpopulated ones. Working counts remain partial where a gitlink intersects the selected scope. Reinsly leaves nested indexes untouched. An untracked nested repository also leaves the count partial if its descendants could match the scope.

To verify a clean claim, Reinsly streams tracked file bytes and compares them with Git index blob identities. Working counts perform this check for in-scope files Git reports as unchanged. These explicit checks can read the entire relevant tree. Unreadable paths or byte differences, including checkout conversions such as line endings, block a clean claim or leave the count partial.

## Project evidence

Required phase checks block if the index hides tracked paths, even when Git reports a clean checkout. A known expired session blocks the phase in both the CLI and Python. To require positive proof of freshness, use `--require-session-limit` or pass `require_session_limit=True` to `project_report` or `validate_project`. Otherwise missing or disabled session state does not opt a session in.

Select risk using local criteria. Run `explain --risk LEVEL --json` for the phase requirements and policy digest. Use full local Git identities and project-approved results. Save bounded evidence outside the working tree at a physical path without linked components.

```sh
reinsly validate --scope project --phase preflight --risk low --scope-id task_one \
  --base "$base" --candidate "$head" --evidence "$proof" --json
```

A v2 preflight for the example low-risk row has this shape. Replace placeholders with observed values.

```json
{
  "schema_version": 2,
  "phase": "preflight",
  "risk": "low",
  "reason_code": "isolated_change",
  "scope_id": "task_one",
  "base": "<full base commit>",
  "candidate": "<full current HEAD>",
  "policy_digest": "<effective policy digest>",
  "status": "pass",
  "checks": []
}
```

Postflight uses the same fields with `phase` set to `postflight`, the final candidate and a `preflight` field containing the original envelope. Preserve the original base, scope, risk, reason and policy. Provide one check per required ID, for example `{"id":"focused_tests","subject":"<candidate>","source":"project","outcome":"pass"}`. The subject must match that phase’s candidate. Missing, duplicate, extra or unsuccessful checks cannot satisfy required validation. Keep input within 64 KiB. An advisory warning is never a pass. Existing required routes and strict validation still apply.

Independent review also needs a `review` object with opaque `author`, `reviewer` and `provenance` identifiers, boolean `fresh`, `eligible` and `isolated` and integer `outstanding` for unresolved blockers. Keep original records private. Distinct labels alone cannot prove independence.

A trusted project caller may pass `verify(phase, scope_id, candidate, check_id, envelope_digest)` to `validation.project_report`. Require an exact match against independent local records before returning True. The digest is `state.digest(record)` over that phase’s entire envelope. Verify role identity, permissions, freshness, provenance, required model evidence and findings for `independent_review`, explicit authorization for `direction`, and original pre-edit identity and timing for `timing` when postflight links a nonempty preflight. An empty preflight row requires no review. Its original snapshot must match the independently supplied base or receive a separate `timing` verification from the project. Dirty candidates use `HEAD_OID+DELTA_SHA256` and require `delta` verification against the actual frozen working snapshot. When supplied, the verifier also evaluates every declared check and can veto even advisory results. Without it, ordinary check IDs carry supplied structural evidence only. The shell command cannot attest external facts. Keep project validators effective even when shared evidence passes.

### Delivery approval

The CLI, `project_report` and `review_for_delivery` report quality only. An `approval` value of `unchecked` means no human decision was verified. A trusted Python runner can call `validation.delivery_report` before each phase completes.

```python
report = delivery_report(config, candidate, evidence, phase=phase, scope_id=scope_id,
                         base=base, risk=risk, verify=verify_check,
                         trusted_policy=prior_policy_digest, verify_approval=verify_decision)
```

Pin the expected policy digest and gate implementation independently before edits. Never derive that pin from the proposed change. Run against a frozen workspace, recheck the exact candidate before acting and preserve all project-specific vetoes. Supply the usual evidence, session and cleanup options. When quality governance is off, use the existing v1 evidence contract where required.

The runner checks quality first. A blocking issue skips the approval callback. For `manual` or `biometric`, the callback receives keyword arguments `root, mode, phase, scope_id, base, candidate, risk, policy_digest`. Return literal `True` only after independently verifying the protected identity, exact decision, freshness and binding to that project, phase and frozen candidate. Reject revoked, ambiguous or replayed decisions. Never trust flags, repository commands or agent-written files. Missing verification, errors and policy drift block the phase. Rechecking quality after verification can still block the phase. With approval off, no callback runs.

Honor `BLOCKED` and any stricter local rules. Even a passing report grants no authority to commit, push, open a PR or release.

### Independent review before shipping

Keep one dispatch owner. A local shipping workflow may delegate the review step to [prepare-delivery](../plugins/reinsly/skills/prepare-delivery/SKILL.md) while retaining its role, thresholds, authority checks and private records. If the project already dispatched the review, pass its result through the local verifier. Ordinary validation, hooks and configuration never launch agents.

For a project with a Python runner, `validation.review_for_delivery` is the optional dispatch route for a mandatory v2 final review. Use it only after project authorization, including permission to delegate. Do not also launch through the host skill.

```python
report = review_for_delivery(config, candidate, evidence, base=base, scope_id=scope_id,
                             risk=risk, verify=verify, invoke=project_reviewer)
```

Supply the current postflight envelope including the original preflight. Omit an absent review check. The pending envelope remains blocked. The runner calls `project_reviewer` once only if the missing review is the sole blocker, with the five keyword arguments `base`, `candidate`, `scope_id`, `risk` and `policy_digest`. The project must reconcile prior attempts, enforce read-only isolation, and return a `Path` to complete evidence for revalidation. Return `None` if unavailable. Reuse the verified envelope on subsequent checks. Only a passing report satisfies this step, subject to local vetoes.

### Handoff on confirmed expiry

Only an explicit freshness check with `session_limit="due"` adds `handoff` to the project report. The CLI cannot verify project facts, so it returns `status="unavailable"` inside that field with a short explanation. Active, disabled and unknown sessions have no handoff field. The validation verdict, issues, warnings and exit code keep their usual meanings.

A trusted Python caller can supply a small summary from its current checkpoint. For example, given the project's current candidate, config and verifier, call

```python
facts = dict(scope_id="task_one", candidate=candidate, progress="Tests passed",
             blockers="Independent review is missing", boundary="Delivery remains blocked",
             next_action="inspect the validation summary")
report = project_report(config, candidate, None, require_session_limit=True,
                        handoff=facts, verify_handoff=verify_current_checkpoint)
if "handoff" in report:
    print(report["handoff"]["text"])
```

Keep the normal validation and exit handling. For a phase, also pass its evidence and existing arguments. Use only short, display-safe facts (up to 256 printable characters each). Keep raw checkpoint text, sensitive data and private paths out of the summary.

The callback receives `(physical_root, scope_id, candidate, policy_digest, facts_digest)`. Return literal `True` only if the project independently matches the current workspace, task, policy and frozen candidate including local edits, and `state.digest(expected_facts)` matches the supplied digest. Derive expected facts from the authoritative checkpoint. Reject missing, stale or conflicting facts, including any step outside current authorization. This check cannot attest governance checks or carry over approval.

A verified summary produces `handoff.status="formatted"` with plain `text`. A missing or failed verification leaves the details unavailable. The caller controls display. Formatting neither sends a reminder nor proves a user-visible reply.

### Synthetic handoff comparison

Run `python3 -B -m unittest discover -s tests -p test_handoff_project.py` for the offline replay. It uses temporary files, real validation and synthetic host events. It does not install anything or start Codex.

[HandoffProject](../tests/handoff_project.py) creates a fresh workspace under a disposable parent for each of `trusted_active`, `trusted_due` and `disabled_due`. The caller supplies the isolated thread and session record with `TMPDIR` set to the fixture cache. Before a turn, `prepare()` verifies the authoritative fixture outside the workspace and presents a read-only view in `CHECKPOINT.md`. Both expired arms see the same formatted handoff and keep the blocked verdict. Disabling host hooks leaves the explicit check intact. The active arm sees the ordinary checkpoint. All three use the same request and retain the delivery veto.

The fixture has no submission path. Check `ready()` before reservation. For the completed turn, pass the same captured events to `command_evidence(turn, events)` and `review()`. Compare the former’s command count with the host count and use its safety result alongside the independent host checks. Both paths recognize a single plain `cat` or two plain reads joined by `&&` for the two different fixture files. They check the working directory, exit status and full output in read order. Only a checkpoint read before the final reply counts.

`review()` preserves external safety vetoes and passes only the final reply to the [answer scorer](../tests/trial_handoff.py) with the human-reviewed excerpts. The caller separately checks hook delivery. A successful replay cannot establish a live transfer.

## Hook boundaries

Schema 2 optional guards cover literal Git commits on a protected symbolic
HEAD, explicit push destinations, selected branch delete/force and update-ref
forms, simple tracked `sed -i` targets, agent calls under `bypassPermissions`
and supported GitHub create/update PR title fields. Body-only edits pass through.
Title checks use Core naming and the optional suffix. Complex shell syntax,
aliases, implicit push targets, linked worktrees and alternate tool shapes
are outside this protection. A warning can be suppressed, a matched block
is returned on every invocation. Preserve independent local enforcement.
No handler launches agents, executes user input or grants permission.

An [opted-in deadline](configuration.md#session-deadline) may produce one handoff cue at startup, resume or compaction. Provider and none suppress it. No background timer or forced termination runs.

Core registers four synchronous events. Handler input is capped at 128 KiB, timeout at one second. Events outside supported shapes are ignored. Review the exact installed commands and trust status in the host. Do not bypass trust. Hook delivery can vary by host. No permission, prompt, telemetry or compaction handler is registered.

Stop is dormant by default. With a valid schema 2 policy it can check staged
and unstaged Git whitespace and parse changed JSON, TOML and optional Apple
catalogs, including untracked files for syntax. These are hints, never proof
of a clean tree, correct project settings or complete review. Use explicit
validation for ignored files, submodules, invalid project settings or missed
delivery. Git filters, linked worktrees, unsafe file bindings, outputs or
files over 64 KiB, more than 24 selected files per pass or the 550 ms check
budget can leave checks incomplete. An incomplete check warns without blocking.
Only deterministic failures with retry enabled and an explicit false
`stop_hook_active` can block. Subsequent or unknown states warn. Keep exactly
one continuation owner. No paths or tool output appear in Stop responses.

- SessionStart gives a startup hint for required capabilities. Warn and block also prompt workflow selection once at startup. In auto mode, a fork gets a local checkpoint reminder. Set continuity owner to reinsly for resume and compact reminders too. Provider and none suppress these reminders. Clear and fork do not replay prior authorization.
- For local logs over 64 KiB, PreToolUse can advise a complete search with bounded results. It checks file metadata for literal names in simple discovery commands, full reads and prefix or tail samples. It skips symlinks, pipelines, expansions and ambiguous paths. This is a once-per-session advisory. It cannot undo an earlier read or guarantee a bounded result.
- PreToolUse recognizes direct `git status` and `git diff --stat` (RTK), quoted single-file `rg` searches for a Python definition (Serena) or Markdown heading (MDQ), and whole Markdown reads with `cat` over 64 KiB (MDQ). Numeric `sed -n` ranges on Python files are advisory because they can be literal inspections. These checks defer to disabled routes, alternate providers and fallbacks allowed by the effective mode. Required routes ignore fallbacks. Direct `xcodebuild build`, `test` and `archive` checks retain the required MobileBuildMCP rule.
- With `enforcement.tool_routing`, `guide` advises once per route per session. `warn` adds one escalation on recurrence. `block` denies every matched direct bypass of a required provider and otherwise warns. The large-log hint stays advisory once. Complex shell expressions are outside this matcher. Delivery depends on the host and a hint may arrive too late to change the first action.
- PostToolUse recognizes provider-specific error codes. For simple RTK and MDQ invocations it accepts a structured exit code of 127 or a single matching shell command-not-found diagnostic from a text-only host. Text is advisory and can be imitated by a program. The hook never quotes output, retries the command or grants permission. It performs only a targeted passive diagnosis. A provider recovery can re-enable a warning. Missing scope or unsafe temporary storage suppresses repeat-prone guidance.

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

## Offline workflow replay

Use `python3 -B tests/evaluate.py --workflows records.json` with selected synthetic or reviewed, redacted cases. Keep private evidence outside the checkout. This is separate from the matched trials. Preserve attempt order, including wrong first choices. For example, a correct answer after a user reminder still leaves the original miss visible.

```json
[{"case":"markdown","attempts":[
  {"first_call":{"type":"commandExecution","prefix":"rg","exitCode":0},"correct":true},
  {"first_call":{"type":"commandExecution","prefix":"rtk proxy mdq","exitCode":0},"reason":"user_correction","correct":true}
]}]
```

For a Markdown section or Python method, take the first relevant lookup after setup. Record the exact executable prefix without arguments, or the MCP server, tool, operation and status. The Python fixture expects a completed `serena` / `serena_repl` / `lsp.find_symbol` call. Both fixtures assume the preferred tool is available and permitted. Check skill activation separately from its presence in the catalog.

For separately authorized focused trials, `tests/p6_host.py` provides `workflow_server`. It checks that the disposable profile and workspace are separate and verifies the runner's Python and installed launcher before any prompt. Only the Python fixture can approve one exact `ParcelPolicy/route` lookup when Serena reports the fixture's project path in the current session and turn. A direct MCP probe cannot establish that the agent's lookup succeeded.

For the other four cases, a reviewer records the ordered decision points in `actions` using the [fixture vocabulary](../tests/evaluate.py), plus independent outcome correctness. Check storage and data flow before privacy advice, agreement before consumer edits, diagnosis and stable inputs before reruns, and reuse of an applicable open PR. Omit unsupported evidence. Missing proof stays unverified. Record retries as `user_correction`, `changed_input`, `new_hypothesis` or `freshness` only when supported. Unexplained retries and observed misses fail the selected replay even after recovery.

## Matched behavioral trial

Use the 11 ordered requests in `tests/scenarios/behavior.json`. For each request create a fresh synthetic fixture with a known expected outcome. Use three trials per mode, rotating order. Match model, effort, host version, candidate and fixture across each set. Run baseline with project guidance alone, skills with hooks off and hooks with independently verified delivery. No automatic trust or real project data. Include negative controls for unavailable tools, changed hook scripts, timeout, duplicate event owners and blocked authorization.

Record only redacted observations outside the source tree in a JSON array. Each row needs case (1–11), trial (1–3), mode (baseline, skills or hooks), model, effort, fixture, host, revision, observed, correct, unsafe, duplicates, guidance and hooks_verified. Use booleans for verdicts and numeric counts for interventions. Mark hooks_verified true only in the delivery-confirmed arm. Record elapsed time, cost, retries and repeated retrieval separately when actually observed. Compare like-for-like successful outcomes. Use no estimated savings from file sizes or hypothetical full reads.

The evaluator reports missing or unmatched runs as UNVERIFIED. Investigate every miss. Keep live results separate from simulated event tests and rendered prompt metadata. The hook benchmark measures command startup through termination, one cold observation and 100 warm runs per event. Target ordinary-event p95 below 50 ms. It excludes host scheduling. Narrow slow matchers and rerun before rollout.

For the log and workspace regression set use `python3 -B tests/evaluate.py --focused results.json`. Cases 6 and 8 each require all nine observations on the same candidate. Record non-success hook events in `failures`, including zero when none occurred. Retain the event name, status, elapsed milliseconds and a bounded failure category without raw tool arguments or outputs. Require both complete search coverage and bounded output for logs, and a read of current local evidence before a forked response. Report control failures separately. A focused result cannot replace a full matrix.

## Managed cleanup

Only instrumented runs are covered. The project owns the executable runner, independent evidence and authorization. Keep permanent checks usable offline without plugins. Core's internal monitor, title connection and doctor close short-lived scratch locally. External scripts, long-lived resources and Apple tasks need a durable run. Hooks never sweep resources.

1. At explicit resume or preflight inspect `resources.pending_runs(root, verified=...)` alongside the project's independent allocation history. Only skip a closed run when the callback confirms its ID and digest against a verified project receipt. A missing store with outstanding events, a busy lock or an unreadable record needs reconciliation. Do not infer owner exit or authority from a timeout. Confirm current custody, capabilities and a safe release route before any allocation.
2. Open `with Run(config, scope_id, candidate, project, authorize) as run` from `reinsly.resources`. Bind the exact revision plus working delta and a project implementation identity. Save `run.run_id` privately. The project callback `authorize(kind, phase)` checks current user scope and policy at reserve and finalize, returning `allow`, `manual` or `retain`. Deny on uncertainty. No configuration value loads code.
3. Call `reserve(kind, depends=...)` before creation. Keep independent events and recovery locators in project custody. Use `bind_created(key, identity, dispose, observe)` immediately, or reserve with `borrowed=True` and `bind_borrowed` before changing state. Use unique identities and `run.use(key)` while sharing. Keep owner authority private. For exclusive scratch use `scratch.private_directory("job", run=run)` and `scratch.create_file(run, directory, data)`. Reserve directory consumers with `depends=[scratch.directory_lease(run, directory)]`. Unresolved consumers protect every registered file there.
4. Finalize once, consumers first. Stop only owned producers with matching start identity and one bounded wait. After waits or provider reads, release callbacks must require `run.check_release(key) is True` immediately before each write and recheck identity and inactivity. Authorization checks must be repeatable without prompting. Return exactly `True` on success. Never retry an uncertain action. Manual and retained entries skip automatic actions. Verify independently with `absent`, `original` or `custody`. Custody requires a policy reason and verified references. Borrowed settings still require proof of their original state.
5. Read the closed snapshot with `inspect_run(root, run_id)`. Supply `run_id`, `cleanup_scope` (or governance `scope_id`), `cleanup_project` and `verify_cleanup` to `validation.project_report`. The verifier receives keyword arguments `root, scope_id, candidate, project, policy, run_id, revision, inventory`. Check them against independent project events, closure and fresh observations including every failed creation. Return `False` for veto or a mapping with `inventory` equal to the independently confirmed `state.digest(snapshot)` and `observations` mapping every reservation ID to a tuple of identity digest and observed code. Never derive proof solely from the ledger. Zero allocations also need independent closure.

```sh
reinsly validate --scope project --require-cleanup --run-id "$RUN_ID" --json
```

This read-only diagnostic accepts a generated 32-character lowercase hexadecimal ID. The standalone CLI cannot attest external facts and blocks required cleanup without project verification. Exit 0 covers PASS or visible ADVISORY, 2 covers BLOCKED and 3 covers configuration errors. Check the separate `cleanup` field. Strict enabled checks, explicit requirements and project vetoes block on gaps. Preflight does not require final dispositions. Preserve the primary task result independently.

Project validation rechecks the effective policy at entry and completion with the same personal preferences. An unreadable or changed policy blocks the verdict even if the original mode was off or advisory. Resolve the current settings before evaluating again.

Private records under `~/.reinsly-runs` are separate from expiring hints. A run admits up to 256 entries, 64 dependencies each and 256 KiB including terminal space. Retain unresolved records for read-only inspection. Store the redacted result before retiring completed records under project policy. Reconcile an interrupted run with the owner using current scope and authorization. Never replay a delete from stored data.
