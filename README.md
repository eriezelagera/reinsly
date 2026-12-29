# Reinsly

Two opt-in Codex plugins for engineering workflows. **Reinsly** supplies shared skills, routing and diagnostics. **Reinsly Apple** adds native development workflows. Project safeguards remain local.

## Local verification

Python 3.11+ with the standard library, macOS first. From the repository root run:

```sh
plugins/reinsly/bin/reinsly --version
plugins/reinsly/bin/reinsly validate --scope package
python3 -B -m unittest discover -s tests -v
```

The examples use the package launcher. Installation does not imply a global command.

## Using the tools

For shared delivery defaults, explicitly select `reinsly:prepare-delivery` in Codex or ask for it by name.

> Use the reinsly:prepare-delivery skill to draft a commit subject and PR title for the single change in change.md. Check the exact pair. Draft only.

Use the project's own delivery skill and checker where provided. The [pair check](plugins/reinsly/references/git-naming.md) also works offline without a Codex turn.

Use the absolute path to the bundled launcher in a consumer workspace. Pass `--root PATH` before the subcommand to set an explicit project root.

| Task | Command |
|---|---|
| Inspect inherited settings | `reinsly explain` |
| Check shared commit and PR title defaults for one change | `reinsly check-name-pair --single-change -- "$subject" "$title"` |
| Trace one preference | `reinsly explain communication.summary` |
| Show explicit project overrides | `reinsly explain --overrides --json` |
| Check local readiness | `reinsly doctor` |
| Compare counts in a typed log | `reinsly compare-log-errors application.log --type TIMEOUT --previous 4` |
| Update an opted-in task title | `reinsly session-title "Review log comparison"` |
| Watch an existing job | `reinsly monitor --timeout 600 --interval 5 --check /absolute/path/to/status` |
| Check project invariants | `reinsly validate --scope project` |

The pair command checks both strings against the [shared naming defaults](plugins/reinsly/references/git-naming.md). Only `--single-change` compares their exact wording. Project acceptance, meaning and saved-value checks remain separate.

The log comparison streams a stable UTF-8 file with `ERROR CODE` or `ERROR error_type=CODE` lines. It returns uppercase code counts, the selected current and previous counts, and a signed delta. Unsupported error lines, more than 128 codes, lines over 64 KiB and changes during the scan stop the comparison without printing raw content.

Supply only a trusted read-only status script after `--check`. Its arguments follow the path. Exit 75 means pending, 0 means complete and other exits stop as failures. The monitor suppresses probe output, removes per-check scratch and exits 124 when time runs out. It never starts the underlying job. Keep secrets out of arguments.

The default configuration requires no project file. Reinsly cannot grant trust, infer approval or prove a live operation from configuration alone. See [configuration](docs/configuration.md), [validation and limits](docs/validation.md) and [adoption and rollback](docs/adoption.md).

## Example prompts

- Plan a change without editing files.
- Investigate a failing test and identify the narrowest reliable check.
- Compare errors across logs using complete searches with bounded results.
- Resume work in a new project and check its current instructions and checkpoint.
- Review this Swift change across the affected targets.

Verify discovery and actual selection on your intended host before relying on automatic behavior.
