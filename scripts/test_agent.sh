#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PID_DIR="$(mktemp -d "${TMPDIR:-/tmp}/finpilot-test-pids.XXXXXX")"
export FINPILOT_TEST_PID_DIR="$PID_DIR"
export PATH="$ROOT/venv/bin:$PATH"
export FINPILOT_BENCH_CONCURRENCY="${FINPILOT_BENCH_CONCURRENCY:-1}"
export FINPILOT_BENCH_MAX_REQUESTS="${FINPILOT_BENCH_MAX_REQUESTS:-220}"
export FINPILOT_BENCH_MAX_USD="${FINPILOT_BENCH_MAX_USD:-2}"
export FINPILOT_BENCH_LABEL="${FINPILOT_BENCH_LABEL:-initial}"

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
../venv/bin/python scripts/check_provider.py
../venv/bin/python scripts/agent_benchmark.py
if [[ "${FINPILOT_E2E_REAL:-}" == "1" ]]; then
  (
    cd "$ROOT/frontend"
    ../venv/bin/npm exec -- playwright test --project=real
  )
fi
