# Apple release versioning

Follow the project's release and distribution rules. Keep these values distinct.

| Identity | Example | Purpose |
| --- | --- | --- |
| Marketing version | `1.0` | User-facing release, typically `MARKETING_VERSION` → `CFBundleShortVersionString` |
| Build number | `42` | Specific build, typically `CURRENT_PROJECT_VERSION` → `CFBundleVersion` |
| Git tag | `v1.0.0` | Project-defined release label |

Preserve the exact marketing version in the bundle and App Store Connect. A project can map Apple version `1.0` to Git tag `v1.0.0`. Keep candidate suffixes in Git or release records.

For a replacement candidate, keep the intended marketing version and allocate a higher unused build number through the project's existing build system. Check the archived app and embedded targets on each platform. Record the source revision, bundle IDs, versions and build numbers. [Apple build identity](https://developer.apple.com/help/app-store-connect/manage-builds/upload-builds)

## Promote the tested build

- **TestFlight and App Store.** Choose an App Store eligible build if submission is planned. A TestFlight Internal Only build is limited to internal testing. Select the exact tested build for each platform and verify its identity before submission. [Choose a build to submit](https://developer.apple.com/help/app-store-connect/manage-builds/choose-a-build-to-submit/)
- **Direct macOS distribution.** Complete signing, notarization and applicable stapling before validating the final download. For ZIP distribution, package the stapled app, test the resulting ZIP and record its checksum. Publish those exact bytes after authorization. [Apple notarization guidance](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)
