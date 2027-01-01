# Shipping Reinsly

Use the [local shipping skill](../.agents/skills/ship-reinsly/SKILL.md). The [quality gate](../scripts/shipping.py) works offline with the bundled Python sources. The maintainer authorizes each commit, push, PR, merge and release in chat. Codex runs the commands. Passing checks do not grant delivery authority.

## Before editing

Verify origin and the current upstream main. Preserve unrelated work and use a clean named branch. Choose the highest applicable risk across all changed paths and outgoing commits.

| Risk | Typical scope | Preflight |
|---|---|---|
| Low | Documentation | Scope |
| Medium | Shared skills, references and tests | Scope and impact |
| High | CLI, adapters, configurations and hooks | Add author design review |
| Very high | Governance, installation, permissions, destructive behavior, CI or unclassified paths | Add explicit direction and independent design review |

Codex runs `python3 -IB scripts/shipping.py preflight SCOPE RISK` before edits. For both phases, supply one `--check ID "observed result"` per [configured check](../.reinsly/config.toml) except offline tests and independent review, which run directly. Use redacted observations. For very high risk, put the design in `.agents/local/shipping/SCOPE-proposal.md` before preflight.

## GitHub Actions

When creating or changing a workflow, check every external action in its steps. Repeat this check during shipping review. Use the upstream repository’s latest stable release to identify the major version and verify that the publisher maintains the corresponding major tag. For example, a stable release of `v7.1.0` calls for `@v7`. Skip drafts and prereleases. Check runner compatibility and release notes for breaking changes, especially changes to permissions and credentials.

Major tags can move as publishers ship fixes. Record the release, tag and compatibility evidence privately with the review. Apply routine updates silently. If the stable release or major tag cannot be verified, or upgrading needs a compatibility decision, pause that workflow change and report the blocker.

Keep action references on single lines. The [offline tests](../tests/test_workflow_actions.py) check tag syntax for this repository’s block-style steps. They cannot establish upstream freshness or parse every YAML construct. Inspect all steps during review, including any syntax outside that check. Local paths, container images and calls to reusable workflows are outside this action-tag rule.

## Verify the candidate

Stage exactly the intended work. Check the full diff and outgoing history for private material. Run the gate’s offline suite once per frozen candidate. It also validates affected packages.

```sh
git diff --cached --check
python3 -IB scripts/shipping.py test
python3 -IB scripts/shipping.py postflight 'docs: clarify the setup steps' --check documentation 'Verified links and examples'
```

The gate invokes the existing isolated `~/.codex/bin/reinsly-review` helper for required reviews. Resolve findings before delivery. Use `--title` when the PR summarizes multiple changes. A new tree needs a fresh test result and final review. Report host evidence separately for host-affecting changes.

## Deliver

Follow the shared [release conventions](../plugins/reinsly/references/versioning.md#release-conventions) when releasing Core and Apple together.

If authorized, use the reviewed [Git hooks](../.githooks/) for commit and push. Verify any existing hook owner before enabling hooks. The hooks check the reviewed commit and restrict pushes to one matching branch on origin. GitHub protections and required checks enforce integration. Use a PR, verify the remote head, title and assignees, and stop at the authorized step. Reconcile Git state before retrying a write.

Keep quality records in the ignored owner-only `.agents/local/shipping/` directory. Never stage them. Missing, stale or changed evidence blocks delivery. Preserve the work and start from fresh preflight when the baseline changes or the record expires.
