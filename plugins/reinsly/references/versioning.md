# Release versioning

Use the project's release policy first. Where it leaves a choice, follow [Semantic Versioning](https://semver.org/) and describe what consumers can rely on, such as CLI behavior, configuration keys and file formats.

## Choose the version

Before recommending or preparing a version, verify the last published stable release for the product and release line in its distribution channel. For GitHub Releases, exclude drafts and prereleases. Match the release to its source revision and any tag, then compare the candidate's version metadata and changes against that revision. A branch, tag or local version alone cannot prove publication.

If there is no prior stable release, use the project's first-release policy. If the history is unavailable or conflicts, state what remains unverified and keep the recommendation provisional. Resolve discrepancies before publishing.

| Change | Example version |
| --- | --- |
| Initial development, compatibility still evolving | `0.1.0` |
| First stable release with a defined compatibility contract | `1.0.0` |
| Compatible fix after `1.0.0` | `1.0.1` |
| Compatible feature or deprecation after `1.0.0` | `1.1.0` |
| Breaking change after `1.0.0` | `2.0.0` |

Choose the largest bump required by changes since the last stable release across all components released together. For example, removing a supported configuration key breaks compatibility even if the same release also fixes bugs. Document how consumers can migrate.

## Release conventions

For stable releases, use `vX.Y.Z` for both the Git tag and GitHub release title. Use `X.Y.Z` for the app or package version. Open release notes with a short, quirky headline.

For downloadable ZIP builds, name the archive `<Product>-X.Y.Z-<platform>-<architecture>.zip` and append `.sha256` for its checksum file. For example, ship `Sample-1.0.0-macOS-universal.zip` with `Sample-1.0.0-macOS-universal.zip.sha256`.

## Release candidates

Start from a reviewed commit on the default branch. Use a separate release branch only when the project or build process needs one. Keep the candidate number separate from the stable version. A new attempt at the same release does not require a patch bump.

1. Pick the intended stable version. Identify each candidate with its source revision and a distinct build or prerelease identifier. For example, `v1.0.0-rc.2` can identify the second candidate for `v1.0.0` in Git.
2. Record the tested artifact's digest or the distribution service's build ID. If source or packaged contents change, allocate a new candidate and repeat affected checks.
3. Promote the exact validated artifact when the channel permits. If a package embeds a prerelease version that must change for publication, validate the final package separately.

Point the stable tag at the exact revision used to build the published artifact, even if the default branch has advanced. Keep published versions and tags immutable. Ship corrections under a new version. Follow the project's authorization rules for tagging, distribution and publication.
