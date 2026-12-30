---
name: build-apple-app
description: Compile a native Apple target when a build is requested or needed. Skip planning and runtime-only questions.
---

# build apple app

Follow [project and evidence boundaries](../../references/boundaries.md).

1. Check current project or workspace, scheme, configuration, platform, destination and tool session defaults. Confirm the chosen route is allowed.
2. Build the smallest relevant scheme and inspect final status and diagnostics. Do not change signing, accounts or destinations to force success.
3. Identify the candidate and destination. Report compilation separately from tests and runtime.

Use the [Apple resource lifecycle](../../references/resource-lifecycle.md) before allocation and at completion.
