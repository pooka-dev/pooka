#!/bin/bash
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

[[ "$(uname -s)" == Darwin && "$(uname -m)" == arm64 ]] || fail 'Use an Apple Silicon Mac.'
identity=${POOKA_MACOS_SIGNING_IDENTITY:-}
profile=${POOKA_MACOS_NOTARY_PROFILE:-}
[[ "$identity" =~ ^[[:xdigit:]]{40}$ ]] || fail 'Set POOKA_MACOS_SIGNING_IDENTITY to a Developer ID Application certificate SHA-1.'
[[ -n "$profile" ]] || fail 'Set POOKA_MACOS_NOTARY_PROFILE to a notarytool Keychain profile.'
identity=$(printf '%s' "$identity" | tr '[:lower:]' '[:upper:]')
/usr/bin/security find-identity -v -p codesigning | awk -v identity="$identity" '
  $2 == identity && /"Developer ID Application:/ { found = 1 }
  END { exit !found }
' || fail 'The specified Developer ID Application identity is unavailable in the Keychain search list.'
[[ "$(node -p 'process.arch')" == arm64 ]] || fail 'Use a native arm64 Node.js installation.'
/usr/bin/xcrun --find notarytool >/dev/null
/usr/bin/xcrun --find stapler >/dev/null

desktop=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=$(dirname -- "$desktop")
app_id=$(node -p 'require(process.argv[1]).build.appId' "$desktop/package.json")
mkdir -p "$desktop/dist"
output=$(mktemp -d "$desktop/dist/signed.XXXXXXXX")
printf 'Building signed release in %s\n' "$output"

# The signing host uses its Keychain. Do not pass unused credentials to build tools.
unset CSC_LINK CSC_KEY_PASSWORD CSC_KEYCHAIN CSC_NAME CSC_INSTALLER_LINK CSC_INSTALLER_KEY_PASSWORD
unset APPLE_ID APPLE_TEAM_ID APPLE_APP_SPECIFIC_PASSWORD APPLE_API_KEY APPLE_API_KEY_ID APPLE_API_ISSUER
make -C "$repo" officecli kordoc
npm --prefix "$repo/frontend" ci
npm --prefix "$repo/frontend" run build
npm --prefix "$desktop" ci
CSC_NAME="$identity" CSC_IDENTITY_AUTO_DISCOVERY=false POOKA_VEILKIT_PIN=release POOKA_DESKTOP_BUNDLE_ARCHIFY=0 \
  npm --prefix "$desktop" run package -- --mac dmg --arm64 \
  -c.mac.type=distribution -c.mac.forceCodeSigning=true -c.mac.notarize=false \
  -c.dmg.sign=false -c.dmg.writeUpdateInfo=false "-c.directories.output=$output"

images=("$output"/*.dmg)
[[ ${#images[@]} -eq 1 && -f "${images[0]}" ]] || fail 'Expected one fresh disk image.'
image=${images[0]}
app="$output/mac-arm64/pooka.app"
runtime="$app/Contents/Resources/runtime"
requirement="=certificate leaf = H\"$identity\""
verify_identity() {
  /usr/bin/codesign --verify --strict --all-architectures -R "$requirement" "$@"
}

/usr/bin/codesign --verify --deep --strict --all-architectures "$app"
verify_identity "$app" "$runtime/node" "$runtime/python/bin/python3.12" \
  "$runtime/python/lib/libpython3.12.dylib" "$runtime/backend/.bin/officecli"
if [[ -x /usr/bin/syspolicy_check ]]; then
  /usr/bin/syspolicy_check notary-submission "$app"
fi
/usr/bin/codesign --sign "$identity" --timestamp --identifier "$app_id.dmg" "$image"
verify_identity "$image"

# Submit the outer distribution container once and retain the response with the build.
receipt="$output/notarization.json"
/usr/bin/xcrun notarytool submit "$image" --keychain-profile "$profile" \
  --wait --output-format json > "$receipt" || fail "Apple notarization submission failed. See $receipt"
status=$(/usr/bin/plutil -extract status raw -o - "$receipt")
[[ "$status" == Accepted ]] || fail "Apple notarization did not return Accepted. See $receipt"
/usr/bin/xcrun stapler staple "$image"
/usr/bin/xcrun stapler validate "$image"
verify_identity "$image"
/usr/bin/hdiutil verify "$image"
/usr/sbin/spctl --assess --type open --context context:primary-signature --verbose=2 "$image"

mount=$(mktemp -d "$output/mount.XXXXXXXX")
mounted=false
detach() {
  if "$mounted"; then
    /usr/bin/hdiutil detach "$mount" || { sleep 2; /usr/bin/hdiutil detach "$mount"; } || return 1
    mounted=false
  fi
  rmdir "$mount"
}
trap detach EXIT
/usr/bin/hdiutil attach "$image" -mountpoint "$mount" -nobrowse -readonly
mounted=true
app="$mount/pooka.app"
executable="$app/Contents/MacOS/pooka"
runtime="$app/Contents/Resources/runtime"
/usr/bin/codesign --verify --deep --strict --all-architectures "$app"
verify_identity "$app"
/usr/bin/lipo "$executable" -verify_arch arm64
cmp "$repo/THIRD_PARTY_NOTICES.md" "$runtime/THIRD_PARTY_NOTICES.md"
[[ ! -e "$runtime/backend/.bin/archify" ]] || fail 'Archify runtime is present in the release image.'
"$runtime/python/bin/python3" -I -c 'from importlib.util import find_spec; assert not find_spec("pip") and not find_spec("ensurepip")'
POOKA_SMOKE_SOURCE=0 POOKA_SMOKE_EXECUTABLE="$executable" npm --prefix "$desktop" run test:smoke
detach
trap - EXIT

cd "$output"
cp "$repo/THIRD_PARTY_NOTICES.md" .
/usr/bin/shasum -a 256 "${image##*/}" > SHA256SUMS
printf 'Verified installer and SHA256SUMS in %s\n' "$output"
