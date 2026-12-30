---
name: implement-change
description: Implement an authorized scoped change. Skip discussion-only and planning requests.
---

# implement change

Follow [project and evidence boundaries](../../references/boundaries.md). When the project delegates phase checks, validate preflight before editing. Preserve its original evidence for postflight.

1. Confirm scope, branch and dirty paths. Apply [Git naming](../../references/git-naming.md) when creating an authorized branch or commit. Trace callers and shared constraints. Preserve existing edits. If behavior changes, run a focused reproducer before editing.
2. Make the smallest coherent patch. For governance changes, update the canonical owner, link consumers and test both intended behavior and near misses. Recheck affected targets and offline behavior. Inspect the final diff for accidental churn or sensitive data.
3. Use validate-change for evidence. Summarize what changed and remaining risks. Stop at the agreed delivery boundary.

Reserve managed resources before creation and finalize them on every exit. Follow the cleanup procedure in the shared boundaries above.
