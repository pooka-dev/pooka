# Desktop release

Prepare the signed macOS arm64 DMG and Windows x64 NSIS installer from the same stable tag. The app embeds the pinned VeilKit Python core and the Korean NER model. The installer runs without a system Python, Node.js, Office or Hancom installation. Claude Code and Codex connect to the user's installed CLI and account when the user chooses AI chat. [Current desktop behavior](specs/desktop-runtime.md) · [Release decision](adr/0013-local-xlsx-and-stable-release.md)

## Build and qualify each installer

1. Run **Production Release** to create the stable version, tag and GitHub draft. Use the existing version and draft when rerunning installer checks. If the tag exists and draft creation failed, create a draft for that exact tag with the prior release notes.
2. Check out that tag separately on both platforms. Prepare the pinned document tools and run the desktop build. Use the Mac signing script with its Developer ID and notarytool keychain profile. Build the Windows NSIS installer with the configured Windows signing identity. Keep the final, signed bytes for install and update testing.
3. Install the downloaded DMG into Applications on a clean Mac. On Windows, run the EXE and open the installed app. The **Local desktop installers** workflow also exercises the actual Windows installer in a temporary location. Test the final signed files on the supported OS versions. Include a network-disabled launch, local document editing, confirmation and reopening, upgrade from an existing profile, and recovery. Apply the Mac file format, reservation and document acceptance checks. [Mac acceptance](adr/0011-mac-release-scope.md)
4. On each installer, record the app version, source commit, OS build and installer SHA-256. Attach the files to the draft using the exact names below. Renaming preserves the installer bytes. Include the build's third-party notices and platform SBOMs.
5. Once the publishing workflow is on the default branch, run **Publish verified desktop stable** for the existing tag. The workflow checks both blobs against the receipts, validates signing, and checks the packaged build manifest against the Git tag. It then compares both hashes, the installer names and the platform inventories before publishing one release. GitHub repository variables are `POOKA_MACOS_TEAM_ID` and `POOKA_WINDOWS_CERT_SHA256`. A public download channel requires public read access to the release assets.

Build on a clean Git checkout so the installed runtime records the tag's source commit. On each signing host, scan the installed application directory to collect a CycloneDX inventory. Use the same Syft version for both platforms and the matching source name `pooka-macos-arm64` or `pooka-windows-x64`. For example, Syft 1.57.2 can scan the copied Mac app with `syft scan 'dir:/Applications/pooka.app' --source-name pooka-macos-arm64 --source-version "$APP_VERSION" -o cyclonedx-json=macos-sbom.json`. The checked-in notice also covers bundled binaries and weights that have no package-manager metadata. [Syft releases](https://github.com/anchore/syft/releases/tag/v1.57.2)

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

A failing platform leaves both stable files in the draft. A failed workflow can resume against the same draft and reuse a matching `SHA256SUMS`. Publish different signed bytes under a new stable version after requalifying both platforms.

## VeilKit distribution

`desktop/veilkit-lock.json` pins the source commit and Python version. The staged runtime records its wheel name and hash in `veilkit-bundle.json`. If an available public registry artifact replaces the source build, pin the registry hash and run the same detector and room vault interoperability checks. Python users install the VeilKit core from its release channel. [VeilKit release workflow](https://github.com/pooka-dev/veilkit-oss/blob/main/RELEASING.md)
