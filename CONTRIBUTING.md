# Contributing to Reinsly

A small example of a workflow that went wrong is a useful contribution. You can report a problem without installing either plugin.

## Start with an issue

Search [existing issues](https://github.com/eriezelagera/reinsly/issues) first. If you find a match, add any new reproduction steps there. Otherwise, use the [bug or feature form](https://github.com/eriezelagera/reinsly/issues/new/choose). For a security concern, follow [SECURITY.md](SECURITY.md) privately.

Replace real projects, user names, paths and data with synthetic examples. Leave out credentials, session transcripts and private review records. Follow the [Code of Conduct](CODE_OF_CONDUCT.md) in issues and reviews.

## Before editing

Read [AGENTS.md](AGENTS.md) and the [shipping procedure](docs/shipping.md). Coordinate with a maintainer on scope, risk and operator verification before starting a patch. If you cannot complete preflight, share the proposed approach in an issue. Approval cannot be added retroactively.

Start from a clean branch based on the current upstream main. Follow the [branch, commit and PR naming rules](plugins/reinsly/references/git-naming.md). Complete the required preflight before the first edit. Governance and other very high risk changes require independent design review.

## Make the change

Keep each plugin self-contained and their versions aligned. Use Python 3.11 or later and the standard library. A local checkout is enough for offline checks. Keep tests synthetic and avoid changes to consumer projects or host trust settings.

- For documentation, check links, examples and artwork.
- For a behavior change, reproduce the problem with a focused test, then verify the fix.
- For plugin or marketplace changes, validate both packages.

For example, from the repository root run the following checks for a skill change.

```sh
python3 -B -m unittest discover -s tests -p test_skills.py
plugins/reinsly/bin/reinsly validate --scope package
```

## Prepare a pull request

Review the staged diff for scope and sensitive content. Use a verified GitHub noreply address for both author and committer. Follow [candidate verification](docs/shipping.md#verify-the-candidate) for the full offline run, independent review and operator checks. Keep approval records private. Obtain separate authorization for each delivery action.

Target main for regular changes. Explain the problem, the change, how you tested it and what remains unverified. Separate offline fixture results from installed-host observations. Required checks must pass before integration.

Contributions intentionally submitted for inclusion are covered by the [Apache License 2.0](LICENSE), subject to its terms, including section 5.
