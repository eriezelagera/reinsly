# Persisted helpers

## Find and reuse

Check `[harness]` in the project's `.reinsly/config.toml` first. When disabled, skip optional helpers and drafting. Skip excluded IDs even if older guidance recommends them. For example, `inspect_batch` excludes `scripts/inspect_batch.py`. Recheck before adoption.

Search by operation before building a pipeline. Check the active project's agent instructions and relevant README section, task runner or scripts directory. Then check documented personal commands and reviewed entries in the owning plugin's `helpers/` directory if present. Skip private drafts, contribution templates and unreviewed submissions. Follow project precedence. Limit lookup to plausible matches and reuse findings until the project, tool or task changes.

Check the documented purpose, working directory, dependencies, arguments and side effects. Inspect unfamiliar code before executing it, including for help. A globally installed command can still depend on one repository. If a match is unsafe, stale or inapplicable, explain the gap and use an allowed alternative. Stop if a mandatory route is unavailable.

## Notice repetition during ordinary work

Compare the purpose, steps and expected result of requests and commands already visible in this task. The same comparison with different filenames can be recurring work. An explicit weekly task also counts. Retries after a failure and trivial lookups alone do not. Never mine session history or store prompts to infer repetition.

Before proposing automation, apply the [private storage rules](boundaries.md#reusable-helpers). Check the designated private directory's `reinsly-declined.txt` without listing drafts. If an ID such as `check_sync` covers this operation, use direct checks and skip the proposal. Different inputs or a different filename do not reopen a decline. A user can remove the ID to resume suggestions.

When automation would meaningfully reduce work, output or errors, briefly explain the benefit and proposed destination. Continue the task without waiting for a request to save a script. In planning or read-only work, only recommend changes.

On the second equivalent operation, check for an approved match. For a known batch, start immediately. If none fits and drafting is allowed, test one parameterized script before the third run. For example, pass each launch or relaunch snapshot to the same state check.

## Draft privately

Before drafting or offering adoption, check the proposed filename. Its stem (remove only the final extension) must match `[a-z][a-z0-9_-]{0,63}` exactly so the project can exclude it. For a new script prefer `check_build.py` over `checkBuild.py` or `check.build.py`. Never silently rename an existing tool. If the project requires an incompatible name, flag the conflict and do not offer adoption under that name.

Use authorized private storage outside active tools and discovery paths. Create a new, private directory atomically for each draft, for example with `mktemp -d .private/helper.XXXXXXXX` under an approved private root. Use only the returned path. Never fall back to a pre-existing directory or run a script after a failed write. Keep the draft available for review, separate from disposable scratch. If no suitable location is allowed, recommend the helper instead. Never edit a live helper to stage an extension. Draft a patch or a separate copy.

Give the helper one job. Prefer the project's conventions and Python 3.11+ standard library for orchestration. Accept varying inputs as arguments, keep credentials and private data out of code and documentation, bound output and signal failures with a meaningful exit status. Provide usage help where useful. Preserve required checks and permissions on every run.

Test the draft's intended invocation and a likely failure with synthetic inputs. Isolate effects and check existing callers for extensions. After tests pass, run that same private draft on remaining authorized inputs in this task. Do not automate side effects without permission. This grants no reuse in another task. Leave project tooling, instructions and shared directories untouched by the proposal.

## Ask at the end

Report the requested result first. Show the reviewable draft or diff, test outcomes, effects, proposed destination and exact guidance entry. Keep enough evidence to compare the reviewed bytes later, such as a file digest. Include the settings check and specific helper ID in the entry itself so it works even without a skill.

> For warehouse import failures, first check `[harness]` in `.reinsly/config.toml` if present. Skip this command if `enabled=false` or `exclude` contains `inspect_batch`. Otherwise run `python3 scripts/inspect_batch.py FILE` from the repository root. Requires Python 3.11+. Reads the CSV and reports invalid rows without modifying files.

Explain where a decline will be remembered. End with one question such as “Save this draft as `scripts/inspect_batch.py` and add the entry above to this repository's `AGENTS.md` for future sessions?”

Silence, an ambiguous response or a decline leaves the draft inactive. Only on an explicit decline, record the proposed ID under the private storage rules above. Verify the file is ignored, untracked, owner-only and regular before appending. Create it privately if absent. Never store prompts, paths or explanations, change ignore rules or edit active guidance on decline. Do not offer it again unless the user reopens it. Respect private retention and cleanup rules.

## Adopt after explicit confirmation

Verify the same repository, reviewed contents, destination and entry. Never install changed bytes under an earlier confirmation. If the exact proposal cannot be verified, stop and ask for fresh review of a tested replacement. Honor the project's checks and write permissions. Preserve unrelated edits and never overwrite a conflicting file.

Install the confirmed script or patch in project tooling, verify its final invocation and add the entry once to the project's agent instructions or an existing guide they reference. If a step fails, report partial changes and restore only your own safe, reversible edits. Never advertise a broken command. In a fresh session, use the entry to find the command by intent and recheck applicability and authority before execution.

Approval applies only to the proposed repository changes. Personal installation, community contributions, Git delivery and future side effects remain separate decisions.
