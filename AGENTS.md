# Maintaining Reinsly

Keep the two plugin packages self-contained and versioned together. Use Python 3.11+ and the standard library only. Keep configuration declarative and project safeguards independent of plugins. Use synthetic fixtures. Never commit private paths, credentials, user data or session records.

Select checks by [change risk](README.md#verify-the-checkout). Separate fixture results from installed-host evidence. Do not grant trust, publish or edit consumer projects as part of routine checks.

Follow [Git naming](plugins/reinsly/references/git-naming.md) for new branches, commits and PR titles.

## Bounded log analysis

For logs, search the entire permitted range and return only counts and bounded matching excerpts (e.g. `rg -c` and `rg -n` piped to `head`). Never dump a whole log or infer absence from a sample.

## Workspace continuity

After a fork or workspace switch, read the current project's designated checkpoint or task file before replying, even in read-only mode. Report any access failure and never carry over prior approvals. For work spanning sessions, use the [checkpoint workflow](plugins/reinsly/references/checkpoints.md) with `.agents/local/<task>.md`.
