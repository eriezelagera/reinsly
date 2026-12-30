---
name: validate-change
description: Verify a candidate with proportionate checks. Skip ordinary conversation.
---

# validate change

Follow [project and evidence boundaries](../../references/boundaries.md). For opted-in governance, validate the requested phase with the project’s evidence and check session freshness. An advisory result cannot satisfy mandatory proof.

1. Identify the precise revision and working delta, affected surfaces and project-required proof. Begin with focused tests, then expand by risk. For long runs use the project watcher or the [bundled launcher](../../bin/reinsly) with `monitor --timeout 600 --check /absolute/path/to/status` for a compatible read-only check (75 pending, 0 complete, other exits stop).
2. Check current results against the same candidate. Separate static, build, test, runtime and deployed evidence. Distinguish failed checks, blocked prerequisites and unverified surfaces.
3. Report the scope and verdict with redacted evidence. A required missing result blocks the corresponding claim. Do not launch unrelated tests to fill a checklist.

Check managed cleanup independently of the primary verdict. Follow the cleanup procedure in the shared boundaries above.
