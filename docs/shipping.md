# Shipping Reinsly

This procedure applies to this repository. The two distributable plugins carry no Reinsly-specific approval rules. The [local skill](../.agents/skills/ship-reinsly/SKILL.md) coordinates the work. [The project gate](../scripts/shipping.py) reads Git and the bundled Python sources directly, so it works without installing plugins, trusting Codex hooks or starting a model.

## Before editing

Check `python3 -IB scripts/shipping.py approval-mode`. This repository preserves its existing gate when the [approval key](configuration.md#human-approval) is absent. New consumer projects default to off. Keep all checks, reviews, explicit permissions and migration rules on every route.

| Result | How to verify a phase |
| --- | --- |
| `operator` | Use the [private operator procedure](#private-operator-records) for an unenrolled checkout with an omitted key or explicit `manual` |
| `native-required` | Follow the [Touch ID procedure](native-approvals.md) for a protected enrollment with an omitted key or explicit `biometric` |
| `automatic` | Use [protected evidence](#protected-evidence) for explicit `off` after administrator activation |

Stop on any other result. Never switch routes to resolve missing proof.

1. Review the checkout, existing hooks and current task. Verify the current `origin/main` against the intended upstream. Preserve unrelated work. Create a clean [working branch](../plugins/reinsly/references/git-naming.md) descended from that base. A clean branch can contain earlier reviewed work.
2. Choose a unique scope ID such as `parser_fix_01` and the highest applicable risk. The path classifier checks every outgoing commit, including changes later reverted. Raise the level for the actual effect, including permission changes and destructive operations.
3. Run preflight. The gate writes a private request. Verify it through the selected route before doing any edits. A pass binds the branch, parent, upstream, policy, scope and risk.

```sh
plugins/reinsly/bin/reinsly explain --risk high --json
python3 -IB scripts/shipping.py preflight parser_fix_01 high
```

| Risk | Typical scope | Before editing | Additional final checks |
|---|---|---|---|
| Low | README, documentation and project icon | Scope | Check links, artwork and examples |
| Medium | Shared skills, references and tests | Scope and impact | Focused tests and author review |
| High | CLI, adapters, configurations and hooks | Add design review by the author | Regressions and author review |
| Very high | Governance, installation, permissions, destructive behavior, CI or unclassified paths | Add explicit direction and independent design review | Regressions, author review and documented host applicability |

All levels require the full offline suite and independent final review. Run package validation for plugin or marketplace changes. Use [the declared rows](../.reinsly/config.toml) for exact check IDs. Assess installed-host behavior separately whenever a change affects it. Record the host, candidate and observed result or explain why a host check does not apply. Missing required host evidence blocks approval. Live trials, installation or changes to trust require their own authority.

## GitHub Actions

When creating or changing a workflow, check every external action in its steps. Repeat this check during shipping review. Use the upstream repository’s latest stable release to identify the major version and verify that the publisher maintains the corresponding major tag. For example, a stable release of `v7.1.0` calls for `@v7`. Skip drafts and prereleases. Check runner compatibility and release notes for breaking changes, especially changes to permissions and credentials.

Major tags can move as publishers ship fixes. Record the release, tag and compatibility evidence privately with the review. Apply routine updates silently. If the stable release or major tag cannot be verified, or upgrading needs a compatibility decision, pause that workflow change and report the blocker.

Keep action references on single lines. The [offline tests](../tests/test_workflow_actions.py) check tag syntax for this repository’s block-style steps. They cannot establish upstream freshness or parse every YAML construct. Inspect all steps during review, including any syntax outside that check. Local paths, container images and calls to reusable workflows are outside this action-tag rule.

## Local Git hooks

Inspect `git config --show-origin --get core.hooksPath` and existing hooks before opting in. After reviewing the scripts, a maintainer with no existing hook owner can run `git config --local core.hooksPath .githooks`. If hooks already exist, integrate all three checks with the existing owner and preserve the original arguments and stdin for each check. Do not replace unrelated hooks. Verify the active path on the branch where you work.

The [commit hook](../.githooks/commit-msg) checks the staged candidate and approved message. While a commit pin is active, the [reference transaction hook](../.githooks/reference-transaction) checks the actual commit before Git moves the approved branch. Only a new commit with the reviewed tree, identities, message and single approved parent qualifies. Amendments, merges and resets of that branch can be blocked. The [push hook](../.githooks/pre-push) accepts one matching fast-forward branch update to origin and compares ref names exactly.

Use Python 3.11+ and a Git checkout that supports the prepared phase of reference transactions. Local hooks are opt-in and bypassable. They cannot protect another clone or enforce server policy. Follow these gates even if hooks are missing. Use protected branches and required checks when available.

## Verify the candidate

Stage only the intended work and review the complete diff, including binary files and executable bits. Remove sensitive content. Check both author and committer against the intended account's verified GitHub noreply identity. Keep email privacy enabled. Check the proposed subject and PR title with the [naming checker](../plugins/reinsly/references/git-naming.md).

```sh
git diff --cached --check
python3 -IB scripts/shipping.py test
python3 -IB scripts/shipping.py postflight 'fix: handle empty parser input'
```

The test command records one successful offline run per frozen snapshot. It rejects unstaged or untracked work, hidden index entries, nested repositories and understated risk. Run targeted checks where useful before this final run. Use `--title` to specify a combined PR title for a series. A single change uses its subject as the PR title. Use a single-line commit message matching the request. Commit the entire reviewed index. Partial commits and alternate indexes are blocked. The candidate binds the staged tree, parent and original preflight. A new tree needs a new test result and final review.

The first postflight attempt requests review. Use one dispatch owner for [independent review](validation.md#independent-review-before-shipping). Confirm authorization, check for an existing review, then give an eligible reviewer the exact diff, request, tests and relevant constraints in an isolated read-only context. Do not treat author checks, a second label or access to write-capable tools as isolation. Block on outstanding correctness, privacy, security or material regression findings. Reuse matching evidence. Reconcile interrupted dispatch before retrying.

## Protected evidence

The [protected verifier](protected-verifier.md) is disabled pending host and remote acceptance. Keep the current gate until a separate administrator verifies the provider and completes a disposable host trial under both policies. Test interrupted operations, revocation, stale and forged evidence, ref races and replay. Preserve the host trial evidence separately. Synthetic tests cannot activate a checkout. Any enrollment conflict or unexpected change to the protected baseline requires administrator recovery under the prior policy.

For an activated checkout, run the ordinary preflight, test and postflight commands without `--confirm`. Never create owner pins. Use `--through commit` or `--through push --expected-old OID` only with separate permission for each action, using 64 zeros for a new branch. Only the protected broker performs delivery. Use `python3 -IB scripts/native_delivery.py REQUEST_ID` to read its recorded result for the exact verified postflight request. Verify live refs independently. Reconcile interruptions with the provider and actual local and remote refs before resuming. Never repeat a consumed action. PRs require separate authority.

### Verifier contract

The [adapter](../scripts/shipping_evidence.py) accepts only an administrator-protected macOS executable at `/Library/ReinslyShipping/<checkout digest>/verify`. The digest is `reinsly.state.digest` of the canonical checkout path. Installation follows host acceptance under separate authority. The executable must consult independently protected records outside the agent's control. Reject missing, expired, ambiguous, modified or revoked evidence. Do not rely on the caller's Git refs, local receipts, check names or assertions of success.

* Read the version 1 JSON context from standard input. Independently verify the project, checkout, exact origin, trusted main, gate code, policy, branch, scope, risk, phase, clean preflight timing and all required checks. For postflight match the parent, staged tree, original preflight receipt, actual frozen offline run, identities, message, title and delivery plan. Check reviewer eligibility, isolation, freshness, exact report and zero outstanding findings.
* Accept only read-only `verify`, `tests` and `status` on the public port. The tests lookup returns the exact snapshot and protected issue time. Status returns the context binding, committed OID and pushed OID when authorized. Only the private broker channel may consume permissions. A local commit or push attempt in automatic mode is blocked.
* For `verify` return JSON with `operation` and `receipt`. The receipt includes `binding` (digest of the entire context), `issued` (original Unix seconds, valid for less than 24 hours), `trial` (host acceptance digest), ordered `passed` IDs, `evidence` mapping every ID to its source digest and `authority` mapping exactly the authorized Git actions to permission digests. Use lowercase SHA-256 hex. For independent review include the validated `review` metadata and use the report digest for its evidence entry. Return failure if any record cannot be independently verified.

## Private operator records

The operator is a trusted human who verifies source records independently of the authoring agent. No script grants approvals. The gate writes requests into the ignored, owner-only `.agents/local/shipping/` directory. Never commit those files. Keep raw evidence, reviewer provenance and permission records private. Use a fresh scope per attempt and preserve original records.

1. Read `TOKEN.request.json`. Compare it with the original task, scope, Git state, check results, policy and authorization. For preflight, verify the checkout is still clean before the first edit. For postflight, verify the original preflight timing, the actual test result and exact staged changes. Check identity hashes against the local Git identities. Reject records supplied solely by the author without independent confirmation.
2. Only after verification, the operator creates `TOKEN.json` beside the request. Set `request` to TOKEN, `issued` to the current Unix second and `passed` to the exact ordered list of verified check IDs. The following illustrates the shape of a low-risk postflight receipt with placeholder values. Omit `review` when the phase has no independent review.

```json
{
  "request": "replace_with_request_digest",
  "issued": 0,
  "passed": ["documentation", "offline", "independent_review"],
  "review": {
    "author": "developer",
    "reviewer": "reviewer",
    "provenance": "private_review_record",
    "eligible": true,
    "fresh": true,
    "isolated": true,
    "outstanding": 0
  }
}
```

3. Rerun the phase. The gate reports a missing owner pin with its key and digest. After independently verifying the exact receipt, the operator records that digest with `git config --local reinsly.preflight DIGEST` or `git config --local reinsly.postflight DIGEST`. Rerun the phase. Review approval alone leaves delivery blocked.
4. The operator pins `reinsly.commit` only with explicit authorization for that exact candidate. Save the complete value printed by the gate, including the branch prefix (`refs/heads/BRANCH:DIGEST`). This lets linked worktrees skip unrelated ref updates without reading private records. The protected branch still requires both current receipts when Git prepares to move it. After committing, use `python3 -IB scripts/shipping.py push` to verify the resulting parent, tree, identities, title and destination. Pin `reinsly.push` only for a separately authorized push. Rerun the check before sending the reviewed branch. These commands never commit or push.
5. Verify the remote head. Open an authorized PR against main and verify its saved title. Require successful CI before integration. Never push directly to main. Merge, release and publication are separate decisions. Clear spent pins after delivery. Until the push completes, retain the original commit pin so the push gate can recheck it. Pins are local to the repository, so coordinate one active delivery at a time.

Owner pins are a local trust boundary. Anyone able to change local Git configuration can impersonate the operator. They do not authenticate a human, replace server-side protection or establish reviewer isolation on their own. Never allow the authoring agent to create pins. Revalidate authority on resumption. Receipts expire after 24 hours.

## Recovery and rollout

- Missing, stale or incorrect preflight blocks delivery. Preserve the work. Start a new scope from a clean base with verified preflight and reapply the reviewed changes. Never manufacture historical timing.
- Changed policy or base invalidates the original request. Treat policy migrations as very high risk. Review both policies under the original rules. Use the last approved gate from a separate trusted baseline to evaluate the transition, then test the new rules in a disposable checkout. Never use a candidate's relaxation to approve itself. Escalate a policy digest mismatch to the maintainer for an explicit migration decision.
- For initial adoption, use the existing project rules and record missing historical proof. Run advisory fixtures first, then required fixtures. A bootstrap trial cannot provide formal sign-off for its own installation.
- If a check fails, correct the cause and repeat the affected checks. Preserve evidence after failures or interrupted writes. On rollback restore the prior instructions, policy, scripts and previous local hook configuration together. Keep the previous independent protections in force. Do not change remote rules or consumer repositories.

The [PR workflow](../.github/workflows/validate.yml) runs package checks and offline tests on macOS for pull requests targeting `main`, `release` or any branch under `release/`, including nested names such as `release/v1/hotfix`. Keep the required check names `offline (3.11)` and `offline (3.x)` aligned with the branch ruleset. CI cannot see private owner records or attest to local authorization.
