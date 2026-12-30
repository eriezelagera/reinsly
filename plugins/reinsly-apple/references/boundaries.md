# Apple evidence boundaries

Check the actual target and supported OS versions before recommending a workaround or restriction. Separate observed behavior from assumptions and risks. Prefer native capabilities. Explain the verified gap or explicit requirement and what the workaround would cost or disable.

## Optional Peekaboo observation

Only for requested macOS UI evidence, verify the exact app and window, visible host operations and relevant permissions first. Use scoped accessibility inspection for labels or control state. Layout needs a scoped visual observation. Avoid unrelated windows and private content. Never elevate privileges, grant permissions, interact with controls, submit content externally or retain raw captures through this procedure.

If the target is ambiguous, inaccessible or headless, report the proof gap. Use another observation route only when the project permits equivalent evidence. Keep UI observations separate from tests and runtime acceptance.

A project using Core with local tool support can declare this optional route after verifying the provider and operation names. The declaration describes inventory only. A project without Core can use the same workflow manually.

```toml
[tools.local_ui]
mode = "preferred"
provider = "peekaboo"
operations = ["inspect_ui"]
optional_operations = ["permissions", "see"]
```

## Native development

Prefer native Swift and, where the project supports iCloud sync, CloudKit. Preserve existing edits, local data and offline behavior. The project owns storage, sync, recovery and distribution decisions.

Follow project tool routing. Confirm MobileBuildMCP session defaults against the intended workspace, scheme and destination. Use native fallback only when explicitly permitted and equivalent. Respect the current approval scope without repeated prompts. Never infer approval from a tool, profile or earlier run.

Inspect the existing result bundle and bounded diagnostics before repeating a build or test. Reuse matching evidence. Rerun only for a changed input, a specific hypothesis or a required fresh check. If the same failure persists, isolate the failing target or report the blocker instead of restarting the suite. Keep build, test, UI, runtime, device, signing and cloud outcomes separate and private.
