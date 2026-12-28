---
name: review-code
description: Review a change for concrete regressions, correctness and missing validation. Skip requests to write new features.
---

# review code

Follow [project and evidence boundaries](../../references/boundaries.md).

1. Identify candidate revision, uncommitted delta, base and review scope. Inspect changed behavior and relevant callers, including privacy, recovery and compatibility.
2. Confirm who authored the candidate and whether reviewer role, permissions and evidence are independent. Never assert independence based on role name or a self-check. Do not spawn reviewers without authority.
3. Lead with findings ranked by impact and specific file locations. Give reproducible conditions and the smallest check. Report unavailable independent review explicitly and stop before edits.
