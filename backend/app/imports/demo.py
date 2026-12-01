import csv
import io
import random
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.errors import AppError
from app.imports.service import commit_batch, create_preview
from app.services.coverage import confirm_elapsed_applicable_months
from app.models.ledger import Transaction
from app.services.ledger import create_account
from app.services.seed import DEFAULT_USER_ID

DEMO_SEED = 2026
CLEAN_HEADERS = ["date", "description", "merchant", "amount", "external_id", "kind", "refund_reference"]


def _month_after(month_start: date) -> date:
    if month_start.month == 12:
        return date(month_start.year + 1, 1, 1)
    return date(month_start.year, month_start.month + 1, 1)


def _parse_cents(value: str) -> int:
    negative = value.startswith("-")
    whole, fraction = value.removeprefix("-").split(".")
    cents = int(whole) * 100 + int(fraction)
    return -cents if negative else cents


def _assert_demo_refunds(rows: list[dict[str, str]]) -> None:
    by_external = {item["external_id"]: item for item in rows}
    refunds = [item for item in rows if item["kind"] == "refund"]
    if not refunds:
        raise RuntimeError("Demo generator produced no refunds")
    cross_month = False
    for item in refunds:
        original = by_external.get(item["refund_reference"])
        if original is None or original["kind"] != "expense":
            raise RuntimeError("Demo refund does not reference an expense")
        if item["date"] < original["date"]:
            raise RuntimeError("Demo refund precedes its expense")
        refund_cents = _parse_cents(item["amount"])
        expense_cents = _parse_cents(original["amount"])
        if refund_cents <= 0 or expense_cents >= 0 or refund_cents > abs(expense_cents):
            raise RuntimeError("Demo refund amount is outside the original expense")
        if item["date"][:7] != original["date"][:7]:
            cross_month = True
    if not cross_month:
        raise RuntimeError("Demo generator produced no cross-month refund")


def ended_month_starts(as_of: date, count: int = 4) -> list[date]:
    year = as_of.year
    month = as_of.month - 1
    if month == 0:
        month = 12
        year -= 1
    months: list[date] = []
    for _ in range(count):
        months.append(date(year, month, 1))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    return list(reversed(months))


def _money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    absolute = abs(cents)
    return f"{sign}{absolute // 100}.{absolute % 100:02d}"


def build_demo_rows(as_of: date, seed: int = DEMO_SEED) -> list[dict[str, str]]:
    rng = random.Random(seed)
    months = ended_month_starts(as_of, 4)
    rows: list[dict[str, str]] = []
    sequence = 1
    refunds: list[tuple[str, date, int]] = []
    expense_templates = [
        ("Landlord", "Apartment rent", -600000, "expense"),
        ("Wellcome", "Groceries", -32050, "expense"),
        ("ParknShop", "Weekly groceries", -25000, "expense"),
        ("Campus Cafe", "Lunch", -8500, "expense"),
        ("Starbucks", "Coffee", -4200, "expense"),
        ("MTR", "MTR fare", -4500, "expense"),
        ("Netflix", "Monthly subscription", -9800, "expense"),
        ("University", "Tuition instalment", -150000, "expense"),
        ("Unknown Kiosk", "Miscellaneous purchase", -3000, "expense"),
    ]
    for month_start in months:
        year, month = month_start.year, month_start.month
        rows.append(_row(date(year, month, 1), "Monthly salary", "Employer payroll", 1500000, sequence, "income", ""))
        sequence += 1
        rows.append(_row(date(year, month, 2), "Monthly allowance", "Family allowance", 300000, sequence, "income", ""))
        sequence += 1
        for index in range(55):
            day = index % 27 + 1
            merchant, description, base, kind = expense_templates[index % len(expense_templates)]
            jitter = rng.randint(-200, 200) * 10
            amount = base + jitter
            if amount >= 0:
                amount = -abs(base)
            external = f"TX{sequence:04d}"
            rows.append(_row(date(year, month, day), f"{description} {sequence}", merchant, amount, sequence, kind, ""))
            if merchant == "Campus Cafe" and index % 18 == 3:
                refund_amount = max(100, abs(amount) // 3)
                refund_on = _month_after(month_start) if index == 21 else date(year, month, min(day + 1, 28))
                refunds.append((external, refund_on, refund_amount))
            sequence += 1
    for original_external, refund_date, amount in refunds:
        if refund_date >= as_of:
            continue
        rows.append(
            _row(refund_date, f"Refund {original_external}", "Campus Cafe", amount, sequence, "refund", original_external)
        )
        sequence += 1
    rows.sort(key=lambda item: (item["date"], item["external_id"]))
    if len(rows) < 200:
        raise RuntimeError("Demo generator produced fewer than 200 rows")
    if any(date.fromisoformat(item["date"]) >= as_of for item in rows):
        raise RuntimeError("Demo generator produced a future transaction")
    _assert_demo_refunds(rows)
    return rows


def _row(
    transacted_on: date,
    description: str,
    merchant: str,
    amount_cents: int,
    sequence: int,
    kind: str,
    refund_reference: str,
) -> dict[str, str]:
    return {
        "date": transacted_on.isoformat(),
        "description": description,
        "merchant": merchant,
        "amount": _money(amount_cents),
        "external_id": f"TX{sequence:04d}",
        "kind": kind,
        "refund_reference": refund_reference,
    }


def rows_to_csv(rows: list[dict[str, str]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CLEAN_HEADERS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def build_dirty_csv() -> bytes:
    text = "\n".join(
        [
            "date,description,merchant,amount,external_id,kind,refund_reference",
            "2026-09-01,Valid lunch,Campus Cafe,-85.00,DIRTY1,expense,",
            "not-a-date,Bad date,Cafe,-10.00,DIRTY2,expense,",
            "2026-09-02,Too precise,Wellcome,-1.234,DIRTY3,expense,",
            "2026-09-03,=CMD('harm'),Cafe,-12.00,DIRTY4,expense,",
            "2026-09-04,Duplicate id,MTR,-15.00,DIRTY1,expense,",
            "2026-09-05,Move to savings,Bank,500.00,DIRTY5,transfer,",
        ]
    )
    return text.encode("utf-8")


def initialize_demo(session: Session, clock: Clock, *, confirm: bool) -> dict[str, object]:
    if not confirm:
        raise AppError("VALIDATION_ERROR", "Demo initialization requires confirm=true", 400)
    existing = session.scalar(select(func.count()).select_from(Transaction).where(Transaction.user_id == DEFAULT_USER_ID))
    if existing:
        raise AppError("CONFLICT", "Demo initialization is refused because the ledger is not empty", 409)
    as_of = clock.today_hk()
    rows = build_demo_rows(as_of, DEMO_SEED)
    first_date = date.fromisoformat(min(item["date"] for item in rows))
    opening = date.fromordinal(first_date.toordinal() - 1)
    account = create_account(
        session,
        clock=clock,
        name="Demo Bank",
        account_type="bank",
        opening_balance_cents=0,
        opening_balance_date=opening,
    )
    content = rows_to_csv(rows)
    batch = create_preview(
        session,
        clock=clock,
        content=content,
        filename="demo_transactions.csv",
        account_id=account.id,
        mapping={
            "date_column": "date",
            "description_column": "description",
            "amount_column": "amount",
            "merchant_column": "merchant",
            "external_id_column": "external_id",
            "kind_column": "kind",
            "refund_reference_column": "refund_reference",
            "category_column": None,
        },
    )
    summary = commit_batch(session, batch.id, clock, confirm=True)
    confirm_elapsed_applicable_months(session, clock, account)
    summary["account_id"] = account.id
    return summary
