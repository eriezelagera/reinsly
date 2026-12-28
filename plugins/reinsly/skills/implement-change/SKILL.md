---
name: implement-change
description: Implement an authorized scoped change. Skip discussion-only and planning requests.
---

# implement change

Follow [project and evidence boundaries](../../references/boundaries.md).

1. Confirm scope, branch and dirty paths. Trace callers and shared constraints. Preserve existing edits. If behavior changes, run a focused reproducer before editing.
2. Make the smallest coherent patch. Recheck affected targets and offline behavior. Inspect the final diff for accidental churn or sensitive data.
3. Use validate-change for evidence. Summarize what changed and remaining risks. Stop at the agreed delivery boundary.
