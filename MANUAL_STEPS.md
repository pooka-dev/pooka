# Local setup for pooka

## First run

1. Copy `backend/.env.example` to `backend/.env` if it does not exist.
2. Set `SECRET_KEY` and `API_KEY` to locally generated values. Generate each with
   `openssl rand -hex 32`.
3. Run `make db-upgrade` to initialize the SQLite file. Run `make create-admin`
   to create the local sign-in account.
4. Start the backend and UI using the [local operation guide](docs/deploy.md).

## Optional model configuration

`make run-demo` uses a scripted model. Chat uses the Claude Code, Codex or Antigravity CLI
signed in on this computer, or a provider API key connected in the desktop app; no key goes in `.env`
([chat runtime](ENV_VARS.md#llm--ai)). Optional document inference uses the
`DOCUMENT_*` settings in
[document proposal runtime](ENV_VARS.md#document-proposal-runtime).

## After updating

Run `make db-upgrade` and verify the [backend readiness endpoint](http://127.0.0.1:8000/api/v1/health/ready)
and login from the [local UI](http://127.0.0.1:3000).

## First public desktop release

- [ ] Add `pooka-downloads` to the existing release GitHub App's repository access
  in the `pooka-dev` organization. The app needs `Contents: Read and write` for
  the download repository. [Organization GitHub Apps](https://github.com/organizations/pooka-dev/settings/installations)
- [ ] On macOS, use an existing Apple Developer Program team or enroll. Prepare a
  Developer ID Application certificate and a `notarytool` Keychain profile.
  Add the team's 10-character ID as `POOKA_MACOS_TEAM_ID` in the source repo's
  Actions variables. [Apple Developer ID](https://developer.apple.com/developer-id/) · [Actions variables](https://github.com/pooka-dev/pooka/settings/variables/actions)
- [ ] On Windows, prepare an Authenticode code-signing certificate or service.
  Add the signing certificate's SHA-256 fingerprint as `POOKA_WINDOWS_CERT_SHA256`
  in the source repo's Actions variables. [Actions variables](https://github.com/pooka-dev/pooka/settings/variables/actions)
- [ ] Merge the download changes into `develop` and run **Production Release**
  from a canary that includes them. It creates the stable tag and publishes the
  GitHub Release directly.
- [ ] Build the Mac DMG and Windows EXE from that tag. Sign both installers,
  notarize and staple the DMG, and test both final files. Attach the installers,
  acceptance records, inventories, and notices to that stable release.
  [Build and acceptance details](docs/desktop-release.md#build-and-qualify-each-installer)
- [ ] Run **Publish verified desktop stable** for the tag. After publication,
  open both fixed download links while signed out of GitHub and compare the
  downloaded files with the public checksums. [Fixed download links](docs/desktop-release.md#public-download-links)
