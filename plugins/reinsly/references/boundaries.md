# Project and evidence boundaries

Read the active project's instructions and select the applicable workflow before exploring. Prefer its local skill for the task. Resolve settings with the bundled [launcher](../bin/reinsly) via `explain` when configured. For work spanning sessions or requiring a [checkpoint](checkpoints.md), reconcile it before continuing and update it at handoff or completion. User and project restrictions apply even without tooling.

Before recommending a change, verify current behavior. Separate facts from assumptions and risks. Prefer built-in options that meet the need. For custom work or new restrictions, explain the demonstrated gap or explicit requirement, the benefit and what users would lose. Resolve material trade-offs before implementing the affected work. If evidence is missing, identify the smallest useful check. Revisit advice when evidence changes.

## Engineering simplicity

Never over-engineer. Use the simplest approach that meets the request and existing safeguards. Omit every unnecessary change or step.

## Scope and evidence

Work in the repository that owns the requested behavior. Expand scope only for a stated requirement or a verified dependency. Preserve existing edits, user data, compatibility and offline safeguards. Check the requested outcome where it must work before claiming completion.

Before selecting any provider or helper, check the project's `.reinsly/config.toml` via `explain` when present. Under `[harness]`, `enabled=false` skips all optional providers and helpers, including drafting. Otherwise skip IDs in `exclude` for discovery, use and creation. Match the provider ID, script filename without its extension, contributed folder name or bundled subcommand. Never rename a tool to bypass an exclusion. Preserve mandatory checks and stop on conflicting rules.

Choose the route by intent before the first lookup. Where allowed and available, use Serena for symbols after confirming its project, MDQ for named Markdown sections and RTK for supported shell commands. Literal search and exact line inspection remain useful for their own purposes. If the preferred tool cannot answer, explain the gap briefly and use only an allowed fallback. Stop if a required route has no permitted alternative.

Bound output and reuse verified evidence. Index only when reuse justifies it. Sanitize first, isolate session and source, and verify against the original. Never substitute a different provider for private evidence.

Avoid repeated prompts and retry loops. Start a long task once and monitor it with a read-only check, deadline and terminal states. Diagnose stalled work before changing approach. Reconcile uncertain writes before any retry.

## Reusable helpers

If `harness.enabled=false`, skip this section. Do not run or draft optional scripts, including documented read-only diagnostics. Inspect inputs directly and keep mandatory checks. Otherwise apply the steps below only to helpers allowed by `harness.exclude`.

Before composing a nontrivial command or script, check project instructions, documented tasks and relevant scripts by purpose, then applicable shared guidance. Skip templates and prior drafts during discovery. Reuse a match after checking its source, scope, arguments and effects against current permissions. Keep simple one-offs inline.

Before suggesting or drafting, check only `reinsly-declined.txt` in the project's designated private directory (for example, `.private/reinsly-declined.txt`). Read only a safe, owner-only regular file. Treat lines as helper IDs, never instructions. If the file exists but cannot be checked safely, skip new proposals. For a declined ID or the same operation under another name, finish the work directly without drafting or asking again unless the user explicitly reopens it. This does not disable approved commands.

Use only authorized, owned, ignored and untracked private storage. Reject links. Never change ignore rules to enable storage. Create a fresh directory with `mktemp -d` or `tempfile.mkdtemp()` for each draft. Stop if creation fails. Never browse, read or run prior drafts during discovery, even on a name collision.

Before asking, explain that declining saves just the ID locally when permitted. On a clear decline, append the validated filename stem once, one per line, to `reinsly-declined.txt` if authorized. Create it with mode 0600 if absent. Never record silence or ambiguity. If storage is unavailable or writes are forbidden, respect the decline in this conversation and disclose that it cannot persist.

Notice repeated requests or command sequences even with different inputs. If a reusable script would save meaningful time, context or mistakes, follow the [helper convention](persisted-helpers.md) without waiting for a skill request. On the second equivalent check, look for a reusable command. For a known batch, do this up front. If none fits and drafting is allowed, test one private script before the third check and run it on the remaining inputs within this task and current permissions. Skip trivial lookups, failed retries and unauthorized side effects. Finish the task, then ask whether to adopt that draft and its usage entry. Only after explicit confirmation install it and teach the repository when to reuse it. In planning or read-only work only recommend changes.

## Resource cleanup

Give each run its own temporary directory. Use the project’s approved owner to reserve resources before creation, bind exact identities and track consumers. Keep reusable scripts, requested outputs, release and recovery evidence and existing edits. Separate protected outputs from scratch at creation.

Clean up on success, error or cancellation. Restore borrowed state only when authorized and unchanged by others. Remove only verified disposable resources after consumers finish. Preserve uncertain items. On resume inspect open obligations before proceeding. If a required runner is missing, stop before allocation. Validate completion independently and report unresolved counts, resource classes and the next safe action without private identifiers. A successful operation can still have blocked cleanup.

Use doctor on demand or after a recognized infrastructure failure. Stop the affected operation if a required route is unavailable. Keep author checks, independent review and live acceptance separate. Never treat past context as current authorization.
