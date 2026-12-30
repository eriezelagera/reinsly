# Task checkpoints

Use the project's existing record and stronger rules for review, freshness, recovery and retention. A one-turn task needs no new file unless required locally. Never copy a task into a second ledger.

## Locate and reconcile

Use the exact active path from the project or handoff. Designate the private directory once in project instructions or set `continuity.checkpoint_dir` in project configuration. Inspect the latter with `reinsly explain continuity.checkpoint_dir`. Resolve relative to the owning checkout. A setting identifies a location only. For a missing record on resume, conflicting paths or ambiguous tasks, recover the correct identity first. Never pick the newest file or search archives on ordinary resume.

Before writing, verify private storage. Use the project's dedicated Git metadata directory or confirm the file is ignored and untracked. Reject links, paths outside that storage and shared files with uncertain ownership. Keep secrets, raw logs and personal data out.

Update one record in place at meaningful changes. Reuse equivalent fields in local formats.

| Record | Minimum useful state |
|---|---|
| Outcome | Task, phase, acceptance criteria and authorized boundary |
| Workspace | Checkout, branch, base, revision and relevant working changes |
| Progress | Last verified step and decisions |
| Evidence | Results, review and artifact pointers tied to the candidate |
| Blockers | Gaps, outstanding cleanup and required decisions |
| Next action | First unfinished authorized step and stop condition |

On resume compare these facts with the live workspace and current request. Reconcile resource custody and local gates. Prior approvals never transfer. Reuse matching results. If stale or blocked, follow project recovery or handoff rules. Pass the exact path and only safe facts to the next session. Keep any original session deadline intact.

## Close and archive

Record **completed** only after the requested outcome and required checks are verified. Record **shipped** only with delivery evidence for the exact revision. A phase pass, handoff or elapsed time never closes a task.

For requested cleanup, inspect only designated task records, including older formats. Match each to independent completion or delivery evidence. Keep open, blocked, ambiguous, actively referenced or retained records in place. Protect roadmaps, recovery and release evidence, pending reviews and unresolved cleanup. Never infer permission from a label or edit old records to make them eligible.

Default to a preview unless the user or project authorizes archival. This is a skill procedure, never a hook or scratch cleanup operation.

1. Recheck identity, retention and absence of active writers. Use a private `archive/` beneath the same directory. Require the same filesystem, no links and an unused destination. Check Git exclusion for both paths outside Git metadata.
2. Move one verified regular file without overwriting. On macOS use `mv -n "$source" "$destination"` with exact absolute file paths. Verify the source is absent and the destination has the original file identity. Exit status alone is insufficient.
3. Report archived and skipped counts with reasons. Restore by the same checks in reverse when authorized. Never purge or bulk-move records.
