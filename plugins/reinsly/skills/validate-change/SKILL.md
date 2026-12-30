---
name: validate-change
description: Verify a candidate with proportionate checks. Skip ordinary conversation.
---

# validate change

Follow [project and evidence boundaries](../../references/boundaries.md). For opted-in governance, validate the requested phase with the project’s evidence and check session freshness. An advisory result cannot satisfy mandatory proof.

1. Identify the revision, working delta, affected consumers and mandatory project checks. Preserve every required gate. For remaining gaps choose the least expensive reliable check. Inspect links and examples for prose, run affected tests for isolated changes, and exercise integration or UI paths where they expose distinct risks.
2. Reuse evidence matching the candidate, scope and environment where permitted. Expand for uncovered risks such as data loss or authorization bypass. Run broad suites at the combined boundary when needed. Avoid repeating covered subsets. Diagnose failures before rerunning and identify the changed input, hypothesis or required freshness check.
3. Map each acceptance criterion to observed results. For adoption, verify installation and routing in the intended host before claiming either. Separate fixture, build, test, runtime and deployment evidence. Redact private details and identify failed, blocked or unverified claims.

For long runs use the project watcher or the [bundled launcher](../../bin/reinsly) with `monitor --timeout 600 --check /absolute/path/to/status` for a compatible read-only check (75 pending, 0 complete, other exits stop).

Check managed cleanup independently of the primary verdict. Follow the cleanup procedure in the shared boundaries above.
