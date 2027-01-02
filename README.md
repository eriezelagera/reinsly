<p align="center">
  <img src="docs/reinsly.png" width="112" height="112" alt="Reinsly’s white horse with a green rein that joins the frame">
</p>

<h1 align="center">Reinsly</h1>

<p align="center">
  <strong>Give your coding agent the reins. Keep your project in control.</strong>
</p>

<p align="center">
  <a href="#get-started">Get started</a> ·
  <a href="#how-reinsly-compares">Compare</a> ·
  <a href="#what-you-can-do">Workflows</a> ·
  <a href="#reinsly-apple">Apple development</a> ·
  <a href="docs/configuration.md">Configuration</a> ·
  <a href="docs/validation.md">Validation</a>
</p>

Reinsly is a **project-aware engineering harness for Codex**. It helps Codex plan, implement, debug and review changes using your repository’s tools, conventions and approval rules.

**Reinsly** includes nine general engineering skills. **Reinsly Apple** adds six skills for Swift and Apple platforms. Both plugins are in development.

## Why Reinsly?

Ask “Is this change ready to ship?” in two repositories and the answer may depend on different checks. A parser fix might need one regression test. A shared Swift package change might need evidence from both an app and its widget.

With Reinsly, you can reuse the same workflow and let each project define what counts as ready.

