---
name: run-apple-tests
description: Run or diagnose a native Apple test suite. Skip compile-only checks.
---

# run apple tests

Use the shell to read shared files from this plugin’s root (the parent of the installed `skills` directory). Read and follow `references/boundaries.md`.

1. Confirm the test plan, scheme, configuration, destination and discovered tests. Use the narrowest relevant selectors. Preserve prior result bundles.
2. Monitor the single run through completion. Read the final result bundle for executed count, failures, skips and errors. Zero tests, a started run or a locked UI gives no passing proof.
3. State the exact tested scope. Report blocked UI and missing final results explicitly.

Use the Apple resource lifecycle (`references/resource-lifecycle.md`) before allocation and at completion.
