---
name: validate-apple-platforms
description: Select and verify affected Apple platform surfaces. Skip tasks without Apple impact.
---

# validate apple platforms

Use the shell to read shared files from this plugin’s root (the parent of the installed `skills` directory). Read and follow `references/boundaries.md`. For requested macOS UI evidence, consult the optional Peekaboo procedure there.

1. Map changed code to consuming apps, extensions, widgets, intents and shared packages. Check platform-specific availability and role restrictions.
2. For each affected surface, identify the minimum reliable evidence and run only authorized checks. A simulator cannot establish physical device or live cloud behavior.
3. Report each surface and evidence category separately. Preserve deferred checks as unverified.

When using MobileBuildMCP, check session defaults before the first build or test and after a
destination change. Verify project, scheme and destination against the active
checkout. Core's optional Swift patch and destination reminders cannot establish
these facts. Keep target selection and approval with the project.

Use the Apple resource lifecycle (`references/resource-lifecycle.md`) before allocation and at completion.
