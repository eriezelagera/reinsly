---
name: prepare-apple-release
description: Assess readiness of an authorized Apple distribution candidate. Skip explanations or advice against releasing.
---

# prepare apple release

Use the shell to read shared files from this plugin’s root (the parent of the installed `skills` directory). Read and follow `references/boundaries.md` and Apple release versioning (`references/apple-versioning.md`).

For separately authorized Apple metadata reads, use App Store Connect (`references/app-store-connect.md`) with the project's exact bundle ID. Keep the key and team metadata outside the repository.

1. Confirm bundle identity, build and version, intended environment, entitlements, signing and distribution prerequisites from approved sources.
2. Separate archive, signature, upload, processing, tester availability and production adoption. Preserve prior versions and record rollback limitations.
3. Report missing approvals or evidence as blockers. Stop before signing, upload, TestFlight, schema promotion or submission unless independently authorized.

Use the Apple resource lifecycle (`references/resource-lifecycle.md`) before allocation and at completion.
