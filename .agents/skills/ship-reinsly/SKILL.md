---
name: ship-reinsly
description: Apply this repository's shipping rules before editing and before committing, pushing or preparing a PR. Skip discussion-only and planning requests.
---

# Ship Reinsly

Follow [the repository procedure](../../../docs/shipping.md). Keep approval records outside tracked files. Never write an owner pin, invent a receipt, bypass a hook or grant trust.

1. Confirm scope, target branch, current remote base, existing edits and risk. Use the highest applicable level. Check the original clean preflight before edits. Stop on missing proof or changed direction.
2. Freeze the complete index, check the staged diff for sensitive content and apply the [GitHub Actions checks](../../../docs/shipping.md#github-actions) to changed workflows. Run the focused checks and use the shipping test command once per snapshot. Report installed-host observations separately.
3. Own reviewer coordination. Follow [the shared review contract](../../../plugins/reinsly/skills/prepare-delivery/SKILL.md#independent-review) once per required review. Reconcile earlier attempts and reuse verified evidence. Require authorized, isolated read-only review of the exact request. Escalate unresolved findings or unavailable isolation. Never run a second dispatcher.
4. Verify postflight and the requested delivery boundary. Check the exact subject and PR title. Reconcile actual Git state after every write, especially after interruption. Use the hooks and verify the remote head after an authorized push. Compare the saved PR title with the approved title. Stop at the authorized step.