- **Choose tools per repository.** [Set preferences and requirements](docs/configuration.md) without rewriting shared skills.
- **Match checks to risk.** [Configure project checks](docs/configuration.md#project-checks) for different kinds of changes.
- **See what the results prove.** [Check which revision the evidence covers](docs/validation.md#project-evidence), what was independently verified and what still needs testing.

## How Reinsly compares

These tools overlap. The table highlights the main question each project helps answer.

| Project | When to reach for it | How it works |
|---|---|---|
| **Reinsly** | What does this repository require before we ship? | Applies project-specific tool preferences, risk-based checks and evidence requirements to shared Codex workflows. |
| [Superpowers](https://github.com/obra/superpowers) | How should the agent approach a feature from design through review? | Guides the agent through brainstorming, planning, test-driven development and code review. |
| [GSD Core](https://github.com/open-gsd/gsd-core) | How do we carry a specification through a multi-phase project? | Breaks milestones into phases and gives subagents fresh context for research, planning and execution. |
| [gstack](https://github.com/garrytan/gstack) | How do we get a branch reviewed, tested and ready for a pull request? | Provides skills for branch review, testing and opening a pull request with verification and rollback details. |

## Get started

Use a Codex CLI with plugin support and Python 3.11 or later. The local tools use only the Python standard library. Testing focuses on macOS.

Register the marketplace and install the core plugin.

```sh
codex plugin marketplace add eriezelagera/reinsly
codex plugin add reinsly@reinsly
```

If you already have a reviewed checkout, run `codex plugin marketplace add "$PWD"` from its root in place of the first command.

Open a fresh Codex session in a project with uncommitted changes. Try a read-only check first.

> Use `reinsly:validate-change` to compare the current diff with existing test results. Which changes do the results cover? What still needs checking? Don’t edit files or run new tests.

For example, if you changed a parser after the last test run, the report should flag that gap and suggest which test to rerun.

You can start without a project configuration file. Name the skill explicitly when you need a specific workflow. Automatic selection varies by host. Review [optional hooks](docs/validation.md#hook-boundaries) before granting trust.

## What you can do

| Workflow | Example request | What you get |
|---|---|---|
| [Plan a migration](plugins/reinsly/skills/plan-implementation/SKILL.md) | “Plan the storage migration so older clients still work.” | Ordered steps, compatibility checks and a rollback plan. |
| [Implement a change](plugins/reinsly/skills/implement-change/SKILL.md) | “Fix the parser without touching my other edits.” | A focused patch, a regression check and remaining risks. |
| [Investigate a failure](plugins/reinsly/skills/investigate-bug/SKILL.md) | “Find the smallest input that reproduces this timeout.” | Likely causes ranked by evidence and a way to test each one. |
| [Save a reusable helper](plugins/reinsly/skills/persist-helper/SKILL.md) | “We check these reports every week. Which rows failed?” | The results, a tested private draft when useful and a choice to save it for this project. |
| [Compare logs](plugins/reinsly/skills/compare-log-errors/SKILL.md) | “Did timeouts increase after the deploy?” | Counts for the full window, the difference and redacted examples. |
| [Resume work](plugins/reinsly/skills/resume-project-work/SKILL.md) | “I switched branches. What’s still safe to continue?” | What changed since the handoff and which checks still apply. |
| [Review a change](plugins/reinsly/skills/review-code/SKILL.md) | “Review this patch for lost edits during recovery.” | Findings ordered by impact, with file locations and ways to reproduce them. |
| [Check readiness](plugins/reinsly/skills/validate-change/SKILL.md) | “What passed for this revision, and what still needs proof?” | Separate results for builds, tests, runtime behavior and deployment. |
| [Prepare delivery](plugins/reinsly/skills/prepare-delivery/SKILL.md) | “Draft a commit subject and PR title. Check both.” | Proposed wording and any unresolved delivery requirements. |

## Reusing helpers

Ask an ordinary question like “Why did this import fail?” Reinsly workflows look for relevant diagnostics first. When the same work recurs, an agent with permission can draft and test a script privately. It finishes the task and asks whether to save the script and its usage instructions. Only your confirmation makes the draft part of the repository's workflow. Future sessions can then find it by purpose.

Core includes [reinsly-flow](plugins/reinsly/helpers/reinsly-flow/README.md) to run a project's own Python gate and [reinsly-review](plugins/reinsly/helpers/reinsly-review/README.md) to preview a staged patch and hand it to an authorized reviewer. The project decides which checks and reviewers count.

[Adopt a helper](docs/adoption.md#reusable-helpers) · [Contribute a helper](docs/helpers.md) · [Browse the starter example](tests/fixtures/helpers/inspect-batch/README.md)

To skip selected providers and helpers, add this to the project's `.reinsly/config.toml`.

```toml
[harness]
enabled = true
exclude = ["rtk", "serena", "inspect_batch"]
```

Set `enabled = false` to turn off optional harnessing. See [project settings](docs/configuration.md#harness) for defaults and required checks.

## Reinsly Apple

Install the matching Apple plugin from the same marketplace.

```sh
codex plugin add reinsly-apple@reinsly
```

Use it to [review Swift](plugins/reinsly-apple/skills/review-swift-code/SKILL.md), [build an app](plugins/reinsly-apple/skills/build-apple-app/SKILL.md), [run tests](plugins/reinsly-apple/skills/run-apple-tests/SKILL.md), [debug runtime issues](plugins/reinsly-apple/skills/debug-apple-runtime/SKILL.md), [check platform coverage](plugins/reinsly-apple/skills/validate-apple-platforms/SKILL.md) or [prepare a release](plugins/reinsly-apple/skills/prepare-apple-release/SKILL.md).

> Use `reinsly-apple:validate-apple-platforms` to find which app and widget targets use this package. Tell me what the simulator tests cover and what still needs a device.

Follow the [installation and rollback guide](docs/adoption.md#verify-a-marketplace-update) to verify the installed pair offline.

## How Reinsly fits your project

Your project’s skills, checks and approval rules take priority. For example, two teams can use `reinsly:prepare-delivery` with different PR title formats. If your project has no naming rules, the skill provides [shared defaults](plugins/reinsly/references/git-naming.md).

| Project choice | Where to start |
|---|---|
| Tools and defaults | [Profiles and overrides](docs/configuration.md) let you choose tools for code navigation, Markdown, shell output and Apple builds in `.reinsly/config.toml`. |
| Model and reasoning effort | Codex controls the active model and effort. The planning skill can recommend settings for implementation. Reinsly does not switch models automatically. |
| Checks by risk | [Project checks](docs/configuration.md#project-checks) define which checks apply before and after edits. [Evidence checks](docs/validation.md#project-evidence) distinguish reported results from independent verification. |
| Review and release | [Independent review](docs/validation.md#independent-review-before-shipping) can use an approved reviewer or verified sign-off. Drafting a title alone never starts a review. Passing checks does not authorize a push or release. |
| Temporary resources | A project runner can [track temporary files and simulators](docs/validation.md#managed-cleanup) and restore borrowed settings. Installation alone never starts cleanup. |

## Try the local tools

From a Reinsly checkout, inspect a setting without installing the plugins or starting a Codex session.

```sh
plugins/reinsly/bin/reinsly explain enforcement.validation
```

The default is `adaptive`. The `strict` profile sets it to `required`. To inspect another repository, pass `--root /path/to/project` before `explain`. See the [local CLI guide](docs/validation.md#local-tools) for tool diagnostics and naming checks.

## How Reinsly ships itself

This repository uses its own [project configuration](.reinsly/config.toml) to choose checks by risk. A documentation edit needs a scope check before work starts. Changes to the shipping rules also need an independent design review. Every delivery candidate requires the offline suite and an independent review of the exact change.

See the [contributor shipping procedure](docs/shipping.md) before editing. Reinsly uses automated quality checks, independent review and explicit authorization for delivery. Installing either plugin in another project leaves that project's shipping rules unchanged.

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

## Community

[Report a bug or suggest a feature](https://github.com/eriezelagera/reinsly/issues/new/choose) with a small, synthetic example. If a bug could expose data or bypass a safeguard, [report it privately](SECURITY.md).

See [Contributing](CONTRIBUTING.md) for the review process, the [Code of Conduct](CODE_OF_CONDUCT.md) for participation guidelines and the [changelog](CHANGELOG.md) for recent changes.

## License

Reinsly and Reinsly Apple are licensed under the [Apache License, Version 2.0](LICENSE).
