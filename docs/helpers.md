# Contribute a helper

Anyone can propose a reusable operation. Start with a synthetic example in an [issue](https://github.com/eriezelagera/reinsly/issues/new/choose) or follow the [contribution workflow](../CONTRIBUTING.md) for a patch. Describe the recurring work and why a built-in command or existing helper does not cover it.

## Start from the example

The [warehouse example](../tests/fixtures/helpers/inspect-batch/README.md) pairs a small [Python script](../tests/fixtures/helpers/inspect-batch/helper.py) with usage notes. Try it from the checkout root.

```sh
python3 -IB tests/fixtures/helpers/inspect-batch/helper.py --help
python3 -B -m unittest discover -s tests -p test_scenarios.py
```

For a new contribution, follow the same layout in `plugins/reinsly/helpers/<name>/` or `plugins/reinsly-apple/helpers/<name>/` for Apple-only work. Use a short lowercase hyphenated name matching `[a-z][a-z0-9_-]{0,63}`. Keep one operation per folder and keep each plugin independent.

| File | What to include |
|---|---|
| `README.md` | When to use it, exclusions, working directory, invocation, prerequisites, effects, output limits and exit codes. Include a synthetic example and an input that should fail. |
| `helper.py` | A parameterized Python 3.11+ standard-library command with usage help and bounded output. Keep imports free of side effects. |
| `tests/test_helper_<name>.py` at the checkout root | Use underscores in the test filename. Check success, a failure and any claimed limits or side effects with synthetic fixtures. See the [example checks](../tests/test_scenarios.py). |

Link the entry from the owning workflow so agents can find it by purpose. The folder name is the [exclusion ID](configuration.md#harness). Follow the [checkout checks](../README.md#verify-the-checkout) and include the exact test command and results for review. Reviewers should inspect code, dependencies and effects before running submissions.

## Keep adoption and sharing separate

Build a public example from fictional inputs. Leave out personal drafts, project data, prompts, logs, credentials and private paths. Describe provenance and any permissions needed for contributed material. Helpers execute code, so project safeguards and authorization still apply after review. A submission never grants trust or triggers installation. Saving a helper locally never uploads it.
