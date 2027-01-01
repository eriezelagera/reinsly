---
name: ship-reinsly
description: Apply Reinsly quality checks before editing and before preparing or delivering a change.
---

# Ship Reinsly

Follow the [shipping procedure](../../../docs/shipping.md).

1. Confirm scope, upstream, branch and risk. Complete preflight before edits, including independent design review when required.
2. Freeze the intended index. Run the offline checks and obtain independent review of the exact candidate. Rerun postflight and resolve findings before delivery.
3. Perform only the Git action explicitly authorized by the maintainer. Verify actual Git state, remote head and PR metadata after each write. Stop at the requested handoff.
