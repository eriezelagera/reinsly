---
name: investigate-bug
description: Investigate a failure, crash or regression. Skip speculative feature requests.
---

# investigate bug

Use the shell to read shared files from this plugin’s root (the parent of the installed `skills` directory). Read and follow `references/boundaries.md`. Check `.reinsly/config.toml` for harness exclusions before using documented diagnostics. For repeated checks across inputs or launches, proactively test and rerun one private script when allowed. Follow the draft and confirmation steps (`references/persisted-helpers.md`).

1. Capture the exact observed failure, environment and constraints. Reproduce safely with the smallest input. Rank hypotheses by direct evidence and impact.
2. Distinguish provider or permission failures from application failures. Check one prediction per hypothesis and reassess when evidence contradicts it. Do not loop on unchanged failures.
3. Report the cause or remaining uncertainty, supporting observations, remediation and regression check. Fix only within authorized scope.

Separate retained diagnostics from disposable scratch before reproducing the issue. Follow the cleanup procedure in the shared boundaries above.
