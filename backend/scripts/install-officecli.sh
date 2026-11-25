#!/usr/bin/env sh
# Download a pinned OfficeCLI release binary into a project-local directory.
#
# Unlike OfficeCLI's own install.sh this script never touches your PATH, never
# installs agent skills into ~/.claude / ~/.cursor, and always verifies the
# release SHA256SUMS. It is used by `make officecli` and by backend/Dockerfile.
#
# Usage:
#   backend/scripts/install-officecli.sh [DEST_DIR]   # default: backend/.bin
#   OFFICECLI_VERSION=v1.0.163 backend/scripts/install-officecli.sh /usr/local/bin
#   OFFICECLI_ASSET=officecli-linux-x64 backend/scripts/install-officecli.sh /opt/bin
#
# OfficeCLI is Apache-2.0 licensed: https://github.com/iOfficeAI/OfficeCLI
set -eu

VERSION="${OFFICECLI_VERSION:-v1.0.163}"
REPO="iOfficeAI/OfficeCLI"
DEST_DIR="${1:-$(cd "$(dirname "$0")/.." && pwd)/.bin}"
BASE="https://github.com/$REPO/releases/download/$VERSION"

if [ -z "${OFFICECLI_ASSET:-}" ]; then
    OS=$(uname -s | tr '[:upper:]' '[:lower:]')
    ARCH=$(uname -m)
    case "$OS" in
        darwin)
            case "$ARCH" in
                arm64) OFFICECLI_ASSET="officecli-mac-arm64" ;;
                x86_64) OFFICECLI_ASSET="officecli-mac-x64" ;;
                *) echo "Unsupported macOS architecture: $ARCH" >&2; exit 1 ;;
            esac ;;
        mingw*|msys*|cygwin*)
            case "$ARCH" in
                x86_64|amd64) OFFICECLI_ASSET="officecli-win-x64.exe" ;;
                arm64|aarch64) OFFICECLI_ASSET="officecli-win-arm64.exe" ;;
                *) echo "Unsupported Windows architecture: $ARCH" >&2; exit 1 ;;
            esac ;;
        linux)
            LIBC=""
            if [ -f /etc/alpine-release ]; then LIBC="alpine-"; fi
            case "$ARCH" in
                x86_64|amd64) OFFICECLI_ASSET="officecli-linux-${LIBC}x64" ;;
                aarch64|arm64) OFFICECLI_ASSET="officecli-linux-${LIBC}arm64" ;;
                *) echo "Unsupported Linux architecture: $ARCH" >&2; exit 1 ;;
            esac ;;
        *) echo "Unsupported OS: $OS (download manually from https://github.com/$REPO/releases)" >&2; exit 1 ;;
    esac
fi

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

echo "Downloading OfficeCLI $VERSION ($OFFICECLI_ASSET)..."
curl -fsSL --retry 3 -o "$TMP/officecli" "$BASE/$OFFICECLI_ASSET"
curl -fsSL --retry 3 -o "$TMP/SHA256SUMS" "$BASE/SHA256SUMS"

EXPECTED=$(awk -v a="$OFFICECLI_ASSET" '$2 == a { print $1; exit }' "$TMP/SHA256SUMS")
if [ -z "$EXPECTED" ]; then
    echo "No checksum for $OFFICECLI_ASSET in SHA256SUMS" >&2
    exit 1
fi
if command -v sha256sum >/dev/null 2>&1; then
    ACTUAL=$(sha256sum "$TMP/officecli" | awk '{print $1}')
else
    ACTUAL=$(shasum -a 256 "$TMP/officecli" | awk '{print $1}')
fi
if [ "$EXPECTED" != "$ACTUAL" ]; then
    echo "Checksum mismatch for $OFFICECLI_ASSET: expected $EXPECTED, got $ACTUAL" >&2
    exit 1
fi

mkdir -p "$DEST_DIR"
chmod +x "$TMP/officecli"
if [ "$(uname -s)" = "Darwin" ]; then
    xattr -d com.apple.quarantine "$TMP/officecli" 2>/dev/null || true
    codesign -v --strict "$TMP/officecli" 2>/dev/null || codesign -s - -f "$TMP/officecli" 2>/dev/null || true
fi
case "$OFFICECLI_ASSET" in
    *.exe) TARGET=officecli.exe ;;
    *) TARGET=officecli ;;
esac
mv -f "$TMP/officecli" "$DEST_DIR/$TARGET"
echo "Installed $DEST_DIR/$TARGET ($VERSION, sha256 verified)"
