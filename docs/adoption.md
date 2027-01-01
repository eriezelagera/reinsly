# Private adoption and rollback

## Verify a marketplace update

For projects using both packages, run `reinsly verify-install` from the consumer root using installed Core’s [bin/reinsly](../plugins/reinsly/bin/reinsly) launcher. Use the launcher’s full path if it’s outside your shell’s search path. The command reads the Codex registration under `CODEX_HOME` (default `~/.codex`) and finds the Git marketplace snapshot or registered local Git checkout. It checks the first two comments in `.reinsly/config.toml` against the full revision and offline fingerprint, then compares both cached packages by version, file inventory, bytes and executable permissions. Verify active skills and hook ownership separately in a fresh session.

The report includes the verified revision and fingerprint. Verification rejects installed Python bytecode because the interpreter can load it even with bytecode writes disabled. A Git marketplace may have one untracked Codex installation receipt matching its source, configured ref and HEAD. Other working tree changes fail verification. If the host reports an absolute skill file path, pass `--skill-path /absolute/path/to/SKILL.md` to check it against the verified pair. A matching path cannot prove what an already running session loaded. Verify the actual skill read and first relevant action before claiming adoption.

After an authorized marketplace upgrade, append `--candidate FULL_REVISION` with the independently reviewed full commit ID to print proposed comments. Compare the fingerprint with the reviewed offline result. Save the two lines together after project approval and rerun without the flag. The command never installs, grants trust or writes pins.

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
