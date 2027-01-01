# Apple release versioning

Follow the project's release and distribution rules.

Before choosing a version, check the last public release for each platform in App Store Connect or the project's direct download channel. Match it to the recorded source and compare the proposed version and build. TestFlight availability and notarization alone do not establish a public release. If the history is unavailable or inconsistent, keep the recommendation provisional.

| Identity | Example | Purpose |
| --- | --- | --- |
| Marketing version | `1.0.0` | User-facing release, typically `MARKETING_VERSION` → `CFBundleShortVersionString` |
| Release candidate tag | `v1.0.0-rc.7` | Immutable Git tag for the commit used to build RC7 |
| Build number | `42` | Specific build, typically `CURRENT_PROJECT_VERSION` → `CFBundleVersion` |
| Stable release tag | `v1.0.0` | Git tag for the commit used to build the published version |

For new builds, use three numeric components (`X.Y.Z`) in the bundle and match the [version number in App Store Connect](https://developer.apple.com/help/glossary/version-number). Keep the `v` prefix and candidate suffixes in Git or release records. Preserve the exact version in historical evidence. For example, if an earlier build used `1.0`, reconcile any existing `v1.0` tag or release before creating `v1.0.0`.

For a replacement after `v1.0.0-rc.7`, use the next unused candidate tag (for example, `v1.0.0-rc.8`). Keep the marketing version at `1.0.0` and allocate a higher unused build number through the project's build system. Check the archived app and embedded targets on each platform. Record the source revision, bundle IDs, versions and build numbers. [Apple build identity](https://developer.apple.com/help/app-store-connect/manage-builds/upload-builds)

## Promote the tested build

- **TestFlight and App Store.** Choose an App Store eligible build if submission is planned. A TestFlight Internal Only build is limited to internal testing. Keep the same candidate tag, such as `v1.0.0-rc.7`, as the same eligible builds advance through internal and external testing. Record each stage privately. Verify the exact tested build for each platform before submission. Confirm public availability before recording `v1.0.0` on GitHub. [Choose a build to submit](https://developer.apple.com/help/app-store-connect/manage-builds/choose-a-build-to-submit/)
- **Direct macOS distribution.** Complete signing, notarization and applicable stapling before validating the final download. For ZIP distribution, package the stapled app, test the resulting ZIP and record its checksum. Publish those exact bytes after authorization. [Apple notarization guidance](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)
