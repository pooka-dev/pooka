#!/bin/sh
set -eu
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH='' cd -- "$here/../.." && pwd)
out="$here/out"
app="$out/POOKA WebKit.app"

mkdir -p "$out"
work=$(mktemp -d "$out/build.XXXXXX")
trap 'rm -rf -- "$work"' EXIT HUP INT TERM
candidate="$work/POOKA WebKit.app"
mkdir -p "$candidate/Contents/MacOS" "$candidate/Contents/Resources"
xcrun swiftc -O -target arm64-apple-macos14.0 "$here"/*.swift \
  -o "$candidate/Contents/MacOS/pooka-webkit"
cp "$here/Info.plist" "$candidate/Contents/Info.plist"
version=$(node -p 'require(process.argv[1]).version' "$root/desktop/package.json")
core=${version%%-*}
build_number=${POOKA_BUILD_NUMBER:-$core}
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $core" "$candidate/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Set :CFBundleVersion $build_number" "$candidate/Contents/Info.plist"
POOKA_STAGE_WEBKIT=1 node "$root/desktop/stage.cjs"
mv "$out/stage" "$candidate/Contents/Resources/runtime"
cp "$root/desktop/native-messages.json" "$candidate/Contents/Resources/runtime/"
codesign --force --sign - "$candidate"
if [ -d "$app" ]; then mv "$app" "$work/previous.app"; fi
mv "$candidate" "$app"
printf '%s\n' "$app"
