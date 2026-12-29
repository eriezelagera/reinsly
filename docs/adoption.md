# Private adoption and rollback

Upgrade to 1.3 before adding new configuration keys. Compare effective policy, project vetoes and actual installed identities in a disposable environment first. Use advisory mode before requiring checks. Restore compatible project settings **before** downgrading to an earlier release. Earlier readers reject unknown keys.

Use the two packages together at one reviewed version, or core alone. The local catalog is `.agents/plugins/marketplace.json`. Read the [native packaging guidance](https://developers.openai.com/plugins/build/plugins) and [hook contracts](https://learn.chatgpt.com/docs/hooks) for the target surface. Hook availability and cache layout may vary.

1. Record current marketplace, effective plugin versions, local constraints, config and existing hook owners. Preserve the previous verified pair and project settings. Confirm permissions before changing anything.
2. Choose the [local probe](validation.md#offline) for the intended installation. The macOS core-only probe checks discovery and removal in a disposable offline profile. The paired probe also tests a synthetic upgrade, rollback and hook registration. Neither approves hook trust.
3. For approved adoption, register the reviewed marketplace root through native Codex controls. Select core, then Apple if needed. Check actual installed files, versions, skill visibility and hook source. Review changed scripts and trust in the host. Do not infer delivery from a listing. Retain project-level safeguards when hooks are missing.
4. Before Git distribution, independently confirm a populated authorized remote, object format and full resolved revision of the chosen ref. Compare installed identities with that source. Do not assume SHA-256 support from a successful clone or generic ref support. If unresolved, keep distribution local only.
5. Validate synthetic tasks and local policy with hooks disabled before enabling one approved capability at a time. Check a fresh session with reviewed hooks. Halt on privacy exposure, repeated guidance, lost safeguards, unavailable mandatory evidence or performance regression.
6. To roll back, suspend new routes, restore the previous native marketplace selection, plugin pair and compatible project settings. Review hook changes again. Check installed payload and smoke behavior in a fresh session. Preserve unrelated settings, source history and user data. If no prior version exists, return to the prior project-only baseline.

Keep independent project policy effective in every mode. Do not replace existing controls until observed behavior is equivalent. Consumer rollout, publication and licensing are distinct decisions.

For CLI sessions where the [offline probe](validation.md#offline) shows skill names alone, `codex --disable omit_skill_descriptions` can expose routing descriptions for that invocation. This adds prompt text for all visible skills. Omit the flag to return to the host default. The plugin leaves host settings unchanged.

For guidance before the first tool call, include the [bounded log](../AGENTS.md#bounded-log-analysis) and [workspace continuity](../AGENTS.md#workspace-continuity) rules in the consuming project's active instructions where equivalent guidance is missing. Point to the project's existing checkpoint or task file. Plugin installation leaves project instructions untouched. Verify each rule appears once in a fresh session with hooks off.
