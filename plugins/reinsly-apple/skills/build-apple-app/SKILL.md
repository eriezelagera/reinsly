---
name: build-apple-app
description: Compile a native Apple target when a build is requested or needed. Skip planning and runtime-only questions.
---

# build apple app

Use the shell to read shared files from this plugin’s root (the parent of the installed `skills` directory). Read and follow `references/boundaries.md`.

1. Check current project or workspace, scheme, configuration, platform, destination and tool session defaults. Confirm the chosen route is allowed.
2. Build the smallest relevant scheme and inspect final status and diagnostics. Do not change signing, accounts or destinations to force success.
3. Identify the candidate and destination. Report compilation separately from tests and runtime.

Use the Apple resource lifecycle (`references/resource-lifecycle.md`) before allocation and at completion.
