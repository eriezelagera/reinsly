---
name: implement-change
description: Implement an authorized scoped change. Skip discussion-only and planning requests.
---

# implement change

Use the shell to read shared files from this plugin’s root (the parent of the installed `skills` directory). Read and follow `references/boundaries.md`. When the project delegates phase checks, validate preflight before editing. Preserve its original evidence for postflight.

1. Confirm scope, branch and dirty paths. Before changing consumers, check that shared behavior and project exceptions are settled. Keep independent work moving. Recheck constraints and permissions at phase changes. Follow Git naming (`references/git-naming.md`) for authorized branches and commits. For a bug, reproduce the failure safely when feasible.
2. Trace callers and make the smallest complete change. For governance migrations, verify the new owner handles the workflow before retiring superseded routes. Test overrides, near misses and offline safeguards. Inspect the diff for omissions, duplication and sensitive data.
3. Before adding a test, identify the regression it catches and check existing coverage. Extend or parameterize a case when only inputs differ. Prefer observable behavior over implementation details. Keep separate tests for distinct failure modes or required independent proof.
4. Trace the final diff to the requested behavior in the original project. If only supporting work changed, verify the original path still gets the intended result. Use `reinsly:validate-change` for evidence and report remaining gaps.

Check for an existing project command before writing custom tooling. Reserve managed resources before creation and finalize them on every exit. Follow the cleanup procedure in the shared boundaries above.
