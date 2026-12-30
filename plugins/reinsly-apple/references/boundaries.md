# Apple evidence boundaries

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

Apply the active project’s instructions. Confirm the workspace and session defaults before using MobileBuildMCP. Choose a native fallback only where explicitly permitted and equivalent evidence can be obtained. Never infer approval from a tool, profile or earlier run. Preserve platform, build, test, UI, runtime, device, signing and cloud outcomes independently. Do not expose user data or account identifiers.
