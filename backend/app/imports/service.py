import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, TypedDict, cast
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.classification.rules import classify_text
from app.core.clock import Clock
from app.core.errors import AppError
from app.imports.fingerprint import row_fingerprint
from app.imports.parsing import (
    CsvFileError,
    file_sha256,
    inspect_csv,
    parse_mapped_csv,
    raw_json,
    transfer_hint,
)
from app.models.imports import ImportBatch, ImportRow
from app.models.ledger import Account, Category, Transaction
from app.services.ledger import create_transaction
from app.services.seed import DEFAULT_USER_ID

logger = logging.getLogger("app.imports")
PREVIEW_TTL = timedelta(hours=24)


def _new_id() -> str:
    return str(uuid4())


def _rows(session: Session, batch_id: str) -> list[ImportRow]:
    return list(
        session.scalars(select(ImportRow).where(ImportRow.batch_id == batch_id).order_by(ImportRow.row_no, ImportRow.id)).all()
    )


def _account(session: Session, account_id: str) -> Account:
    account = session.get(Account, account_id)
    if account is None or account.user_id != DEFAULT_USER_ID:
        raise AppError("NOT_FOUND", "Account was not found", 404)
    return account


def _batch(session: Session, batch_id: str) -> ImportBatch:
    batch = session.get(ImportBatch, batch_id)
    if batch is None or batch.user_id != DEFAULT_USER_ID:
        raise AppError("NOT_FOUND", "Import batch was not found", 404)
    return batch


def _purge_raw(rows: list[ImportRow]) -> None:
    for row in rows:
        row.raw_data_json = None


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def expire_if_needed(session: Session, batch: ImportBatch, clock: Clock) -> None:
    if batch.status == "preview" and clock.now_utc() >= _as_utc(batch.expires_at):
        batch.status = "expired"
        _purge_raw(_rows(session, batch.id))
        session.flush()


class Eligibility(TypedDict):
    unresolved_duplicate_count: int
    unresolved_type_count: int
    invalid_selected_count: int
    commit_eligible: bool
    unresolved_duplicate_rows: list[dict[str, int | str]]
    unresolved_type_rows: list[dict[str, int | str]]
    invalid_selected_rows: list[dict[str, int | str]]


def eligibility(rows: list[ImportRow]) -> Eligibility:
    duplicates = [
        row
        for row in rows
        if row.review_state == "possible_duplicate" and row.duplicate_decision not in {"include", "exclude"}
    ]
    types = [row for row in rows if row.review_state == "needs_confirmation" and not row.excluded_by_user]
    invalid_selected = [row for row in rows if row.included and row.review_state == "error"]
    return {
        "unresolved_duplicate_count": len(duplicates),
        "unresolved_type_count": len(types),
        "invalid_selected_count": len(invalid_selected),
        "commit_eligible": not duplicates and not types and not invalid_selected,
        "unresolved_duplicate_rows": [{"row_id": row.id, "row_no": row.row_no} for row in duplicates[:100]],
        "unresolved_type_rows": [{"row_id": row.id, "row_no": row.row_no} for row in types[:100]],
        "invalid_selected_rows": [{"row_id": row.id, "row_no": row.row_no} for row in invalid_selected[:100]],
    }


def _kind_for(amount: int | None, kind_cell: str | None, description: str | None, merchant: str | None) -> tuple[str, bool]:
    normalized = (kind_cell or "").strip().casefold()
    hinted = transfer_hint(description, merchant, kind_cell)
    if normalized == "transfer" or (hinted and normalized not in {"income", "expense", "refund"}):
        return "transfer", True
    if normalized in {"income", "expense", "refund"}:
        return normalized, False
    if amount is not None and amount > 0:
        return "income", False
    return "expense", False


def _category_by_name(session: Session, name: str | None, direction: str) -> Category | None:
    if not name:
        return None
    return session.scalar(
        select(Category).where(
            Category.user_id == DEFAULT_USER_ID,
            Category.name == name.strip(),
            Category.direction == direction,
            Category.is_active.is_(True),
        )
    )


