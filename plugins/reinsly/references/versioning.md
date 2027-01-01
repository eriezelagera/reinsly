# Release versioning

Use the project's release policy first. Where it leaves a choice, follow [Semantic Versioning](https://semver.org/) and describe what consumers can rely on, such as CLI behavior, configuration keys and file formats.

## Choose the version

For planning, start with local stable tags for the product and release line. Compare numeric version components, exclude prereleases and resolve the tag to a commit. Treat that baseline as provisional until verified.

During release preparation, confirm the last published stable version in the distribution channel. Request only the fields needed. For GitHub Releases, exclude drafts and prereleases. Check the remote tag and compare the candidate's metadata and changes against the shipped commit. A branch, tag or local version alone cannot prove publication.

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

Integrate changes into the default branch and release from a reviewed commit there. If a fix must exclude later work, cut a short-lived branch from the shipped tag and carry the fix back to the default branch. Avoid a separate branch for every candidate.

1. Pick the intended stable version. Record each candidate's source revision and build identity. When tracking candidates in Git, use immutable tags such as `v1.0.0-rc.1`. For a replacement, compare the RC numbers for that version numerically. Check remote tags and reserved numbers before allocating the next one. For example, follow `v1.0.0-rc.9` with `v1.0.0-rc.10`. Start a new version at `v1.0.1-rc.1` for the next patch.
2. Record the tested artifact's digest or the distribution service's build ID. If source or packaged contents change, allocate a new candidate and repeat affected checks.
3. Promote the exact validated artifact when the channel permits. If a package embeds a prerelease version that must change for publication, validate the final package separately.

Reserve GitHub Releases for stable versions. Point the stable tag at the exact revision used to build the published artifact, even if the default branch has advanced. Keep published versions and tags immutable. Ship corrections under a new version. Follow the project's authorization rules for tagging, distribution and publication.
