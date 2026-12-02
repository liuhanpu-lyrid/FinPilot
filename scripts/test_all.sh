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

cd "$ROOT/backend"
../venv/bin/pytest
../venv/bin/mypy app
cd "$ROOT"
./venv/bin/npm --prefix frontend test
./venv/bin/npm --prefix frontend run lint
./venv/bin/npm --prefix frontend run build
(
  cd "$ROOT/frontend"
  ../venv/bin/npm exec -- playwright install chromium
  ../venv/bin/npm exec -- playwright test --project=deterministic
)
