---
name: prepare-delivery
description: Prepare a requested handoff, delivery candidate, branch name, commit subject or PR title. Skip discussion of whether to release.
---

# prepare delivery

Follow [project and evidence boundaries](../../references/boundaries.md).

1. Confirm the authorized stopping point. Verify base, head, task-owned changes including new files, required tests and independent review against the exact candidate.
2. Apply [Git naming](../../references/git-naming.md). Check for an existing PR and the project's template when relevant. Separate local checks from remote acceptance.
3. Report readiness, unresolved gates and rollback. Preparation grants no authority to write. For separately authorized delivery, verify the saved head and requested PR metadata before reporting success or retrying an ambiguous write. Stop at the pushed head for branch-only requests. Merge, signing, publication and trust require separate authority.
