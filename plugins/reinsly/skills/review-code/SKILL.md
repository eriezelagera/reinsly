---
name: review-code
description: Review a change for concrete regressions, correctness and missing validation. Skip requests to write new features.
---

# review code

Use the shell to read shared files from this plugin’s root (the parent of the installed `skills` directory). Read and follow `references/boundaries.md`. For delegated independent reviews, match the phase, scope and subject to the project verifier. Treat an unverified identity or missed mandatory preflight as blocked.

For an authorized staged-only preview, check `[harness]` and the active plugin's `helpers/reinsly-review/README.md`. Skip when disabled or excluded. Never dispatch another reviewer from a delegated review.

1. Identify candidate revision, uncommitted delta, base and review scope. Inspect changed behavior and relevant callers, including privacy, recovery and compatibility.
2. Confirm who authored the candidate and whether reviewer role, permissions and evidence are independent. Never assert independence based on role name or a self-check. Do not spawn reviewers without authority.
3. Lead with findings ranked by impact and specific file locations. Give reproducible conditions and the smallest check. Report unavailable independent review explicitly and stop before edits.
