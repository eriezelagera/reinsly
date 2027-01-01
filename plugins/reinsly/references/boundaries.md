# Project and evidence boundaries

Read the active project's instructions and select the applicable workflow before exploring. Prefer its local skill for the task. Resolve settings with the bundled [launcher](../bin/reinsly) via `explain` when configured. For work spanning sessions or requiring a [checkpoint](checkpoints.md), reconcile it before continuing and update it at handoff or completion. User and project restrictions apply even without tooling.

Before recommending a change, verify current behavior. Separate facts from assumptions and risks. Prefer built-in options that meet the need. For custom work or new restrictions, explain the demonstrated gap or explicit requirement, the benefit and what users would lose. Resolve material trade-offs before implementing the affected work. If evidence is missing, identify the smallest useful check. Revisit advice when evidence changes.

## Engineering simplicity

Never over-engineer. Use the simplest approach that meets the request and existing safeguards. Omit every unnecessary change or step.

## Scope and evidence

Work in the repository that owns the requested behavior. Expand scope only for a stated requirement or a verified dependency. Preserve existing edits, user data, compatibility and offline safeguards. Check the requested outcome where it must work before claiming completion.

Choose the route by intent before the first lookup. Project policy controls. Where available, use Serena for symbols after confirming its project, MDQ for named Markdown sections and RTK for supported shell commands. Literal search and exact line inspection remain useful for their own purposes. If the preferred tool cannot answer, explain the gap briefly and use only an allowed fallback. Stop if a required route has no permitted alternative.

Bound output and reuse verified evidence. Index only when reuse justifies it. Sanitize first, isolate session and source, and verify against the original. Never substitute a different provider for private evidence.

Avoid repeated prompts and retry loops. Start a long task once and monitor it with a read-only check, deadline and terminal states. Diagnose stalled work before changing approach. Reconcile uncertain writes before any retry.

Prefer existing commands and scripts. Keep one-off checks simple. Before rewriting nontrivial inline code for a recurring task, extract it into one parameterized script in the approved tools location for the project or shared workflow. Keep credentials separate.

Give each run its own temporary directory. Use the project’s approved owner to reserve resources before creation, bind exact identities and track consumers. Keep reusable scripts, requested outputs, release and recovery evidence and existing edits. Separate protected outputs from scratch at creation.

Clean up on success, error or cancellation. Restore borrowed state only when authorized and unchanged by others. Remove only verified disposable resources after consumers finish. Preserve uncertain items. On resume inspect open obligations before proceeding. If a required runner is missing, stop before allocation. Validate completion independently and report unresolved counts, resource classes and the next safe action without private identifiers. A successful operation can still have blocked cleanup.

Use doctor on demand or after a recognized infrastructure failure. Stop the affected operation if a required route is unavailable. Keep author checks, independent review and live acceptance separate. Never treat past context as current authorization.
