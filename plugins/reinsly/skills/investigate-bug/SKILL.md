---
name: investigate-bug
description: Investigate a failure, crash or regression. Skip speculative feature requests.
---

# investigate bug

Follow [project and evidence boundaries](../../references/boundaries.md).

1. Capture the exact observed failure, environment and constraints. Reproduce safely with the smallest input. Rank hypotheses by direct evidence and impact.
2. Distinguish provider or permission failures from application failures. Check one prediction per hypothesis and reassess when evidence contradicts it. Do not loop on unchanged failures.
3. Report the cause or remaining uncertainty, supporting observations, remediation and regression check. Fix only within authorized scope.

Separate retained diagnostics from disposable scratch before reproducing the issue. Follow the cleanup procedure in the shared boundaries above.