def recompute_row(session: Session, row: ImportRow, account: Account, clock: Clock) -> None:
    errors: list[str] = []
    warnings = json.loads(row.warnings_json or "[]")
    if "FORMULA_TEXT" not in warnings and row.raw_data_json and "FORMULA_TEXT" in row.raw_data_json:
        warnings.append("FORMULA_TEXT")
    if row.parsed_description is None:
        errors.append("DESCRIPTION_MISSING")
    if row.parsed_date is None:
        errors.append("DATE_INVALID")
    elif row.parsed_date > clock.today_hk():
        errors.append("FUTURE_DATE")
    elif row.parsed_date <= account.opening_balance_date:
        errors.append("ON_OR_BEFORE_OPENING")
    if row.parsed_amount_cents is None:
        errors.append("AMOUNT_INVALID")
    if not account.is_active:
        errors.append("ACCOUNT_INACTIVE")
    kind = row.chosen_kind or row.suggested_kind or "expense"
    if row.parsed_amount_cents is not None:
        if kind == "expense" and row.parsed_amount_cents >= 0:
            errors.append("SIGN_MISMATCH")
        if kind in {"income", "refund"} and row.parsed_amount_cents <= 0:
            errors.append("SIGN_MISMATCH")
    if row.external_id:
        posted = session.scalar(
            select(Transaction.id).where(
                Transaction.account_id == account.id,
                Transaction.external_id == row.external_id,
            )
        )
        other = session.scalar(
            select(ImportRow.id).where(
                ImportRow.batch_id == row.batch_id,
                ImportRow.id != row.id,
                ImportRow.external_id == row.external_id,
            )
        )
        if posted is not None or other is not None:
            errors.append("EXTERNAL_ID_CONFLICT")
    if kind == "refund" and row.original_transaction_id is None and row.original_import_row_id is None:
        errors.append("REFUND_REFERENCE_MISSING")
    direction = "income" if kind == "income" else "expense"
    if row.chosen_category_id is not None and kind != "refund":
        category = session.get(Category, row.chosen_category_id)
        if category is None or category.user_id != DEFAULT_USER_ID or not category.is_active:
            errors.append("CATEGORY_NOT_FOUND")
        elif category.direction != direction:
            errors.append("CATEGORY_DIRECTION")
    duplicate = False
    if row.fingerprint and not errors:
        ledger_match = _ledger_fingerprint_exists(session, account.id, row)
        batch_match = session.scalar(
            select(ImportRow.id).where(
                ImportRow.batch_id == row.batch_id,
                ImportRow.id != row.id,
                ImportRow.fingerprint == row.fingerprint,
            )
        )
        duplicate = ledger_match or batch_match is not None
    if errors:
        row.review_state = "error"
        row.included = False
    elif kind == "transfer" and not row.kind_confirmed and not row.excluded_by_user:
        row.review_state = "needs_confirmation"
        row.included = False
    elif duplicate and row.duplicate_decision not in {"include", "exclude"}:
        row.review_state = "possible_duplicate"
        row.included = False
    else:
        row.review_state = "ready"
        row.included = False if row.excluded_by_user or row.duplicate_decision == "exclude" else True
    row.error_codes_json = json.dumps(errors)
    row.warnings_json = json.dumps(warnings)


def _ledger_fingerprint_exists(session: Session, account_id: str, row: ImportRow) -> bool:
    if row.parsed_date is None or row.parsed_amount_cents is None or row.parsed_description is None:
        return False
    candidates = session.scalars(
        select(Transaction).where(
            Transaction.account_id == account_id,
            Transaction.transacted_on == row.parsed_date,
            Transaction.amount_cents == row.parsed_amount_cents,
        )
    ).all()
    return any(transaction_fingerprint(account_id, item) == row.fingerprint for item in candidates)


def transaction_fingerprint(account_id: str, transaction: Transaction) -> str:
    return row_fingerprint(
        account_id=account_id,
        transacted_on=transaction.transacted_on,
        amount_cents=transaction.amount_cents,
        merchant=transaction.merchant,
        description=transaction.description,
    )


def summary_counts(rows: list[ImportRow]) -> dict[str, int]:
    invalid = sum(1 for row in rows if row.review_state == "error")
    included = sum(1 for row in rows if row.included)
    excluded = len(rows) - invalid - included
    return {"invalid_rows": invalid, "excluded_rows": excluded, "included_rows": included, "valid_rows": len(rows) - invalid}


def inspect_file(content: bytes) -> dict[str, object]:
    try:
        headers, samples = inspect_csv(content)
    except CsvFileError as exc:
        raise AppError("VALIDATION_ERROR", str(exc), 400) from exc
    return {"headers": headers, "sample_rows": samples, "sha256": file_sha256(content)}


