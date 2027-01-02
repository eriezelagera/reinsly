# Review staged changes

Use `reinsly-review` to prepare a local preview and, if explicitly authorized, hand those exact bytes to a project-approved reviewer. Skip this helper if `harness.enabled=false` or `harness.exclude` includes `reinsly-review`. Keep any mandatory project review in place. Never start a second review alongside an existing dispatch.

Run at the root of a trusted Git checkout with a commit and staged changes. Use Python 3.11+ on POSIX. Set `CORE` to the active Reinsly plugin root. Inspect the staged scope for sensitive data before printing it. The preview contains unredacted source.

```sh
python3 -IB "$CORE/helpers/reinsly-review/helper.py"
```

For example, stage a change from `red` to `green` in a disposable repository's `color.txt`. Expect the base commit, SHA-256 of the staged inventory (paths, modes, status and blob IDs) and complete staged patch on stdout, with a SHA-256 digest of stdout on stderr. An empty index delta fails. Unstaged and untracked edits are outside this review. Preview works with read-only Git metadata and never contacts a reviewer.

Use Git with `--no-lazy-fetch` support and all required objects present locally. Use the checkout's default index and object store. Environment overrides such as `GIT_INDEX_FILE` and `GIT_DIR` stop preview and dispatch. Checkouts with `sharedindex.*` files, even leftover ones, are refused because reading a split index can refresh their timestamps. Review also refuses configured Git clean and process filters to avoid running them during patch generation. To prevent Git substituting working files for staged blobs, the patch runs from the Git directory with an explicit work tree there. A changed path whose top-level name also exists there (for example, `config`) stops review. Keep the checkout and Git settings stable during review.

## Optional handoff

Only after inspecting the preview and confirming permission to share it, supply its digest and the absolute path to the project's trusted reviewer executable. For example, if the project supplies an executable that accepts review text on stdin and a `--source-only` flag, run the following.

```sh
python3 -IB "$CORE/helpers/reinsly-review/helper.py" --dispatch "$DIGEST" "$REVIEWER" --source-only
```

A digest mismatch stops dispatch. The reviewer receives the preview on stdin, inherits the working directory, environment and output streams, and controls its own effects, timeout and output limits. It can access the checkout. The helper provides no sandbox. The project owns isolation, reviewer identity, approval criteria, evidence and retries. Verify the result against the current candidate independently. Never infer approval from the digest or exit status.

The helper reports a broken pipe as an incomplete transfer. A successful write only confirms that the pipe accepted the bytes. Have the reviewer report the digest it actually read if the project needs proof of consumption.

## Limits and failures

- Up to 64 changed regular files, 2 MiB across old and new contents, 256 KiB of Git inventory and 120,000 patch bytes plus the two identity lines. Git commands have a 15-second timeout each. Unsupported modes, binary patches, invalid UTF-8, NUL bytes and unsafe display controls fail instead of truncating the patch.
- Preview exits 0 on success. Handoff returns the reviewer's normal exit status or 1 for a signal. Usage, input, launch and detected candidate changes exit 2. Discard partial or stale results. If the candidate changes during handoff, the reviewer may already have received the original bytes. Reconcile before retrying.
