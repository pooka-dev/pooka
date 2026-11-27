#!/usr/bin/env bash
# Real-account E2E for the subscription CLI chat privacy round trip (task 261126_021, NAT-07).
#
# Sends synthetic turns through the installed, logged-in Claude Code and Codex CLIs.
# Every CLI call passes through a recording wrapper ("tap") so the report can compare
# what the CLI received, what it returned and what the app showed and saved.
#
# Usage: scripts/e2e/cli-pii-roundtrip.sh [playwright args...]
# Requires: logged-in `claude` (>= 2.1.280) and Codex, frontend node_modules, ports 3000/8000 free.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
RUN="$ROOT/.e2e-evidence/cli-pii/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$RUN"/{bin,tap,screens,data/media,logs}

for port in 3000 8000; do
  if lsof -nP -iTCP:$port -sTCP:LISTEN >/dev/null 2>&1; then
    echo "port $port is in use; stop that server first" >&2
    exit 1
  fi
done

# Resolve the real binaries before the wrappers join PATH.
real_claude=$(cd "$ROOT/backend" && uv run python -c \
  "from pathlib import Path; from app.services.protected_runtime.executables import resolve_cli; print(Path(resolve_cli('claude')).resolve())")
real_codex=$(cd "$ROOT/backend" && uv run python -c \
  "from pathlib import Path; from app.services.protected_runtime.executables import resolve_cli; print(Path(resolve_cli('codex')).resolve())")

# The app passes the CLI a reduced environment, so paths are fixed in each wrapper.
# uvicorn's uvloop hands the child non-blocking pipes. tee drops data on EAGAIN, so the
# wrapper restores blocking mode on its own pipe ends first. The real CLI gets private pipes
# for all three streams, because it would switch a shared stderr back to non-blocking.
python=$(command -v python3)
for name in claude codex; do
  real_var="real_$name"
  cat >"$RUN/bin/$name" <<EOF
#!/bin/bash
d="$RUN/tap/\$(date +%Y%m%d-%H%M%S)-\$\$-$name"
mkdir -p "\$d"
printf '%s\n' "\$@" >"\$d/args"
"$python" -c 'import os
for fd in (0, 1, 2):
    try:
        os.set_blocking(fd, True)
    except OSError:
        pass'
tee "\$d/stdin" | "${!real_var}" "\$@" 2> >(tee "\$d/stderr" >&2) | tee "\$d/stdout"
status=("\${PIPESTATUS[@]}")
wait
echo "\${status[1]}" >"\$d/exit"
exit "\${status[1]}"
EOF
  chmod +x "$RUN/bin/$name"
done
{
  echo "claude: $real_claude ($("$real_claude" --version 2>/dev/null | head -1))"
  echo "codex: $real_codex ($("$real_codex" --version 2>/dev/null | head -1))"
  echo "platform: $(sw_vers -productVersion 2>/dev/null) $(uname -m)"
} >"$RUN/versions.txt"

export SQLITE_DB_PATH="$RUN/data/pooka.sqlite3"
export MEDIA_DIR="$RUN/data/media"
(cd "$ROOT/backend" && uv run pooka db upgrade) >"$RUN/logs/db.log" 2>&1

cleanup() {
  [[ -n "${backend_pid:-}" ]] && kill "$backend_pid" 2>/dev/null || true
  [[ -n "${frontend_pid:-}" ]] && kill "$frontend_pid" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT

(cd "$ROOT/backend" && PATH="$RUN/bin:$PATH" exec uv run pooka server run --port 8000) \
  >"$RUN/logs/backend.log" 2>&1 &
backend_pid=$!
(cd "$ROOT/frontend" && exec npm run dev) >"$RUN/logs/frontend.log" 2>&1 &
frontend_pid=$!

for _ in $(seq 1 120); do
  if curl -fsS http://127.0.0.1:8000/api/v1/health >/dev/null 2>&1 \
    && curl -fsS -o /dev/null http://127.0.0.1:3000/ 2>/dev/null; then
    break
  fi
  sleep 1
done

set +e
(cd "$ROOT/frontend" && POOKA_REAL_CLI=1 POOKA_E2E_EVIDENCE="$RUN" \
  npx playwright test e2e/cli-pii-roundtrip.spec.ts --project=chromium --no-deps --workers=1 \
  --reporter=list "$@") 2>&1 | tee "$RUN/logs/playwright.log"
status=${PIPESTATUS[0]}
set -e

(cd "$ROOT/backend" && PYTHONPATH="$ROOT/backend" uv run python "$ROOT/scripts/e2e/cli_pii_report.py" "$RUN") \
  | tee "$RUN/logs/report.log"
echo "evidence: $RUN"
exit "$status"