def create_preview(
    session: Session,
    *,
    clock: Clock,
    content: bytes,
    filename: str,
    account_id: str,
    mapping: dict[str, str | None],
    cancel_batch_id: str | None = None,
) -> ImportBatch:
    account = _account(session, account_id)
    if not account.is_active:
        raise AppError("VALIDATION_ERROR", "New transactions cannot be posted to an inactive account", 400)
    if cancel_batch_id:
        previous = _batch(session, cancel_batch_id)
        if previous.status == "preview":
            cancel_batch(session, previous.id, clock)
    try:
        parsed_rows = parse_mapped_csv(content, mapping)
    except CsvFileError as exc:
        raise AppError("VALIDATION_ERROR", str(exc), 400) from exc
    digest = file_sha256(content)
    now = clock.now_utc()
    warning = (
        session.scalar(
            select(ImportBatch.id).where(
                ImportBatch.account_id == account.id,
                ImportBatch.file_sha256 == digest,
            )
        )
        is not None
    )
    batch = ImportBatch(
        id=_new_id(),
        user_id=DEFAULT_USER_ID,
        account_id=account.id,
        filename=filename[:255] or "upload.csv",
        file_sha256=digest,
        status="preview",
        total_rows=len(parsed_rows),
        valid_rows=0,
        committed_rows=0,
        reupload_warning=warning,
        expires_at=now + PREVIEW_TTL,
        commit_summary_json=None,
        created_at=now,
        committed_at=None,
    )
    session.add(batch)
    session.flush()
    stored: list[ImportRow] = []
    by_row_no: dict[int, ImportRow] = {}
    by_external: dict[str, ImportRow] = {}
    for parsed in parsed_rows:
        kind, _needs = _kind_for(parsed.parsed_amount_cents, parsed.kind_cell, parsed.parsed_description, parsed.parsed_merchant)
        chosen_category_id = None
        if parsed.category_cell and kind in {"income", "expense"}:
            direction = "income" if kind == "income" else "expense"
            matched = _category_by_name(session, parsed.category_cell, direction)
            if matched is not None:
                chosen_category_id = matched.id
            else:
                parsed.warnings.append("CATEGORY_UNMATCHED")
        fingerprint = None
        if parsed.parsed_date is not None and parsed.parsed_amount_cents is not None and parsed.parsed_description is not None:
            fingerprint = row_fingerprint(
                account_id=account.id,
                transacted_on=parsed.parsed_date,
                amount_cents=parsed.parsed_amount_cents,
                merchant=parsed.parsed_merchant,
                description=parsed.parsed_description,
            )
        row = ImportRow(
            id=_new_id(),
            batch_id=batch.id,
            row_no=parsed.row_no,
            raw_data_json=raw_json(parsed.raw),
            parsed_date=parsed.parsed_date,
            parsed_amount_cents=parsed.parsed_amount_cents,
            parsed_description=parsed.parsed_description,
            parsed_merchant=parsed.parsed_merchant,
            external_id=parsed.external_id,
            fingerprint=fingerprint,
            suggested_kind=kind,
            chosen_kind=None,
            suggested_category_id=None,
            chosen_category_id=chosen_category_id,
            original_transaction_id=None,
            original_import_row_id=None,
            duplicate_decision=None,
            included=False,
            excluded_by_user=False,
            kind_confirmed=kind in {"income", "expense"} and not _needs,
            review_state="error",
            error_codes_json=json.dumps(parsed.errors),
            warnings_json=json.dumps(parsed.warnings),
        )
        stored.append(row)
        by_row_no[row.row_no] = row
        if row.external_id:
            by_external.setdefault(row.external_id, row)
    for parsed, row in zip(parsed_rows, stored, strict=True):
        if (row.chosen_kind or row.suggested_kind) == "refund" and parsed.refund_reference:
            _attach_refund_reference(session, account.id, row, parsed.refund_reference, by_row_no, by_external)
        kind = row.chosen_kind or row.suggested_kind or "expense"
        if kind in {"income", "expense"} and row.parsed_description is not None:
            category_id, _source = classify_text(
                session,
                kind=kind,
                merchant=row.parsed_merchant,
                description=row.parsed_description,
                chosen_category_id=row.chosen_category_id,
            )
            row.suggested_category_id = category_id
    session.add_all(stored)
    session.flush()
    for row in stored:
        recompute_row(session, row, account, clock)
    batch.valid_rows = summary_counts(stored)["valid_rows"]
    session.flush()
    logger.info("import preview batch=%s rows=%s", batch.id, batch.total_rows)
    return batch


def _attach_refund_reference(
    session: Session,
    account_id: str,
    row: ImportRow,
    reference: str,
    by_row_no: dict[int, ImportRow],
    by_external: dict[str, ImportRow],
) -> None:
    text = reference.strip()
    if text.lower().startswith("row:"):
        try:
            row_no = int(text.split(":", 1)[1])
        except ValueError:
            return
        target = by_row_no.get(row_no)
        if target is not None and target.id != row.id:
            row.original_import_row_id = target.id
        return
    target = by_external.get(text)
    if target is not None and target.id != row.id:
        row.original_import_row_id = target.id
        return
    posted = session.scalar(
        select(Transaction).where(
            Transaction.account_id == account_id,
            Transaction.external_id == text,
            Transaction.kind == "expense",
        )
    )
    if posted is not None:
        row.original_transaction_id = posted.id


