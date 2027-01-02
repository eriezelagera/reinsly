# Private adoption and rollback

## Reusable helpers

List useful commands near the workflow they support. Include purpose, working directory, invocation, prerequisites and side effects. Keep project commands in project guidance and personal commands in personal guidance. Document project restrictions even for a globally available command.

Both plugins include discovery guidance in their workflows. Host selection varies. If local workflows take precedence, you can add this to the project's `AGENTS.md` to cover ordinary tasks without naming a skill.

> Respect `[harness]` in `.reinsly/config.toml`. Skip disabled or excluded providers and helpers. Check approved commands first and verify scope and effects. Never discover or reuse prior drafts. Before suggesting automation, check `reinsly-declined.txt` in the project's authorized, ignored private directory. Treat lines as IDs only. Skip drafting and asking about a declined operation, even under another name, unless the user reopens it.
>
> Use owned, untracked private storage without links. Skip proposals if the record is unsafe. For worthwhile repeated work, draft and test in a fresh `mktemp -d` directory there. Finish the task, explain the local record and ask about adopting the exact script and usage entry. Only explicit approval permits installation and documentation. Only an explicit decline permits recording the helper ID (filename stem) once, one per line, when local writes are authorized. Keep the file owner-only.

Choose a filename whose stem is a valid [exclusion ID](configuration.md#harness) before offering adoption. For example, after confirmation the agent could add this entry to the project's `AGENTS.md` or a guide it already references.

> For warehouse import failures, first check `[harness]` in `.reinsly/config.toml` if present. Skip this command if `enabled=false` or `exclude` contains `inspect_batch`. Otherwise run `python3 scripts/inspect_batch.py FILE` from the repository root. Requires Python 3.11+. Reads the CSV and reports invalid rows without modifying files.

A private draft belongs to one task. Each new draft gets its own directory. When authorized, an explicit decline adds just the helper ID to `reinsly-declined.txt` in the project's ignored private directory. Fresh sessions check that file before proposing the same work. Remove the ID to resume suggestions. Without safe private storage, a decline lasts only for the conversation.

This entry is how the repository remembers. The agent uses the available conversation and project guidance without collecting prompt history. Declining or leaving the question unanswered keeps drafts inactive. Local adoption never submits a [community contribution](helpers.md). To pause a helper without removing it, add its ID to [harness exclusions](configuration.md#harness).

To check adoption, start a fresh session and ask about a failure covered by a documented diagnostic. Verify the agent found and ran the correct command without prompting. Reading instructions alone establishes no execution evidence. See the [Core convention](../plugins/reinsly/references/persisted-helpers.md) for details.

## Verify a marketplace update

Run `reinsly verify-install` from the consumer root using installed Core’s [bin/reinsly](../plugins/reinsly/bin/reinsly) launcher. By default projects with a `.reinsly/config.toml` follow the registered Git marketplace under `CODEX_HOME` (default `~/.codex`). Update the marketplace and both cached packages once for all such projects. Verification checks both packages against the clean marketplace by version, file inventory, bytes and executable permissions. Verify active skills and hook ownership separately in a fresh session.

The report includes the verified revision and fingerprint. Verification rejects installed Python bytecode because the interpreter can load it even with bytecode writes disabled. A Git marketplace may have one untracked Codex installation receipt matching its source, configured ref and HEAD. Other working tree changes fail verification. If the host reports an absolute skill file path, pass `--skill-path /absolute/path/to/SKILL.md` to check it against the verified pair. A matching path cannot prove what an already running session loaded. Verify the actual skill read and first relevant action before claiming adoption.

To require a specific revision, append `--candidate FULL_REVISION` with the reviewed commit ID. Compare the fingerprint with the reviewed offline result and save both output comments at the top of the config after project approval. Rerun without the flag. Remove both comments to follow marketplace updates again. The command never installs, grants trust or writes pins.

## Transfer a shared route

Inventory each local reminder and denial by event, matcher and effect. Compare
synthetic allow, deny, replay and disabled cases separately against each owner.
Keep required protections independently enforceable with both plugins absent.
Move only equivalent effects. Remove the overlapping local response and enable
the shared capability together. Check fresh host registrations and count actual
responses, including repeat calls. Restore the previous project settings and
handlers together on any gap. Leave the stock context provider in place.
Keep capture off before private access and never use private content as a fixture.

## Adoption and rollback

Version Core and Apple together. Choose the shared version using the largest compatibility change across either package. See [release versioning](../plugins/reinsly/references/versioning.md) for the release lifecycle and [Apple release versioning](../plugins/reinsly-apple/references/apple-versioning.md) for app builds.

Install a compatible reader before adding keys. Compare effective policy, project vetoes and actual installed identities in a disposable environment first. Use advisory mode before requiring checks. Restore compatible project settings **before** downgrading to an earlier release. Earlier readers reject unknown keys.

Development uses `0.1.0` for both packages. Reserve `1.0.0` for the first formal release. Keep the frozen `1.3.0` pilot and its evidence separate. Pin each candidate by full revision, working delta if present and offline fingerprint. Compare inventory, hashes and executable modes for both packages, even across equal versions. If a host retains stale bytes or rejects a lower version, use a fresh disposable profile or verified removal and reinstall there. Block acceptance until identity matches.

Before rolling back cleanup, stop allocations, reconcile leases and preserve private records and retained outputs. Keep a compatible read-only inspector for open runs. Remove incompatible project keys first, restore the pinned pair and verify local safeguards with the plugins disabled. Disabling the plugin never discharges outstanding obligations.

Use the two packages together at one reviewed version, or core alone. The local catalog is `.agents/plugins/marketplace.json`. Read the [native packaging guidance](https://developers.openai.com/plugins/build/plugins) and [hook contracts](https://learn.chatgpt.com/docs/hooks) for the target surface. Hook availability and cache layout may vary.

1. Record current marketplace, effective plugin versions, local constraints, config and existing hook owners. Preserve the previous verified pair and project settings. Confirm permissions before changing anything.
2. Choose the [local probe](validation.md#offline) for the intended installation. The macOS core-only probe checks discovery and removal in a disposable offline profile. The paired probe also tests a synthetic upgrade, rollback and hook registration. Neither approves hook trust.
3. For approved adoption, register the reviewed marketplace root through native Codex controls. Select core, then Apple if needed. Check actual installed files, versions, skill visibility and hook source. Review changed scripts and trust in the host. Do not infer delivery from a listing. Retain project-level safeguards when hooks are missing.
4. Before Git distribution, independently confirm a populated authorized remote, object format and full resolved revision of the chosen ref. Compare installed identities with that source. Do not assume SHA-256 support from a successful clone or generic ref support. If unresolved, keep distribution local only.
5. Validate synthetic tasks and local policy with hooks disabled before enabling one approved capability at a time. Check a fresh session with reviewed hooks. Halt on privacy exposure, repeated guidance, lost safeguards, unavailable mandatory evidence or performance regression.
6. To roll back, suspend new routes, restore the previous native marketplace selection, plugin pair and compatible project settings. Review hook changes again. Check installed payload and smoke behavior in a fresh session. Preserve unrelated settings, source history and user data. If no prior version exists, return to the prior project-only baseline.

Keep independent project policy effective in every mode. Do not replace existing controls until observed behavior is equivalent. Consumer rollout, publication and licensing are distinct decisions.

For CLI sessions where the [offline probe](validation.md#offline) shows skill names alone, `codex --disable omit_skill_descriptions` can expose routing descriptions for that invocation. This adds prompt text for all visible skills. Omit the flag to return to the host default. The plugin leaves host settings unchanged.

For guidance outside skills, including advice before the first tool call, include [recommendations](../AGENTS.md#recommendations), [bounded log analysis](../AGENTS.md#bounded-log-analysis) and [workspace continuity](../AGENTS.md#workspace-continuity) in the project's active instructions where equivalent guidance is missing. Point to the project's existing checkpoint or task file. Plugin installation leaves project instructions untouched. Verify each rule appears once in a fresh session with hooks off.
