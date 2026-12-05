# Desktop release

Prepare the signed macOS arm64 DMG and Windows x64 NSIS installer from the same stable tag. The app embeds the pinned VeilKit Python core and the Korean NER model. The installer runs without a system Python, Node.js, Office or Hancom installation. Claude Code and Codex connect to the user's installed CLI and account when the user chooses AI chat. [Current desktop behavior](specs/desktop-runtime.md) · [Release decision](adr/0013-local-xlsx-and-stable-release.md)

## Public download links

The private `pooka-dev/pooka` repo owns the source and acceptance evidence. The public `pooka-dev/pooka-downloads` repo archives the signed installers, SHA256SUMS and third-party notices for every stable tag. GitHub Releases serves each file up to its per-file limit of 2 GiB (exclusive). A landing page on GitHub Pages can use the same links as plain HTML anchors. Publishing changes the latest download without redeploying the page. [Distribution decision](adr/0014-public-desktop-downloads.md) · [GitHub Releases assets](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases) · [Latest asset links](https://docs.github.com/en/repositories/releasing-projects-on-github/linking-to-releases)

| Platform | Fixed link |
| --- | --- |
| macOS Apple Silicon | [pooka-macos-arm64.dmg](https://github.com/pooka-dev/pooka-downloads/releases/latest/download/pooka-macos-arm64.dmg) |
| Windows x64 | [pooka-windows-x64.exe](https://github.com/pooka-dev/pooka-downloads/releases/latest/download/pooka-windows-x64.exe) |
| Releases and checksums by version | [All stable releases](https://github.com/pooka-dev/pooka-downloads/releases) |

In the `pooka-dev` organization's **Installed GitHub Apps**, include `pooka-downloads` in the installation of the existing release app. The publisher uses `RELEASE_APP_ID` and `RELEASE_APP_PRIVATE_KEY` from the source repo to mint a short-lived `Contents: write` token for the download repo. The downloads repo needs an initial default branch so GitHub can create release tags. Its tags point to that repo. The private acceptance receipts tie each installer to its actual source commit. [GitHub App workflow authentication](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/making-authenticated-api-requests-with-a-github-app-in-a-github-actions-workflow)

## Build and qualify each installer

1. Run **Production Release** to create the stable version, tag and GitHub draft. Use the existing version and draft when rerunning installer checks. If the tag exists and draft creation failed, create a draft for that exact tag with the prior release notes.
2. Check out that tag separately on both platforms. Prepare the pinned document tools and run the desktop build. Use the Mac signing script with its Developer ID and notarytool keychain profile. Build the Windows NSIS installer with the configured Windows signing identity. Keep the final, signed bytes for install and update testing.
3. Install the downloaded DMG into Applications on a clean Mac. On Windows, run the EXE and open the installed app. The **Local desktop installers** workflow only installs the Windows installer silently in a temporary location and checks its version and source commit; it does not launch the app. Run the installed smoke (`npm --prefix desktop run test:smoke`) on each device. Test the final signed files on the supported OS versions. Include a network-disabled launch, local document editing, confirmation and reopening, upgrade from an existing profile, and recovery. Apply the Mac file format, reservation and document acceptance checks. [Device checklist and evidence commands](desktop-acceptance.md) · [Mac acceptance](adr/0011-mac-release-scope.md)
4. On each installer, record the app version, source commit, OS build and installer SHA-256. Attach the files to the draft using the exact names below. Renaming preserves the installer bytes. Include the build's third-party notices and platform SBOMs.
5. Once the publishing workflow is on the default branch, run **Publish verified desktop stable** for the existing tag. The workflow verifies both signatures, receipts, packaged identities and inventories. It archives the verified files in the source repo, then puts the same signed bytes under the fixed names in a public draft. After GitHub reports matching digests for both installers and the accompanying files, the workflow publishes the draft and marks it latest if its version is newer. The signing identity variables are `POOKA_MACOS_TEAM_ID` and `POOKA_WINDOWS_CERT_SHA256`.

Build on a clean Git checkout so the installed runtime records the tag's source commit. On each signing host, scan the installed application directory to collect a CycloneDX inventory. Use the same Syft version for both platforms and the matching source name `pooka-macos-arm64` or `pooka-windows-x64`. For example, Syft 1.57.2 can scan the copied Mac app with `syft scan 'dir:/Applications/pooka.app' --source-name pooka-macos-arm64 --source-version "$APP_VERSION" -o cyclonedx-json=macos-sbom.json`. The checked-in notice also covers bundled binaries and weights that have no package-manager metadata. [Syft releases](https://github.com/anchore/syft/releases/tag/v1.57.2)

For an unsigned test build of an existing tag, run **Local desktop installers** with `source_tag` set to the tag. The installer embeds that tag's source commit. With `harness: workflow` (default) the desktop runtime unit test comes from the workflow revision; with `harness: tag` it comes from the tag itself. Use `harness: tag` for an older tag whose app predates newer tests. A failed run attaches nothing.

## Usage statistics IDs

A release build that should offer opt-in usage statistics is packaged with `POOKA_ANALYTICS_MEASUREMENT_ID` (a GA4 `G-…` ID) and `POOKA_ANALYTICS_API_SECRET` (a Measurement Protocol API secret) in the environment. `stage.cjs` writes them to `runtime/analytics.json`; without both values the file is removed and the app neither shows the choice nor sends anything. The unsigned `-test` installers are built without them. [Usage statistics decision](adr/0022-opt-in-usage-statistics.md)

## Unsigned test installers on each stable release

Until the signing identities exist, every published stable release carries unsigned installers. Publishing a release with **Production Release** starts **Attach desktop installers** (`release-installers.yml`). It runs the **Local desktop installers** checks for the release tag on macOS and Windows with the tests in that tag (`harness: tag`), then attaches `pooka-VERSION-macos-arm64-test.dmg`, `pooka-VERSION-windows-x64-test.exe`, `SHA256SUMS-test` and `THIRD_PARTY_NOTICES.md`. It also adds a short install note to the release body once. The workflow runs after publication and does not hold or change the release itself. If a platform fails, the release keeps its notes and nothing is attached. Rerun the workflow for the same tag from **Actions → Attach desktop installers → Run workflow**. Reruns replace the test files. If a release's own unit test is out of date, choose `harness: workflow` to check the same tag with the tests of the branch the run uses.

- The workflow file must exist at the release tag. For a release created before it landed, run it manually with the tag.
- Canary pre-releases are skipped because their `package.json` still holds the previous stable version.
- The source repository is private, so only its members can download these files. Public downloads stay in `pooka-downloads` and remain signed-only.
- **Publish verified desktop stable** downloads only the exact signed names below, so the `-test` files never enter signature verification.

The [README](../README.md#install-the-desktop-app) explains the first-launch confirmation on macOS and Windows for these builds.

## Attachments

| Attachment | Content |
| --- | --- |
| `pooka-VERSION-macos-arm64.dmg` | Signed, notarized and stapled Mac DMG |
| `pooka-VERSION-windows-x64.exe` | Authenticode-signed Windows NSIS installer |
| `macos-acceptance.json` and `windows-acceptance.json` | Actual test results tied to the final installer |
| `macos-sbom.json` and `windows-sbom.json` | Inventory from each signing build |
| `THIRD_PARTY_NOTICES.md` | The notice file at the release tag |
| `SHA256SUMS` | Generated from the two verified installers |

Acceptance JSON includes `version` without the leading v, the full `commit`, `platform` (`macos` or `windows`), exact `asset` name, lowercase `sha256`, and the tested `osBuild`. Set `offlineInstall`, `update`, `recovery` and `documentRoundTrip` to true once the named checks pass. For macOS also record `macReleaseScope: true` once the existing Mac release requirements pass. Keep detailed per-machine evidence with the release records.

A failing platform leaves the public channel at its previous stable version. Rerun **Publish verified desktop stable** with the same tag to reuse a matching private `SHA256SUMS` and finish a partial public draft. If a public draft has a mismatched file or an incomplete upload, remove that attachment from the draft before rerunning. Published files are preserved by tag. To distribute different signed bytes, qualify both platforms under a new stable version.

## Check public installation and upgrade

1. In a browser signed out of GitHub, open both fixed links and match the installers to `SHA256SUMS` on the current release. Open the previous release tag and download its files separately.
2. On both supported platforms, use a signed installed version with a saved local profile. Choose **Check for updates** in the tray. Confirm that the dialog shows the newer version and **Download in browser** starts the installer download for the selected version and platform. Close the app before running the downloaded installer. Reopen and confirm that the existing profile and a saved document still open.
3. Check again on the new version and with networking disabled. The tray reports when there is no newer release or the request fails. [Desktop release contract tests](../desktop/release-channel.test.cjs) · [Publication tests](../.github/scripts/publish-desktop-release.test.mjs)

## VeilKit distribution

`desktop/veilkit-lock.json` pins the source commit and Python version. The staged runtime records its wheel name and hash in `veilkit-bundle.json`. If an available public registry artifact replaces the source build, pin the registry hash and run the same detector and room vault interoperability checks. Python users install the VeilKit core from its release channel. [VeilKit release workflow](https://github.com/pooka-dev/veilkit-oss/blob/main/RELEASING.md)

The desktop build selects the stable VeilKit pin by default. For a local candidate build, set `POOKA_VEILKIT_PIN=qualification` and point `POOKA_VEILKIT_SOURCE` to the local VeilKit Git checkout containing the commit in `desktop/veilkit-qualification-lock.json`. Staging verifies the candidate wheel's SHA-256 and writes the selected version to the desktop manifest. Run the standard desktop smoke test with the same pin to check the installed version. The signed release script explicitly selects the stable pin.

The Office repeat-value experiment uses `POOKA_VEILKIT_PIN=na-qualification` and its own commit and wheel SHA-256. Its wheel metadata also says `0.1.0`. Staging fetches the commit from the local Git object store, builds offline with the pinned setuptools version and checks the wheel before installing it. Desktop smoke checks the installed bundle manifest's commit and candidate wheel hash. Use a disposable profile when testing the candidate vault format. [Offline preparation and corpus checks](validation/office-repeat-values.md)
