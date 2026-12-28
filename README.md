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

Use the absolute path to the bundled launcher in a consumer workspace. Pass `--root PATH` before the subcommand to set an explicit project root.

| Task | Command |
|---|---|
| Inspect inherited settings | `reinsly explain` |
| Trace one preference | `reinsly explain communication.summary` |
| Show explicit project overrides | `reinsly explain --overrides --json` |
| Check local readiness | `reinsly doctor` |
| Check project invariants | `reinsly validate --scope project` |

The default configuration requires no project file. Reinsly cannot grant trust, infer approval or prove a live operation from configuration alone. See [configuration](docs/configuration.md), [validation and limits](docs/validation.md) and [adoption and rollback](docs/adoption.md).

## Example prompts

- Plan a change without editing files.
- Investigate a failing test and identify the narrowest reliable check.
- Review this Swift change across the affected targets.

Verify discovery and actual selection on your intended host before relying on automatic behavior.
