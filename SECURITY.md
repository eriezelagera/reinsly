# Security policy

## Report a vulnerability privately

[Open a private vulnerability report on GitHub](https://github.com/eriezelagera/reinsly/security/advisories/new) for Reinsly, Reinsly Apple or this repository’s tooling. Examples include a hook that exposes private project data or a check that accepts unauthorized changes.

Keep potential vulnerabilities out of public issues, pull requests and discussions. If you are unsure whether a problem is security sensitive, start with a private report.

Include what you can safely share.

- The affected component, version or commit and relevant host versions.
- The permissions, configuration and other conditions required to reproduce the issue.
- Minimal steps using synthetic data in a disposable checkout.
- The expected safeguard, observed behavior and potential impact.

Remove secrets, private paths, personal data and session records. Avoid testing against other people’s projects or live services. If a credential was exposed, revoke or rotate it without including it in your report.

## Scope and follow-up

Both plugins are in development. Identify the revision you tested so maintainers can check whether the current main branch is affected. There is no published backport schedule.

Use the private report to discuss reproduction, fixes and disclosure timing with maintainers. For ordinary bugs with no security impact, use the [public issue forms](https://github.com/eriezelagera/reinsly/issues/new/choose).
