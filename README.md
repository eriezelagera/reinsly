# Reinsly

**Reusable engineering workflows for Codex, with your project’s rules in charge.**

Reinsly helps you plan a migration, track down a failure and decide whether a change is ready to ship. Share the same skills across repositories while each project chooses its tools, checks and approval process.

Start with **Reinsly** for everyday development. Add **Reinsly Apple** for native apps.

[Get started](#get-started) · [Explore the skills](#what-you-can-do) · [Configure a project](docs/configuration.md) · [Check readiness](docs/validation.md)

## What you can do

| Workflow | Example request | What you get |
|---|---|---|
| [Plan a migration](plugins/reinsly/skills/plan-implementation/SKILL.md) | “Plan the storage migration so older clients still work.” | Ordered steps, compatibility checks and a rollback plan. |
| [Implement a change](plugins/reinsly/skills/implement-change/SKILL.md) | “Fix the parser without touching my other edits.” | A focused patch, a regression check and remaining risks. |
| [Investigate a failure](plugins/reinsly/skills/investigate-bug/SKILL.md) | “Find the smallest input that reproduces this timeout.” | Likely causes ranked by evidence and a way to test each one. |
| [Compare logs](plugins/reinsly/skills/compare-log-errors/SKILL.md) | “Did timeouts increase after the deploy?” | Counts for the full window, the difference and redacted examples. |
| [Resume work](plugins/reinsly/skills/resume-project-work/SKILL.md) | “I switched branches. What’s still safe to continue?” | What changed since the handoff and which checks still apply. |
| [Review a change](plugins/reinsly/skills/review-code/SKILL.md) | “Review this patch for lost edits during recovery.” | Findings ordered by impact, with file locations and ways to reproduce them. |
| [Check readiness](plugins/reinsly/skills/validate-change/SKILL.md) | “What passed for this revision, and what still needs proof?” | Separate results for builds, tests, runtime behavior and deployment. |
| [Prepare delivery](plugins/reinsly/skills/prepare-delivery/SKILL.md) | “Draft a commit subject and PR title. Check both.” | Proposed wording and any unresolved delivery requirements. |

For [managed cleanup](docs/validation.md#managed-cleanup), a project runner can track temporary files and disposable simulators, restore borrowed settings and verify what remains. Your project decides what evidence to keep. Installation alone never starts a cleanup job.

## Get started

Use a Codex host with plugin support. The local tools require Python 3.11+ and use only the standard library. Testing focuses on macOS.

From a reviewed local checkout, register the marketplace and install core with the Codex CLI.

```sh
codex plugin marketplace add "$PWD"
codex plugin add reinsly@reinsly
```

Open a fresh Codex session in your project. Select a skill explicitly when you need a particular workflow. Automatic selection varies by host. Try this read-only request on a branch with changes.

> Use `reinsly:validate-change` to review the current diff and existing test results. Tell me which changes the results cover and what still needs checking. Don’t edit files or run new tests.

No project configuration file is required. Review [optional hooks](docs/validation.md#hook-boundaries) before granting trust. See [installation checks and rollback](docs/adoption.md) to verify what your host actually loaded.

### Working on an Apple app?

Add the matching **Reinsly Apple** plugin from the same marketplace.

```sh
codex plugin add reinsly-apple@reinsly
```

If your project pins both packages, use installed Core’s `bin/reinsly` launcher to run [`reinsly verify-install`](docs/adoption.md#verify-a-marketplace-update) offline from the project root.

Its [Apple workflows](plugins/reinsly-apple/skills/) cover Swift review, builds, test results, runtime debugging and release preparation. For example, a shared package change can affect both an app and its widget.

> Use `reinsly-apple:validate-apple-platforms` to identify which targets consume this package. Separate what the simulator tests cover from what still needs a device.

## How Reinsly fits your project

Two repositories can share a delivery workflow and require different PR titles or reviewers. Use your project’s own skills and checkers first. For [shared naming defaults](plugins/reinsly/references/git-naming.md), select `reinsly:prepare-delivery` and check the draft with the [local CLI](docs/validation.md#local-tools). A passing check grants no permission to push or release.

For [independent review before shipping](docs/validation.md#independent-review-before-shipping), the same skill can invoke your approved reviewer or reuse verified sign-off. Wording-only requests never launch a reviewer.

| Feature | How it helps |
|---|---|
| [Profiles and overrides](docs/configuration.md) | Reuse settings across projects and override individual choices in `.reinsly/config.toml`. |
| [Tool routing](docs/configuration.md) | Choose preferred or required tools for code navigation, context reuse, Markdown, shell output and Apple builds. |
| [Optional hooks](docs/validation.md#hook-boundaries) | Get guidance on large log reads or a diagnostic after a recognized tool failure. |
| [Local checks](docs/validation.md#local-tools) | Trace a setting to its source, check available tools or validate proposed names without starting a Codex turn. |

### Delegate a check

With [optional project settings](docs/configuration.md#project-checks), choose review requirements by risk, count production changes, validate a team’s naming suffix or describe another tool. Use `explain --risk high` for a configured level to see which checks apply before and after edits. [Evidence checks](docs/validation.md#project-evidence) distinguish supplied results from independent verification. Your project keeps its existing safety and approval gates.

## Try the local tools

From the Reinsly checkout, you can inspect the defaults before installing anything.

```sh
plugins/reinsly/bin/reinsly explain enforcement.validation
```

The default is `adaptive`. A project using the `strict` profile inherits `required`. To see which setting wins in your own repository, pass `--root /path/to/project` before `explain`.

## How Reinsly ships itself

This repository uses its own [project configuration](.reinsly/config.toml) to choose checks by risk. A documentation edit needs a scope check before work starts. Changes to the shipping rules also need an independent design review. Every delivery candidate requires the offline suite and an independent review of the exact change.

See the [contributor shipping procedure](docs/shipping.md) before editing. It covers local Git hooks, private evidence and pull requests. Installing either plugin in another project leaves that project's shipping rules unchanged.

## Verify the checkout

Check changed links and examples for documentation edits. For behavior changes, run the affected tests. For example, to check skill metadata and links, run `python3 -B -m unittest discover -s tests -p test_skills.py`.

Check package integrity when changing either plugin or the marketplace.

```sh
plugins/reinsly/bin/reinsly --version
plugins/reinsly/bin/reinsly validate --scope package
```

Run the full offline suite once on the final shipping candidate, when a required gate calls for it, or when focused checks cannot bound the impact. If that run already covers the affected tests, skip a separate focused pass on the same candidate.

```sh
python3 -B -m unittest discover -s tests -v
```

See the [validation guide](docs/validation.md) for offline checks, host compatibility and the limits of each result.
