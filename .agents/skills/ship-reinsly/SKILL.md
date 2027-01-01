---
name: ship-reinsly
description: Apply this repository's shipping rules before editing and before committing, pushing or preparing a PR. Skip discussion-only and planning requests.
---

# Ship Reinsly

Follow [the repository procedure](../../../docs/shipping.md). Keep approval records outside tracked files. Never write an owner pin, invent a receipt, bypass a hook or grant trust.

Inspect `python3 -IB scripts/shipping.py approval-mode` before starting. For `native-required`, follow the [Touch ID procedure](../../../docs/native-approvals.md). Show the exact scope, evidence and intended permissions in chat and run the confirmation command yourself. Only the companion can request the owner's fingerprint. Reuse verified decisions. Stop on denial, uncertainty or a missing verifier. Never switch to manual pins on failure. For `operator`, follow the existing private operator procedure.

For `automatic`, follow [protected evidence](../../../docs/shipping.md#protected-evidence). Skip quality sign-off and owner pins. Only the protected broker may deliver after separate action authorization. Verify its recorded outcome and the live refs. Keep all quality checks, independent reviews and separate delivery permissions. Stop if trusted evidence is unavailable. Use the prior gate for migrations.

1. Confirm scope, target branch, current remote base, existing edits and risk. Use the highest applicable level. Check the original clean preflight before edits. Stop on missing proof or changed direction.
2. Freeze the complete index, check the staged diff for sensitive content and apply the [GitHub Actions checks](../../../docs/shipping.md#github-actions) to changed workflows. Run the focused checks and use the shipping test command once per snapshot. Report installed-host observations separately.
3. Own reviewer coordination. Follow [the shared review contract](../../../plugins/reinsly/skills/prepare-delivery/SKILL.md#independent-review) once per required review. Reconcile earlier attempts and reuse verified evidence. Require authorized, isolated read-only review of the exact request. Escalate unresolved findings or unavailable isolation. Never run a second dispatcher.
4. Verify postflight and the requested delivery boundary. Check the exact subject and PR title. Reconcile actual Git state after every write, especially after interruption. Use the hooks and verify the remote head after an authorized push. Compare the saved PR title with the approved title. Stop at the authorized step.
