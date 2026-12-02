"""Measure CSV preview and dashboard latency on a temporary ledger.

Run from the repository root:

    ./venv/bin/python backend/scripts/perf_local.py

The script writes only under a temporary directory. It does not open
backend/data/finpilot.db. Targets come from plan.md: a 1,000-row preview
under 5 seconds, and dashboard overview under 1 second for 200 and 1,000 rows.
A missed target is reported in the JSON and does not by itself fail the process.
"""

from __future__ import annotations

import json
import os
import platform
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
TEMP = Path(tempfile.mkdtemp(prefix="finpilot-perf-"))
os.environ["FINPILOT_DATABASE_URL"] = f"sqlite:///{TEMP / 'perf.db'}"
os.environ["FINPILOT_ENV"] = "test"
os.environ["FINPILOT_LLM_PROVIDER"] = "deepseek"
os.environ["FINPILOT_LLM_API_KEY"] = ""
os.environ["FINPILOT_ALLOWED_HOSTS"] = "localhost,127.0.0.1,testserver"
os.environ["FINPILOT_FIXED_TODAY"] = "2026-12-02"

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.clock import FixedClock, set_clock  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.database import reset_engine  # noqa: E402
from app.main import create_app  # noqa: E402


def csv_text(count: int) -> str:
    lines = ["date,description,merchant,amount,external_id,kind,refund_reference"]
    for index in range(count):
        lines.append(f"2026-11-15,Perf row {index},Cafe,-1.00,PERF{index},expense,")
    return "\n".join(lines) + "\n"


def prepare() -> TestClient:
    path = TEMP / f"perf-{time.time_ns()}.db"
    os.environ["FINPILOT_DATABASE_URL"] = f"sqlite:///{path}"
    os.chdir(ROOT / "backend")
    get_settings.cache_clear()
    reset_engine()
    set_clock(FixedClock(datetime(2026, 12, 2, 4, 0, tzinfo=timezone.utc)))
    command.upgrade(Config(str(ROOT / "backend" / "alembic.ini")), "head")
    return TestClient(create_app())


def account_id(client: TestClient) -> str:
    response = client.post(
        "/api/v1/accounts",
        json={
            "name": "Perf Bank",
            "type": "bank",
            "opening_balance_cents": 0,
            "opening_balance_date": "2026-07-31",
        },
    )
    response.raise_for_status()
    return str(response.json()["id"])


def post_preview(client: TestClient, ledger_account: str, count: int) -> tuple[float, dict[str, object]]:
    started = time.perf_counter()
    response = client.post(
        "/api/v1/imports/preview",
        data={
            "account_id": ledger_account,
            "date_column": "date",
            "description_column": "description",
            "amount_column": "amount",
            "merchant_column": "merchant",
            "external_id_column": "external_id",
            "kind_column": "kind",
            "refund_reference_column": "refund_reference",
        },
        files={"file": (f"perf-{count}.csv", csv_text(count).encode("utf-8"), "text/csv")},
    )
    elapsed = time.perf_counter() - started
    response.raise_for_status()
    body = response.json()
    if not isinstance(body, dict):
        raise RuntimeError("preview did not return an object")
    return elapsed, body


def commit_and_time_dashboard(count: int) -> dict[str, object]:
    with prepare() as client:
        ledger_account = account_id(client)
        _preview_seconds, preview = post_preview(client, ledger_account, count)
        started_commit = time.perf_counter()
        committed = client.post(f"/api/v1/imports/{preview['id']}/commit", json={"confirm": True})
        commit_seconds = time.perf_counter() - started_commit
        committed.raise_for_status()
        started = time.perf_counter()
        overview = client.get("/api/v1/dashboard/overview", params={"month": "2026-11"})
        dashboard_seconds = time.perf_counter() - started
        overview.raise_for_status()
        body = overview.json()
        return {
            "rows": count,
            "commit_seconds": round(commit_seconds, 4),
            "dashboard_seconds": round(dashboard_seconds, 4),
            "dashboard_under_1s": dashboard_seconds < 1,
            "gross_expense_cents": body["gross_expense_cents"],
        }


def main() -> None:
    with prepare() as client:
        ledger_account = account_id(client)
        preview_seconds, preview = post_preview(client, ledger_account, 1000)
        posted = client.get("/api/v1/transactions", params={"page_size": 1})
        posted.raise_for_status()
        if int(posted.json()["total"]) != 0:
            raise RuntimeError("preview changed the ledger")
    report = {
        "measured_on": datetime.now(timezone.utc).isoformat(),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
        "preview_1000_seconds": round(preview_seconds, 4),
        "preview_1000_under_5s": preview_seconds < 5,
        "preview_total_rows": preview.get("total_rows"),
        "dashboard_200": commit_and_time_dashboard(200),
        "dashboard_1000": commit_and_time_dashboard(1000),
        "targets": {
            "preview_1000_rows": "under 5 seconds",
            "dashboard_200_to_1000_rows": "under 1 second",
        },
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
