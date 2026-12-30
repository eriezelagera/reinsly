---
name: prepare-delivery
description: Draft commit subjects and PR titles, including wording-only requests. Prefer the project's delivery skill and naming conventions. Default to Conventional Commits. Also covers branch names, handoffs and delivery candidates. Skip plan-only requests and discussion of whether to release.
---

# prepare delivery

Follow [project and evidence boundaries](../../references/boundaries.md). Use the delegated `change-size` check against the immediate parent where configured. Report partial counts and check postflight evidence before delivery.

1. Confirm the authorized stopping point. Verify base, head, task-owned changes including new files, required tests and independent review against the exact candidate.
2. Check the final wording with the project's checker or, for shared defaults, the [bundled launcher](../../bin/reinsly) described in [Git naming](../../references/git-naming.md). Use `check-name-pair` for a commit subject and PR title together. Check for an existing PR and the project's template when relevant. Separate local checks from remote acceptance.
3. Report readiness, unresolved gates and rollback. Preparation grants no authority to write. For separately authorized delivery, verify the saved head and requested PR metadata before reporting success or retrying an ambiguous write. Stop at the pushed head for branch-only requests. Merge, signing, publication and trust require separate authority.

Confirm managed cleanup and protected evidence custody before declaring completion. Follow the cleanup procedure in the shared boundaries above.
