# Touch ID for repository shipping

This optional macOS companion applies only to the Reinsly checkout an administrator enrolls. Neither plugin installs it. A fresh checkout uses the [private operator procedure](shipping.md#private-operator-records). Keep that procedure for this migration. The companion requires separate installation and hardware acceptance before use.

## Defaults and repository settings

For consumer projects, [project governance](configuration.md#project-checks) defaults to `off`. Only the repository can opt in by setting `[governance]` mode in `.reinsly/config.toml`. Use `advisory` for warnings or `required` with the project's risk and evidence rules. Reinsly itself explicitly requires shipping review. Its local gate rejects attempts to turn that requirement off.

[Human approval](configuration.md#human-approval) has its own project-only setting, `governance.approval.mode`, which defaults to `off` for consumers. Reinsly's existing shipping gate preserves the operator or enrolled route when this key is absent. Explicit `biometric` requires protected enrollment. Changing the setting to `manual` or `off` on an enrolled checkout blocks shipping until protected migration. Neither a tracked setting nor installing a plugin can enroll a checkout or disable an existing enrollment.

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

Use the [enrollment utility](../tools/ReinslyApproval/enroll.py) from a verified copy of the reviewed commit. It uses [the shared bundle checks](../scripts/approval_bundle.py). Keep the tools and scripts directories together. Use an Apple silicon Mac running macOS 15 or later with Swift 6, Python 3.11+, Touch ID and Secure Enclave. No step runs as root through this utility. The administrator performs system installation separately.

### 1. Check the sources offline

Run the legacy gate from an approved baseline for the migration. In a disposable checkout, run the following commands. The first three exercise the operator and simulated native paths, including a disposable ad hoc signature. The last command builds an unsigned or ad hoc app for inspection only. Never install that output. Use absolute, canonical output paths in a private directory outside the checkout. Each output directory must be new.

```sh
python3 -B -m unittest discover -s tests -p test_shipping.py
python3 -B -m unittest discover -s tests -p test_approvals.py
python3 -B -m unittest discover -s tests -p test_enrollment.py
python3 -IB tools/ReinslyApproval/enroll.py build --identifier "$APP_ID" --out "$TRIAL_BUILD"
```

### 2. Administrator packages and verifies

Use a protected environment outside the agent’s control. Verify the trusted commit independently, including the Python utility and Swift files. Use a dedicated Developer ID Application signing identity, its certificate SHA-1 selector, your team ID and an explicit reverse-DNS bundle ID. Obtain a matching macOS Developer ID provisioning profile with the application and team identifiers. Do not share private keys, certificates, provisioning files or Keychain data in chat.

```sh
python3 -IB tools/ReinslyApproval/enroll.py package \
  --identifier "$APP_ID" --team "$TEAM_ID" --identity "$CERTIFICATE_SHA1" \
  --profile "$PROVISIONING_PROFILE" --out "$PACKAGE"
```

The utility creates `ReinslyApproval.app` with [an embedded provisioning profile](https://developer.apple.com/documentation/technotes/tn3137-on-mac-keychains), signs with the hardened runtime and a timestamp, then checks the Apple Developer ID requirement, entitlements, layout and profile. Signing requires network access for timestamping. Retain the private package and its `pins.json`. Do not distribute that directory. The decoded provisioning fields are consistency checks. macOS must authorize the entitlements on the real host.

### 3. Administrator stages the trial

Use an isolated, owner-controlled Git checkout without production credentials. Use its physical path for `CHECKOUT` and the numeric login UID of the owner for `OWNER_UID`. Separately verify the owner, device and exclusive biometric enrollment. The default trial must not touch a live checkout.

Install just the verified app at `/Library/ReinslyApproval/ReinslyApproval.app` using protected administrator tooling. Stop for any existing installation or record until reconciled. The executable must remain at `Contents/MacOS/ReinslyApproval` inside this bundle. The utility launches it directly to preserve request and response streams. No symlinks, extra files, writable ACLs or shared access groups are allowed. Require real root-owned directories, no group or other writes, readable metadata and an executable accessible to the owner. For example use 0755 for directories and the executable and 0644 for signed resources. Check the installed signature again. Never recursively change permissions on an existing installation.

```sh
python3 -IB tools/ReinslyApproval/enroll.py prepare \
  --checkout "$CHECKOUT" --uid "$OWNER_UID" --package "$PACKAGE" --out "$STATE"
```

Keep `STATE` private to the administrator. The utility verifies the installed app against the package and stages `pending.json` with a new epoch. Create the printed parent directory under `/Library/ReinslyApproval` with root ownership and no group or other writes. Its name is the SHA-256 of the physical checkout path. The earlier gate expects a regular file here and will stop on a directory. Install the pending copy as `v1.json` inside that directory. Use exclusive creation, root ownership, no links and read access only for the administrator and owner. Keep the directory present throughout enrollment, including replacement of the pending file. Keep the installation directory listable so the gate can identify obsolete filenames without reading unrelated private records. The pending profile blocks shipping. Give the owner the printed profile ID as `BINDING` over a trusted channel.

An unversioned record from a standalone prototype can refer to an alternate spelling of any checkout. Its presence blocks the host until the administrator reconciles all such records. Under exclusive maintenance, identify the physical checkout for each record, retire the old keys and archive the obsolete files outside the installation. With shipping suspended, provision fresh protected directories and pending records at the canonical destinations before resuming. Never rename a legacy record into an active one. Leave ambiguous records blocked. Versioned enrollments for other users need no read access to each other's profiles.

### 4. Owner enrolls in the login session

From a verified copy of the same utility, run the following once in the owner's login session. Do not use sudo.

```sh
python3 -IB tools/ReinslyApproval/enroll.py enroll --checkout "$CHECKOUT" --binding "$BINDING"
```

Confirm the checkout and profile ID in the native window. Only proceed if all enrolled fingers are yours. Touch ID authorizes the Secure Enclave key. Compare the second native window’s profile ID and public fingerprint directly with the administrator before confirming. Check the successful terminal result against both values. A cancelled or interrupted attempt, missing result or mismatch must stop the ceremony. Never retry automatically. An epoch reserved before key creation cannot be reused, even if no fingerprint was returned.

### 5. Administrator finalizes

```sh
python3 -IB tools/ReinslyApproval/enroll.py finalize \
  --checkout "$CHECKOUT" --state "$STATE" --binding "$BINDING" --fingerprint "$FINGERPRINT"
```

Use the public fingerprint verified directly with the owner. This stages `active.json` once. Only the key field changes. Under exclusive administrative control, verify that the installed pending record still matches the protected original and the bundle still matches the package. Stop on drift. Stage the active copy with the same protected ownership and permissions in the same filesystem and atomically replace the pending record. Never remove the pending record first. The companion checks the enrolled binding and confirmed fingerprint against its private Keychain. A manually substituted fingerprint cannot authorize shipping.

### 6. Verify on hardware

Check `python3 -IB scripts/shipping.py approval-mode` in the trial checkout. Expect `native-required`. This alone does not prove enrollment. Follow the agent procedure with a synthetic candidate on a fresh branch. Compare results with a separate legacy checkout. Verify actual signing, denial, interruption, changed candidate, concurrent attempts, replay, restart and recovery. Test lockout and biometric changes only on a dedicated test account and device. Verify a different build cannot access the ledger. Test branch drift and ambiguous delivery only with isolated targets. Record any untested cases privately. Do not grant production credentials to finish a test. Production activation requires separate approval and a fresh epoch.

## Recovery

After interruption inspect the exact request and Git state. Resume only an already authorized matching request. If the local commit exists it must have the exact signed ID. If the remote already matches, the runner verifies it without pushing again. Investigate an ambiguous response before any retry. Never clear consumption records. A second attempt to consume a slot is blocked. An interrupted or cancelled prompt leaves that scope reserved.

Before probing biometrics the companion reserves the epoch in Keychain. It releases that reservation on completion or a known cancellation. Temporary Keychain unavailability or an interrupted probe blocks the operation. Reconcile before resuming. A confirmed Touch ID lockout, an ambiguous signing failure, a crash while holding the reservation or a failed release leaves the epoch blocked and requires protected recovery. Never retry a cancelled confirmation automatically.

Stop on missing enrollment state, changed biometrics, lockout or lost trust. Keep the profile present and disable its key under administrator control. Protect any retained audit evidence. Revoke the old epoch, retire its Keychain material under the owner's supervision and repeat the ceremony with a new epoch. Do not restore old profiles or ledgers. An explicit rollback requires the operator to retire the enrolled profile, restore the last trusted gate and hooks, and start a fresh legacy scope. Never silently fall back to manual pins.
