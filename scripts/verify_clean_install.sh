#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEST="$(mktemp -d "${TMPDIR:-/tmp}/finpilot-clean.XXXXXX")"

cleanup() {
  rm -rf "$DEST"
}
trap cleanup EXIT

if [[ -x /opt/homebrew/bin/python3.11 ]]; then
  PYTHON_BIN=/opt/homebrew/bin/python3.11
elif command -v python3.11 >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python3.11)"
else
  echo "Python 3.11 is required for a clean install check." >&2
  exit 1
fi

mkdir -p "$DEST"
git -C "$ROOT" ls-files -z | rsync -a --files-from=- --from0 "$ROOT/" "$DEST/"
for forbidden in plan.md docs/PRD.md docs/PROGRESS.md docs/HANDOFF.md docs/delivery/SLIDES.md docs/delivery/REFLECTION.md .cursor; do
  if [[ -e "$DEST/$forbidden" ]]; then
    echo "clean tree contains $forbidden" >&2
    exit 1
  fi
done

"$PYTHON_BIN" -m venv "$DEST/venv"
"$DEST/venv/bin/python" -m pip install -r "$DEST/backend/requirements.txt"

(
  cd "$DEST/backend"
  export FINPILOT_DATABASE_URL="sqlite:///$DEST/clean.db"
  export FINPILOT_ENV=test
  export FINPILOT_LLM_API_KEY=
  ../venv/bin/alembic upgrade head
  ../venv/bin/python - <<'PY'
import os
import sqlite3

path = os.environ["FINPILOT_DATABASE_URL"].removeprefix("sqlite:///")
connection = sqlite3.connect(path)
version = connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
print(f"migration {version}")
if version != "0006_agent":
    raise SystemExit(f"expected 0006_agent, got {version}")
PY
  ../venv/bin/python -m pytest --collect-only -q
)

echo "Clean install verification passed."
