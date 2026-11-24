#!/usr/bin/env sh
# Download a pinned Archify package (https://github.com/tt-a1i/archify,
# Apache-2.0) into a project-local directory.
#
# The agent's `diagram` tool runs `node <dir>/archify/bin/archify.mjs`; no
# agent skills are installed anywhere and nothing touches your PATH. Used by
# `make archify` and backend/Dockerfile. Requires curl and python3 (unzip).
#
# Usage:
#   backend/scripts/install-archify.sh [DEST_DIR]      # default: backend/.bin
#   → DEST_DIR/archify/bin/archify.mjs
set -eu

VERSION="3.3.0"
COMMIT="af3aaf3c36762f2afb62a4a09533f6c7273b07e5"   # tag v3.3.0
SHA256="00e4ff53267aee7dabf22ed333360cd3e380db20271a50264ae146ee25cf2538"
URL="https://raw.githubusercontent.com/tt-a1i/archify/$COMMIT/archify.zip"
DEST_DIR="${1:-$(cd "$(dirname "$0")/.." && pwd)/.bin}"

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

echo "Downloading Archify $VERSION..."
curl -fsSL --retry 3 -o "$TMP/archify.zip" "$URL"
if command -v sha256sum >/dev/null 2>&1; then
    ACTUAL=$(sha256sum "$TMP/archify.zip" | awk '{print $1}')
else
    ACTUAL=$(shasum -a 256 "$TMP/archify.zip" | awk '{print $1}')
fi
if [ "$ACTUAL" != "$SHA256" ]; then
    echo "Checksum mismatch for archify.zip: expected $SHA256, got $ACTUAL" >&2
    exit 1
fi

python3 -m zipfile -e "$TMP/archify.zip" "$TMP/unpacked"
test -f "$TMP/unpacked/archify/bin/archify.mjs" || { echo "Unexpected archive layout" >&2; exit 1; }

mkdir -p "$DEST_DIR"
rm -rf "$DEST_DIR/archify"
mv "$TMP/unpacked/archify" "$DEST_DIR/archify"
echo "Installed $DEST_DIR/archify ($VERSION, sha256 verified)"