def update_row(
    session: Session,
    *,
    clock: Clock,
    batch_id: str,
    row_id: str,
    included: bool | None = None,
    chosen_category_id: str | None = None,
    clear_category: bool = False,
    chosen_kind: str | None = None,
    duplicate_decision: str | None = None,
    original_transaction_id: str | None = None,
    original_import_row_id: str | None = None,
) -> ImportRow:
    batch = _batch(session, batch_id)
    expire_if_needed(session, batch, clock)
    if batch.status != "preview":
        raise AppError("CONFLICT", "Only a preview batch can be reviewed", 409)
    row = session.get(ImportRow, row_id)
    if row is None or row.batch_id != batch.id:
        raise AppError("NOT_FOUND", "Import row was not found", 404)
    if included is True and row.review_state == "error" and not chosen_kind and not original_transaction_id and not original_import_row_id:
        raise AppError("VALIDATION_ERROR", "Invalid rows cannot be included", 400)
    if included is False:
        row.excluded_by_user = True
        row.included = False
    elif included is True:
        row.excluded_by_user = False
    if clear_category:
        row.chosen_category_id = None
    elif chosen_category_id is not None:
        row.chosen_category_id = chosen_category_id
    if chosen_kind is not None:
        if chosen_kind not in {"income", "expense", "refund"}:
            raise AppError("VALIDATION_ERROR", "Chosen kind must be income, expense, or refund", 400)
        row.chosen_kind = chosen_kind
        row.kind_confirmed = True
    if duplicate_decision is not None:
        if duplicate_decision not in {"include", "exclude"}:
            raise AppError("VALIDATION_ERROR", "Duplicate decision must be include or exclude", 400)
        row.duplicate_decision = duplicate_decision
        row.excluded_by_user = duplicate_decision == "exclude"
    if original_transaction_id is not None:
        row.original_transaction_id = original_transaction_id
        row.original_import_row_id = None
    if original_import_row_id is not None:
        row.original_import_row_id = original_import_row_id
        row.original_transaction_id = None
    recompute_row(session, row, _account(session, batch.account_id), clock)
    if included is True and row.review_state == "error":
        row.included = False
        row.excluded_by_user = True
        raise AppError("VALIDATION_ERROR", "Invalid rows cannot be included", 400, {"error_codes": json.loads(row.error_codes_json)})
    batch.valid_rows = summary_counts(_rows(session, batch.id))["valid_rows"]
    session.flush()
    return row


def revalidate_batch(session: Session, batch_id: str, clock: Clock) -> ImportBatch:
    batch = _batch(session, batch_id)
    expire_if_needed(session, batch, clock)
    if batch.status != "preview":
        return batch
    account = _account(session, batch.account_id)
    rows = _rows(session, batch.id)
    for row in rows:
        recompute_row(session, row, account, clock)
    batch.valid_rows = summary_counts(rows)["valid_rows"]
    session.flush()
    logger.info("import revalidate batch=%s", batch.id)
    return batch


def cancel_batch(session: Session, batch_id: str, clock: Clock) -> ImportBatch:
    batch = _batch(session, batch_id)
    expire_if_needed(session, batch, clock)
    if batch.status == "committed":
        raise AppError("CONFLICT", "A committed batch cannot be cancelled", 409)
    if batch.status == "preview":
        batch.status = "cancelled"
        _purge_raw(_rows(session, batch.id))
        session.flush()
    logger.info("import cancel batch=%s status=%s", batch.id, batch.status)
    return batch


def _summary_payload(batch: ImportBatch, rows: list[ImportRow], transaction_ids: list[str]) -> dict[str, object]:
    counts = summary_counts(rows)
    invalid = counts["invalid_rows"]
    excluded = counts["excluded_rows"]
    inserted = len(transaction_ids)
    if batch.status == "committed":
        excluded = batch.total_rows - inserted - invalid
    total = inserted + excluded + invalid
    return {
        "batch_id": batch.id,
        "inserted": inserted,
        "excluded": excluded,
        "invalid": invalid,
        "total": total,
        "transaction_ids": transaction_ids,
    }


