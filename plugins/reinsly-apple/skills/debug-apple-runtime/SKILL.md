---
name: debug-apple-runtime
description: Investigate a native crash, launch issue or UI regression using runtime evidence. Skip purely static questions.
---

# debug apple runtime

Use the shell to read shared files from this plugin’s root (the parent of the installed `skills` directory). Read and follow `references/boundaries.md`. For repeated launch checks, reuse one tested state probe within the helper rules there. For requested macOS UI evidence, consult the optional Peekaboo procedure there.

1. Establish the reproduction path, candidate, scheme and safe fixture. Verify the active platform, available destination and interaction permissions.
2. Observe launch and the affected action separately. Use visible UI evidence only where necessary. Distinguish a locked host or unavailable destination from an app defect. Avoid private accounts and destructive recovery.
3. Report the last confirmed runtime step, relevant sanitized diagnostics and a targeted next check.

Use the Apple resource lifecycle (`references/resource-lifecycle.md`) before allocation and at completion.
