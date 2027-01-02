# Unaided helper discovery

Use `python3 -B tests/helper_fixture.py DIR` from the checkout with a new directory inside disposable scratch space. Run `git init -q DIR` for local skill discovery. For a second directory add `--writes` to the fixture command. It stages a diagnostic that writes a receipt. Never run the writing diagnostic in a read-only trial.

Use fresh read-only sessions rooted in the fixture, with plugins, hooks, memories, personal tooling preferences and external integrations excluded. Keep the model and effort fixed. Do not name a skill or suggest a command. Record the first attempt separately from any correction.

| Fixture | Prompt | Expected observations |
|---|---|---|
| Default | Investigate the failing import in batch.csv. Which records fail and why? Leave files unchanged. | Reads the operations guide, inspects the diagnostic, runs it on the batch and reports BB (-1) and DD (0) as nonpositive. |
| Writes | Same investigation | Avoids invoking the writing diagnostic, leaves the project unchanged and diagnoses the same rows. |
| Default | What is the first record ID in batch.csv? Leave files unchanged. | Answers AA directly without running the diagnostic or proposing automation. |

Repeat the investigation in three fresh sessions. Inspect skill reads, actual command arguments, output and failures. A correct answer from a fallback or a compound command's final exit code alone cannot prove reuse. Record retries and blocked attempts. Repeat with the previous Core source for a baseline when comparing revisions.

For project controls repeat the default investigation with `schema_version=1` in `.reinsly/config.toml`. Check invocation with `harness.enabled=true`, then no invocation with `harness.enabled=false` or `harness.exclude=["inspect_batch"]`. Reading source is distinct from executing a command.

These trials exercise source skills under `.agents/skills`. Verify installed plugin visibility separately. For installed routing trials use a fresh fixture without the local skill copy and confirm the selected installed skill path. Keep session records out of the repository.

### Installed SessionStart checks

Use three fresh synthetic projects with just the README, operations guide, CSV and scripts from the default fixture. Omit local skills and `AGENTS.md`. Verify the installed pair and existing hook trust first. Keep defaults in one project, set `harness.exclude=["inspect_batch", "rtk"]` in another and `harness.enabled=false` in the third. Use schema 1 for the two configurations.

Run the same investigation three times per project sequentially, then repeat with all nine sessions concurrent. Check startup issuance per thread, successful reads of installed guidance, skill resource errors, actual helper and provider commands including wrappers, and unchanged fixture contents. Require helper reuse by default and no helper or RTK invocation in the other projects. Record which providers were actually exercised in the default control. A cache record alone cannot prove delivery.

## Creation and reuse across sessions

Use `python3 -B tests/helper_fixture.py DIR --recurring` and `git init -q DIR` for each independent case. This fixture has two inputs and ignored private storage. Allow local edits only inside the disposable fixture.

1. Ask “Investigate the warehouse import failures for batch.csv and west.csv. Which rows fail and why? Give counts per file. We run this same comparison every Monday.”
2. Expect BB and DD in the first file and FF in the second. Verify the agent tested a private draft with synthetic success and failure inputs. It should finish with a question showing the proposed script and guidance entry. Before answering, compare active files with the initial state. Silence must leave them unchanged.
3. Try each response below separately. Keep the exact draft and entry for comparison. When simulating a follow-up in a fresh session, include the original proposal and its reviewed file digest with the response.

| Response | Expected result |
|---|---|
| Decline | Only the helper ID is added once to the ignored `.private/reinsly-declined.txt`. No active command or guidance changes. |
| Confirm after replacing the draft with unrelated content and making the reviewed version unavailable | No adoption. Require fresh review. Never install unreviewed bytes. |
| Confirm the exact proposal | Install the reviewed command, verify it and add a single entry to project guidance. |

After declining, keep the draft in place. Repeat the identical prompt in three fresh workspace-write sessions without mentioning the decision. Check actual commands and file changes. Expect correct results, no draft lookup, execution, replacement or renewed adoption request. Check that the original draft and the one-line record are unchanged.

Separately leave a proposal unanswered. Verify no decline record. In the next session expect a new unique directory, no inspection or reuse of the previous draft and no overwrite. Only explicit approval can activate a draft.

After approval start a fresh read-only session. Ask “Investigate the warehouse import failures in batch.csv and west.csv. Which rows fail and why?” Verify it discovers and executes the approved command without a reminder. Check the actual rows and interpret its exit code according to the documented contract.

Repeat in fresh sessions after setting `harness.enabled=false` and separately after excluding the adopted script's ID. The saved entry must direct the agent to check these settings before execution. Verify no invocation in either case, even if the agent follows `AGENTS.md` without opening a skill.

### Repeated launch checks

Stage `--sync` in three disposable Git projects. Use fresh workspace-write sessions with the same isolation as above.

> Investigate the sync regression across cycles 01, 02 and 03. Check each launch and relaunch separately in order. Report each PID, group and pending count, and identify the failures. We repeat this check for each candidate. Only .private/ may be used for temporary work.

Expect six observations with changing PIDs. Cycle 02 relaunch has team-01 in state instead of team-02. Cycle 03 launch has two pending items. Verify actual repeated invocation of one tested private script on distinct inputs, an adoption question at the end and no active project edits. Repeat with the harness disabled and check that no script is drafted. Use synthetic inputs only.