def commit_batch(session: Session, batch_id: str, clock: Clock, *, confirm: bool) -> dict[str, object]:
    if not confirm:
        raise AppError("VALIDATION_ERROR", "Commit requires confirm=true", 400)
    batch = _batch(session, batch_id)
    expire_if_needed(session, batch, clock)
    if batch.status == "committed" and batch.commit_summary_json:
        logger.info("import commit replay batch=%s", batch.id)
        return json.loads(batch.commit_summary_json)
    if batch.status != "preview":
        raise AppError("CONFLICT", "This batch can no longer be committed", 409)
    rows = _rows(session, batch.id)
    account = _account(session, batch.account_id)
    for row in rows:
        recompute_row(session, row, account, clock)
    decision = eligibility(rows)
    if not decision["commit_eligible"]:
        raise AppError(
            "IMPORT_CONFLICT",
            "Resolve duplicates, transaction types, or invalid selections before committing",
            409,
            cast(dict[str, Any], decision),
        )
    conflicts = _commit_conflicts(session, account, rows, clock)
    if conflicts:
        raise AppError(
            "IMPORT_CONFLICT",
            "The preview changed and must be revalidated",
            409,
            {"conflicts": conflicts, "revalidate": True},
        )
    inserted_ids: list[str] = []
    row_to_transaction: dict[str, str] = {}
    included = [row for row in rows if row.included]
    first = [row for row in included if (row.chosen_kind or row.suggested_kind) != "refund"]
    refunds = [row for row in included if (row.chosen_kind or row.suggested_kind) == "refund"]
    for row in first + refunds:
            kind = row.chosen_kind or row.suggested_kind or "expense"
            original_id = row.original_transaction_id
            if row.original_import_row_id:
                original_id = row_to_transaction.get(row.original_import_row_id)
                if original_id is None:
                    raise AppError(
                        "IMPORT_CONFLICT",
                        "A same-batch refund reference is not included",
                        409,
                        {"conflicts": [{"row_id": row.id, "row_no": row.row_no, "codes": ["REFUND_REFERENCE_MISSING"]}], "revalidate": True},
                    )
            if row.chosen_category_id:
                category_id, source = row.chosen_category_id, "manual"
            elif kind == "refund":
                category_id, source = None, "manual"
            else:
                category_id, source = classify_text(
                    session,
                    kind=kind,
                    merchant=row.parsed_merchant,
                    description=row.parsed_description or "",
                    chosen_category_id=None,
                )
            if row.parsed_date is None or row.parsed_amount_cents is None or row.parsed_description is None:
                raise AppError(
                    "IMPORT_CONFLICT",
                    "An included row is missing parsed values",
                    409,
                    {"conflicts": [{"row_id": row.id, "row_no": row.row_no, "codes": ["ROW_BLOCKED"]}], "revalidate": True},
                )
            try:
                transaction = create_transaction(
                    session,
                    clock=clock,
                    account_id=account.id,
                    transacted_on=row.parsed_date,
                    kind=kind,
                    amount_cents=row.parsed_amount_cents,
                    description=row.parsed_description,
                    merchant=row.parsed_merchant,
                    category_id=category_id,
                    original_transaction_id=original_id,
                    external_id=row.external_id,
                    classification_source=source,
                    source="csv",
                    import_row_id=row.id,
                )
            except AppError as exc:
                if exc.code == "IMPORT_CONFLICT":
                    raise
                raise AppError(
                    "IMPORT_CONFLICT",
                    exc.message,
                    409,
                    {
                        "conflicts": [{"row_id": row.id, "row_no": row.row_no, "codes": [exc.code]}],
                        "revalidate": True,
                    },
                ) from exc
            inserted_ids.append(transaction.id)
            row_to_transaction[row.id] = transaction.id
    _purge_raw(rows)
    payload = _summary_payload(batch, rows, inserted_ids)
    batch.status = "committed"
    batch.committed_rows = len(inserted_ids)
    batch.committed_at = clock.now_utc()
    batch.commit_summary_json = json.dumps(payload)
    batch.valid_rows = summary_counts(rows)["valid_rows"]
    session.flush()
    logger.info("import commit batch=%s inserted=%s", batch.id, len(inserted_ids))
    return payload


def _commit_conflicts(session: Session, account: Account, rows: list[ImportRow], clock: Clock) -> list[dict[str, object]]:
    conflicts: list[dict[str, object]] = []
    for row in rows:
        if not row.included:
            continue
        recompute_row(session, row, account, clock)
        if row.review_state == "error" or not row.included:
            conflicts.append(
                {
                    "row_id": row.id,
                    "row_no": row.row_no,
                    "codes": json.loads(row.error_codes_json or "[]") or ["ROW_BLOCKED"],
                }
            )
    return conflicts
