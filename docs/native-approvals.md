# Touch ID for repository shipping

This optional macOS companion applies only to the Reinsly checkout an administrator enrolls. Neither plugin installs it. A fresh checkout uses the [private operator procedure](shipping.md#private-operator-records). Keep that procedure for this migration. The companion requires separate installation and hardware acceptance before use.

## What the owner sees

The agent summarizes the candidate and evidence in chat. The owner checks the original records and reviews a native window showing the exact action, checkout, origin, branch, base, policy, checks and evidence identifiers. Review the entire window, including the prospective commit and old branch revision for a push. Cancel if anything differs. Touch ID signs the decision in the companion. A chat reply or a successful tool call cannot substitute for that signature.

Expect one confirmation before edits and one for final review with the requested delivery actions. The owner can decline. Request only permissions the owner explicitly authorized. Review alone cannot authorize a commit. A commit cannot authorize a push. Approval is limited to a single candidate per fresh branch and scope. Changing scope, requested actions or evidence requires a fresh review under the [recovery rules](shipping.md#recovery-and-rollout).

## Agent procedure

Run all commands from the enrolled checkout. Use the original gate and preserve all original evidence during a migration. Never copy legacy pins to an enrolled host.

1. Check `python3 -IB scripts/shipping.py approval-mode`. Continue here only for `native-required`. This identifies a protected checkout record. It does not prove a working key. A missing or invalid verifier blocks work.
2. Start on a fresh named branch. Run the usual preflight to produce the request. If required, arrange one isolated design review. Save the exact independent report as `SCOPE-design.md` in the private shipping folder. Show the evidence and planned changes in chat. Rerun preflight with `--confirm` to open the companion. Verify the pass before edits.
3. Follow [candidate verification](shipping.md#verify-the-candidate), including the offline gate. Run postflight with the proposed subject and requested permissions. The default grants review only. For a commit add `--through commit`. For a push use `--through push --expected-old OID` with the verified remote parent, or 64 zeroes for a confirmed absent branch. Resolve the exact remote ref first. Never interpret a failed lookup as absence.
4. Use the resulting request ID, frozen tree, diff, original checks, limitations and [independent review contract](validation.md#independent-review-before-shipping). Save the report as `SCOPE-postflight.md`. Both report types must include PASS, the complete base or staged tree respectively, and one reviewer-supplied line of the form `Reinsly-Review: REQUEST_ID AUTHOR_ID REVIEWER_ID PROVENANCE_ID`. Check identities, isolation, eligibility, provenance and findings separately. The gate binds the report bytes but cannot authenticate a reviewer from text alone. A reviewer helper requiring legacy pins is incompatible. Use the authorized isolated reviewer route and never invent those pins.
5. Summarize the actual evidence and permissions in chat. Repeat the identical postflight command with `--confirm`. The owner verifies each required check and reviewer attestation in the native window. Re-running without that flag only verifies. A request with the same signed inputs reuses the decision without a prompt.
6. For authorized delivery run `python3 -IB scripts/native_delivery.py REQUEST_ID`. The argument is the postflight request digest, never a receipt or secret. Use a clean Git environment. The runner uses the repository hooks for delivery and stops for an unrelated hook owner. It cannot open or merge PRs, tag, publish, force push or delete refs.

A push covers **only** the named branch transition. The main revision is the reviewed local baseline. A remote main condition cannot be enforced atomically by this single-ref operation. If main must remain fixed on the server, do not request a push. The pre-push hook compares the signed old and new IDs to Git's advertised transaction. Git enforces the old value when updating the remote ref. Only creation or a fast-forward from the approved parent is supported. GitHub's [create PR operation](https://docs.github.com/en/rest/pulls/pulls#create-a-pull-request) takes branch names without an atomic expected pair of commit IDs. Automated PR creation remains unavailable in this mode.

## Trust and administration

The installed [companion](../tools/ReinslyApproval/Companion.swift) runs in the owner's login session. Only an independently administered installation can activate it. Use a dedicated signing identity and unique app identifier with the data protection Keychain, hardened runtime and no shared access groups, debugging or library injection entitlements. An agent with the signing credentials or access to another build sharing that identity would violate this boundary. The host administrator must independently restrict that access and verify the signed executable, entitlements, provisioning and hash. Refuse activation if this isolation is unavailable.

The trust assumption is an unshared macOS account and exclusively owner-enrolled fingers. Touch ID cannot identify which enrolled finger was used. The administrator must authenticate the owner independently, verify the account and device with them, and record the exclusive enrollment attestation outside agent control. A shared account, uncertain ownership or untrusted host blocks activation. Do not grant trust to a build from a working tree.

The [decision format](../tools/ReinslyApproval/Decision.swift) uses versioned, sorted, printable single-line fields, a random challenge, an epoch-specific scope and phase, and the issue time. A Secure Enclave signing operation requires the current biometric set. The public key fingerprint must match the installed profile. The companion checks the signature, challenge, biometric state and 24-hour lifetime each time. The private Keychain stores the wrapped key, decisions and insert-only consumption records. Checkout indexes only locate the request. A prepared commit or pre-push consumes its slot once, even if Git later fails.

Local hooks and scripts can be bypassed by someone able to replace Git, run unrestricted commands or use independent credentials. Protect server rules and credentials separately. Enrollment is scoped to one canonical checkout path. Moving, cloning or using a linked worktree does not transfer trust. Never switch checkouts to avoid a required gate. A machine-wide enforcement requirement needs independent host and server controls.

## Controlled rollout

1. First run the legacy gate from an approved baseline. In a disposable checkout run `python3 -B -m unittest discover -s tests -p 'test_approvals.py'` and repeat for `test_shipping.py`. Compare legacy and simulated native decisions with the same scope and negative cases. These trials create no production key and cannot attest host readiness.
2. Build the reviewed sources with Swift 6 on a macOS 15 or later host with Touch ID and Secure Enclave. Compile only `Decision.swift` and `Companion.swift` together. The tests directory is excluded. Have an independent administrator sign and validate the hardened binary. Do not let an authoring process install or sign it.
3. For a separately authorized hardware trial, use an isolated checkout with no production write credentials. The administrator maintains the real directory `/Library/ReinslyApproval`, the executable `ReinslyApproval` and the profile named by the lowercase SHA-256 of the UTF-8 canonical checkout path. Require root ownership, no group or other writes, no links, no agent-writable ACLs and no agent access to privileged management. The profile is a JSON object of strings.

| Field | Administrator-verified value |
|---|---|
| checkout, uid | Canonical checkout path and decimal owner UID |
| binary, team, identifier | Executable SHA-256, signing team and dedicated code identifier |
| epoch | Fresh 32 random bytes encoded as 64 lowercase hex characters |
| exclusive | Set to `verified` only after the separate ownership ceremony |
| key | Initially `pending`, then the enrolled public key fingerprint |

4. Only during that ceremony, have the owner invoke the installed companion with the `enroll` argument and a JSON object on standard input containing just the checkout field. Confirm the path and epoch in the native window. Independently validate the returned public fingerprint and provision it as the key. Reject any unexpected prior enrollment. Never share the wrapped private key. A pending profile blocks shipping.
5. On the isolated host verify the real UI, biometric denial, lockout, enrollment changes, stale key, replay, concurrent consumption, changed checkout, tampered build, restart, exact branch update and lost response behavior. Compare with the legacy gate from a separate trusted checkout. Check app identity isolation and attempts by a different build to read the ledger. Retain evidence privately. Require a separate owner decision before production enrollment with a fresh epoch.

## Recovery

After interruption inspect the exact request and Git state. Resume only an already authorized matching request. If the local commit exists it must have the exact signed ID. If the remote already matches, the runner verifies it without pushing again. Investigate an ambiguous response before any retry. Never clear consumption records. A second attempt to consume a slot is blocked. An interrupted or cancelled prompt leaves that scope reserved.

Before probing biometrics the companion reserves the epoch in Keychain. It releases that reservation on completion or a known cancellation. Temporary Keychain unavailability or an interrupted probe blocks the operation. Reconcile before resuming. A confirmed Touch ID lockout, an ambiguous signing failure, a crash while holding the reservation or a failed release leaves the epoch blocked and requires protected recovery. Never retry a cancelled confirmation automatically.

Stop on missing enrollment state, changed biometrics, lockout or lost trust. Keep the profile present and disable its key under administrator control. Protect any retained audit evidence. Revoke the old epoch, retire its Keychain material under the owner's supervision and repeat the ceremony with a new epoch. Do not restore old profiles or ledgers. An explicit rollback requires the operator to retire the enrolled profile, restore the last trusted gate and hooks, and start a fresh legacy scope. Never silently fall back to manual pins.
