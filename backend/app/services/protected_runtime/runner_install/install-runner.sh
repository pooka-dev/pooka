#!/bin/sh
# Install a POOKA chat runner with its vendor's official installer.
# Usage: sh install-runner.sh claude|codex|agy|ego-lite
set -eu

note="관리자 권한은 필요하지 않습니다."
case "${1:-}" in
  claude) name="Claude Code"; url="https://claude.ai/install.sh"; shell=bash; bin=claude ;;
  codex) name="Codex CLI"; url="https://chatgpt.com/codex/install.sh"; shell=sh; bin=codex ;;
  agy) name="Antigravity CLI"; url="https://antigravity.google/cli/install.sh"; shell=bash; bin=agy ;;
  ego-lite)
    name="ego lite"; shell=sh; bin=ego-browser
    url="https://raw.githubusercontent.com/citrolabs/ego-lite/main/skills/ego-browser/scripts/install.sh"
    note="응용 프로그램 폴더에 쓸 수 없으면 macOS 암호를 묻습니다. 설치가 끝나면 ego lite가 열립니다."
    if [ "$(uname -s)" != "Darwin" ]; then
      echo "ego lite 설치 스크립트는 macOS 전용입니다. https://lite.ego.app/ 에서 내려받으세요." >&2
      exit 1
    fi
    ;;
  *) echo "usage: sh $0 claude|codex|agy|ego-lite" >&2; exit 2 ;;
esac

echo "POOKA · $name 설치"
echo
echo "공식 설치 명령을 실행합니다. $note"
echo "  curl -fsSL $url | $shell"
echo
if ! command -v curl >/dev/null 2>&1; then
  echo "curl을 찾지 못했습니다. curl을 설치한 뒤 다시 시도하세요." >&2
  exit 1
fi
printf "계속하려면 Enter, 취소하려면 Ctrl+C를 누르세요: "
read -r _

if ! installer=$(curl -fsSL "$url"); then
  echo "설치 스크립트를 내려받지 못했습니다. 네트워크 연결을 확인한 뒤 다시 시도하세요." >&2
  exit 1
fi
printf '%s\n' "$installer" | "$shell"

PATH="$HOME/.local/bin:$PATH"
echo
if [ "$bin" = ego-browser ] && ! command -v "$bin" >/dev/null 2>&1; then
  echo "열린 ego lite 창에서 첫 설정을 마치면 ego-browser 명령이 등록됩니다."
  echo "설정을 마친 뒤 이 창을 닫고 POOKA로 돌아가세요. POOKA가 자동으로 다시 점검합니다."
elif command -v "$bin" >/dev/null 2>&1; then
  echo "$name $("$bin" --version 2>/dev/null | head -n 1) 설치를 확인했습니다."
  echo "이 창을 닫고 POOKA로 돌아가세요. POOKA가 자동으로 다시 점검합니다."
else
  echo "설치는 끝났지만 $bin 명령을 찾지 못했습니다. 새 터미널을 열어 '$bin --version'을 확인한 뒤"
  echo "POOKA에서 다시 점검을 누르세요."
fi
