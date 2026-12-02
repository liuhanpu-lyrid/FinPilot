#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PID_DIR="$(mktemp -d "${TMPDIR:-/tmp}/finpilot-test-pids.XXXXXX")"
export FINPILOT_TEST_PID_DIR="$PID_DIR"
export PATH="$ROOT/venv/bin:$PATH"

cleanup() {
  if [[ -d "$PID_DIR" ]]; then
    for pid_file in "$PID_DIR"/*.pid; do
      [[ -e "$pid_file" ]] || continue
      pid="$(cat "$pid_file")"
      kill "$pid" 2>/dev/null || true
    done
    rm -rf "$PID_DIR"
  fi
}
trap cleanup EXIT

if [[ -x "$ROOT/venv/bin/pytest" ]]; then
  PYTEST="$ROOT/venv/bin/pytest"
  MYPY="$ROOT/venv/bin/mypy"
else
  PYTEST="pytest"
  MYPY="mypy"
fi
if [[ -x "$ROOT/venv/bin/npm" ]]; then
  NPM="$ROOT/venv/bin/npm"
else
  NPM="npm"
fi

cd "$ROOT/backend"
"$PYTEST"
"$MYPY" app
cd "$ROOT"
"$NPM" --prefix frontend test
"$NPM" --prefix frontend run lint
"$NPM" --prefix frontend run build
(
  cd "$ROOT/frontend"
  "$NPM" exec -- playwright install chromium
  "$NPM" exec -- playwright test --project=deterministic
)
