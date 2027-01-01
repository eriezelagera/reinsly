# Maintaining Reinsly

Keep the two plugin packages self-contained and versioned together. Use Python 3.11+ and the standard library only. Keep configuration declarative and project safeguards independent of plugins. Use synthetic fixtures. Never commit private paths, credentials, user data or session records.

Select checks by [change risk](README.md#verify-the-checkout). Separate fixture results from installed-host evidence. Do not grant trust, publish or edit consumer projects as part of routine checks.

Follow [Git naming](plugins/reinsly/references/git-naming.md) for new branches, commits and PR titles.

## Recommendations

Before exploring, check which project workflow applies. For symbol navigation, verify Serena's project first. Use MDQ for named Markdown sections and RTK for supported shell commands. If a preferred route cannot answer the question, use an allowed fallback and explain the gap briefly.

Check existing behavior first. Separate facts from assumptions and risks. Prefer built-in options. Explain what justifies any added complexity or restriction and what users would lose. Resolve material trade-offs during planning before implementing the affected work.

## Bounded log analysis

For logs, search the entire permitted range and return only counts and bounded matching excerpts (e.g. `rg -c` and `rg -n` piped to `head`). Never dump a whole log or infer absence from a sample.

## Workspace continuity

After a fork or workspace switch, read the current project's designated checkpoint or task file before replying, even in read-only mode. Report any access failure and never carry over prior approvals. For work spanning sessions, use the [checkpoint workflow](plugins/reinsly/references/checkpoints.md) with `.agents/local/<task>.md`.

## Repository shipping

Use the [enrolled approval mode](docs/native-approvals.md) when required by the protected host policy. A chat reply alone cannot authenticate an owner receipt. Keep enrollment, recovery and trust changes under separate human control.

For GitHub Actions, silently verify and use each external action’s latest stable major tag when creating, editing or reviewing workflows. Follow the [workflow checks](docs/shipping.md#github-actions). Surface blockers and compatibility decisions only.

Use [ship-reinsly](.agents/skills/ship-reinsly/SKILL.md) and the [shipping procedure](docs/shipping.md) before implementation and delivery. Start from a clean, named working branch and obtain verified preflight before edits. Classify mixed changes at the highest applicable risk. Never backfill review or authorization.

Require independent review of every final candidate, plus design review for very high risk. Keep the local checks effective without installed plugins. Never write owner approvals on behalf of a reviewer or operator. Block delivery on missing evidence, private commit emails, failed checks or unexpected drift. Use a PR for integration. Direct pushes to main are forbidden. Commit, push, PR, merge and publication each require explicit authority for that action.

Select the approval route with `python3 -IB scripts/shipping.py approval-mode`. Keep the prior gate for migrations. Disabling human approval preserves every required check and independent review. In automatic mode use only the [protected broker](docs/protected-verifier.md) for delivery. Never activate a verifier from fixture results or switch routes on failure.
