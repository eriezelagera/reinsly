---
name: plan-implementation
description: Use for implementation plans, migration plans and investigation planning before edits. Prefer the project's planning skill when applicable. Skip requests to execute an existing plan or discuss whether to release.
---

# plan implementation

Use the shell to read shared files from this plugin’s root (the parent of the installed `skills` directory). Read and follow `references/boundaries.md`. When the project delegates risk checks, use its triggers to choose a level and inspect `explain --risk LEVEL`. Resolve disputed levels locally before edits.

1. Name the requested outcome, target environment and delivery boundary. Identify the owning files and their consumers. Check whether the existing project can meet the goal before proposing a new repository, service or workflow. For shared decisions, settle common behavior and necessary project exceptions together.
2. Check for conflicts between the request, project safeguards and proposed changes. For privacy decisions trace storage, data flow and replay before proposing restrictions. Order changes by dependency. Map each acceptance criterion to the narrowest useful check, including failure and rollback.
3. Recommend a model, effort, execution environment and primary owner. Record blockers and distinguish agreed decisions from open trade-offs that could change the implementation. Deliver a plan only and stop before changes.
