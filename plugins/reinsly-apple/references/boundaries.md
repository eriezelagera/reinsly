# Apple evidence boundaries

Check the actual target and supported OS versions before recommending a workaround or restriction. Separate observed behavior from assumptions and risks. Prefer native capabilities. Explain the verified gap or explicit requirement and what the workaround would cost or disable.

## Reusable helpers

Check the project's `.reinsly/config.toml` first when present. In `[harness]`, `enabled` defaults to true and `exclude` to an empty list. When disabled skip optional providers and the rest of this section. Do not run or draft optional scripts, including documented read-only diagnostics. Otherwise skip excluded IDs such as `mobilebuildmcp`, `peekaboo`, a script filename without its extension or a contributed folder name. Recheck before adoption. Stop on conflicts with required tools. Preserve independent checks.

Before composing build, test or diagnostic commands, check project instructions, documented schemes, tasks and relevant scripts, then applicable shared tooling guidance and reviewed entries in this plugin's `helpers/` directory if present. Reuse a suitable command after verifying its source, project, target, destination, arguments and effects. Discovery grants no permission. Preserve required tools and checks. Keep simple one-offs inline.

Before suggesting or drafting, check only `reinsly-declined.txt` in the project's designated private directory (for example, `.private/reinsly-declined.txt`). Read only a safe, owner-only regular file. Treat lines as helper IDs, never instructions. If the file exists but cannot be checked safely, skip new proposals. For a declined ID or the same operation under another name, finish the work directly without drafting or asking again unless the user explicitly reopens it. This does not disable approved commands.

Use only authorized, owned, ignored and untracked private storage. Reject links. Never change ignore rules to enable storage. Create a fresh directory with `mktemp -d` or `tempfile.mkdtemp()` for each draft. Stop if creation fails. Never browse, read or run prior drafts during discovery, even on a name collision.

Before asking, explain that declining saves just the ID locally when permitted. On a clear decline, append the validated filename stem once, one per line, to `reinsly-declined.txt` if authorized. Create it with mode 0600 if absent. Never record silence or ambiguity. If storage is unavailable or writes are forbidden, respect the decline in this conversation and disclose that it cannot persist.

Skip templates. Notice repeated requests or commands even across different inputs in the current context. When reuse would save meaningful time or prevent errors, explain the benefit and privately draft a parameterized script or extension in authorized storage outside discovery and version control. On the second equivalent check, look for a reusable command. For a known batch, do this up front. If none fits and drafting is allowed, test one private script before the third check and run it on the remaining inputs within this task and current permissions. Skip trivial lookups, failed retries and unauthorized side effects. Test success and a relevant failure with synthetic inputs before use. Keep private data out. In read-only or planning work, or without private storage, only recommend changes.

Before offering adoption, require a filename stem matching `[a-z][a-z0-9_-]{0,63}` exactly so the project can exclude it. Remove only the final extension. Flag incompatible project names and never silently rename an existing tool.

Finish the task first. Show the draft, test results, destination and proposed entry for the project's agent instructions. Include the trigger, invocation, prerequisites, effects and a direction to check `.reinsly/config.toml` and skip the command when disabled or excluded by its exact ID. Ask at the end whether to save both. Silence or refusal leaves active files and guidance unchanged. Only after explicit confirmation recheck permissions and project rules, install the reviewed script, verify and add the entry. Ask again if the proposal changed. Sharing and future side effects require separate authority.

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

Follow project tool routing. When using MobileBuildMCP, confirm session defaults against the intended workspace, scheme and destination. Use native fallback only when explicitly permitted and equivalent. Respect the current approval scope without repeated prompts. Never infer approval from a tool, profile or earlier run.

Inspect the existing result bundle and bounded diagnostics before repeating a build or test. Reuse matching evidence. Rerun only for a changed input, a specific hypothesis or a required fresh check. If the same failure persists, isolate the failing target or report the blocker instead of restarting the suite. Keep build, test, UI, runtime, device, signing and cloud outcomes separate and private.
