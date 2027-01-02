---
name: prepare-delivery
description: Prepare delivery candidates and coordinate independent review before shipping. Draft commit subjects and PR titles, including wording-only requests. Prefer the project's delivery skill and naming conventions. Default to Conventional Commits. Also covers branch names and handoffs. Skip plan-only requests and discussion of whether to release.
---

# prepare delivery

Use the shell to read shared files from this plugin’s root (the parent of the installed `skills` directory). Read and follow `references/boundaries.md`. For wording only, use the naming step and return the draft without dispatch or writes.

For a versioned release, apply the project's conventions and release versioning guidance (`references/versioning.md`).

Prefer the project's existing commands. Where allowed by `[harness]`, see `helpers/reinsly-flow/README.md` for running a project-defined Python gate and `helpers/reinsly-review/README.md` for previewing or handing off a staged patch. Use the active plugin root. Skip disabled or excluded helpers. A preview or successful handoff cannot establish sign-off.

1. Confirm the authorized stopping point and resolve outstanding decisions affecting the PR's scope. Pin base, head and task-owned changes including new files. Check required tests and original preflight. Use delegated `change-size` against the immediate parent where configured. Report partial counts.
2. Check the final wording with the project's checker or, for shared defaults, the bundled launcher (`bin/reinsly`) described in Git naming (`references/git-naming.md`). Use `check-name-pair` for a commit subject and PR title together. Follow the project template and prefer an existing open PR for the same outcome. Separate local checks from remote acceptance.
3. Before the first delivery write, run the independent review step below. Recheck the candidate and project gates before each protected action. Report readiness, gaps and rollback.
4. Preparation grants no authority to write. For separately authorized delivery, verify the saved head and requested PR metadata before reporting success or retrying an ambiguous write. Stop at the pushed head for branch-only requests. Merge, signing, publication and trust require separate authority.

Confirm managed cleanup and protected evidence custody before declaring completion. Follow the cleanup procedure in the shared boundaries above.

## Independent review

Use the project's risk rules, role, proof requirements, exceptions and blocking thresholds. For delegated checks, inspect `explain --risk LEVEL` for postflight `independent_review`. A missing shared rule never waives local review. Skip dispatch unless independent review is required or explicitly requested. Advisory settings alone cannot authorize a reviewer. A missed mandatory preflight needs project recovery first.

1. Reuse existing sign-off only when the project verifies freshness, independence, policy, scope and the exact candidate, and permits reuse. Join any matching review in progress. Never launch a second reviewer alongside the project's own dispatch.
2. When authorized, invoke the project’s registered read-only reviewer. If selection is delegated, use the host's native reviewer dispatch (e.g. `spawn_agent` with `fork_turns="none"`) in a fresh, read-only context. Verify isolation before access. Missing authority, unavailable isolation or an unknown dispatch outcome blocks dependent delivery. Never silently substitute a self-review or retry a launch.
3. Send only the neutral contract, postflight scope, base, exact revision and working delta, exclusions, test evidence and uncertainties. Assign `reinsly:review-code` where the project delegates review instructions. Include `reinsly-apple:review-swift-code` for relevant delegated checks when available. No edits, shipping, nested delegation or inherited verdict.
4. Wait for the same reviewer. Verify the actual reviewer, isolation, subject and findings against project records. Preserve the result in the existing checkpoint. Block on missing proof, unresolved blockers or candidate drift. After fixes, refresh affected checks and obtain the review required for the new candidate. Sign-off grants no delivery permission.
