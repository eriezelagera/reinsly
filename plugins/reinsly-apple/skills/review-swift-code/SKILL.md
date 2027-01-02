---
name: review-swift-code
description: Review Swift, SwiftUI or native platform changes. Skip unrelated backend work.
---

# review swift code

Use the shell to read shared files from this plugin’s root (the parent of the installed `skills` directory). Read and follow `references/boundaries.md`.

1. Read the diff and affected call sites. Evaluate actor isolation, cancellation, lifetime, identity, persistence, accessibility and availability only where relevant.
2. Check error propagation, offline behavior, compatibility, shared targets and privacy. Flag observable risks with a concrete trigger and regression test.
3. Report review scope and limitations. Keep author verification separate from independent review.
