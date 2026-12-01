import json

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy.orm import Session

from app.core.clock import Clock, get_clock
from app.core.database import get_session
from app.imports.demo import initialize_demo
from app.imports.service import (
    cancel_batch,
    commit_batch,
    create_preview,
    eligibility,
    expire_if_needed,
    inspect_file,
    revalidate_batch,
    summary_counts,
)
from app.imports.service import _batch, _rows
from app.models.imports import ImportRow
from app.schemas.imports import CommitRequest, DemoInitializeRequest, ImportBatchResponse, ImportRowResponse, RowUpdateRequest

router = APIRouter()


def _row_response(row: ImportRow) -> ImportRowResponse:
    raw = json.loads(row.raw_data_json) if row.raw_data_json else None
    return ImportRowResponse(
        id=row.id,
        row_no=row.row_no,
        raw_data=raw,
        parsed_date=row.parsed_date,
        parsed_amount_cents=row.parsed_amount_cents,
        parsed_description=row.parsed_description,
        parsed_merchant=row.parsed_merchant,
        external_id=row.external_id,
        suggested_kind=row.suggested_kind,
        chosen_kind=row.chosen_kind,
        suggested_category_id=row.suggested_category_id,
        chosen_category_id=row.chosen_category_id,
        original_transaction_id=row.original_transaction_id,
        original_import_row_id=row.original_import_row_id,
        duplicate_decision=row.duplicate_decision,
        included=row.included,
        excluded_by_user=row.excluded_by_user,
        review_state=row.review_state,
        error_codes=json.loads(row.error_codes_json or "[]"),
        warnings=json.loads(row.warnings_json or "[]"),
    )


def batch_response(session: Session, batch_id: str, clock: Clock, page: int, page_size: int) -> ImportBatchResponse:
    batch = _batch(session, batch_id)
    expire_if_needed(session, batch, clock)
    rows = _rows(session, batch.id)
    decision = eligibility(rows)
    counts = summary_counts(rows)
    start = (page - 1) * page_size
    page_rows = rows[start : start + page_size]
    summary = json.loads(batch.commit_summary_json) if batch.commit_summary_json else None
    return ImportBatchResponse(
        id=batch.id,
        account_id=batch.account_id,
        filename=batch.filename,
        status=batch.status,
        total_rows=batch.total_rows,
        valid_rows=counts["valid_rows"],
        invalid_rows=counts["invalid_rows"],
        excluded_rows=counts["excluded_rows"],
        included_rows=counts["included_rows"],
        committed_rows=batch.committed_rows,
        reupload_warning=batch.reupload_warning,
        expires_at=batch.expires_at,
        commit_eligible=decision["commit_eligible"] and batch.status == "preview",
        unresolved_duplicate_count=decision["unresolved_duplicate_count"],
        unresolved_type_count=decision["unresolved_type_count"],
        invalid_selected_count=decision["invalid_selected_count"],
        unresolved_duplicate_rows=decision["unresolved_duplicate_rows"],
        unresolved_type_rows=decision["unresolved_type_rows"],
        commit_summary=summary,
        rows=[_row_response(row) for row in page_rows],
        page=page,
        page_size=page_size,
        row_total=len(rows),
    )


@router.post("/imports/inspect")
def inspect_import(file: UploadFile = File(...)) -> dict[str, object]:
    return inspect_file(file.file.read())


@router.post("/imports/preview", response_model=ImportBatchResponse, status_code=201)
def preview_import(
    file: UploadFile = File(...),
    account_id: str = Form(...),
    date_column: str = Form(...),
    description_column: str = Form(...),
    amount_column: str = Form(...),
    merchant_column: str | None = Form(default=None),
    external_id_column: str | None = Form(default=None),
    category_column: str | None = Form(default=None),
    kind_column: str | None = Form(default=None),
    refund_reference_column: str | None = Form(default=None),
    cancel_batch_id: str | None = Form(default=None),
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> ImportBatchResponse:
    batch = create_preview(
        session,
        clock=clock,
        content=file.file.read(),
        filename=file.filename or "upload.csv",
        account_id=account_id,
        mapping={
            "date_column": date_column,
            "description_column": description_column,
            "amount_column": amount_column,
            "merchant_column": merchant_column,
            "external_id_column": external_id_column,
            "category_column": category_column,
            "kind_column": kind_column,
            "refund_reference_column": refund_reference_column,
        },
        cancel_batch_id=cancel_batch_id,
    )
    return batch_response(session, batch.id, clock, 1, 20)


@router.get("/imports/{batch_id}", response_model=ImportBatchResponse)
def read_import(
    batch_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> ImportBatchResponse:
    return batch_response(session, batch_id, clock, page, page_size)


@router.post("/imports/{batch_id}/revalidate", response_model=ImportBatchResponse)
def revalidate_import(
    batch_id: str,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> ImportBatchResponse:
    revalidate_batch(session, batch_id, clock)
    return batch_response(session, batch_id, clock, 1, 20)


@router.patch("/imports/{batch_id}/rows/{row_id}", response_model=ImportBatchResponse)
def patch_import_row(
    batch_id: str,
    row_id: str,
    payload: RowUpdateRequest,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> ImportBatchResponse:
    from app.imports.service import update_row

    update_row(
        session,
        clock=clock,
        batch_id=batch_id,
        row_id=row_id,
        included=payload.included,
        chosen_category_id=payload.chosen_category_id,
        clear_category=payload.clear_category,
        chosen_kind=payload.chosen_kind,
        duplicate_decision=payload.duplicate_decision,
        original_transaction_id=payload.original_transaction_id,
        original_import_row_id=payload.original_import_row_id,
    )
    return batch_response(session, batch_id, clock, 1, 20)


@router.post("/imports/{batch_id}/commit")
def commit_import(
    batch_id: str,
    payload: CommitRequest,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> dict[str, object]:
    return commit_batch(session, batch_id, clock, confirm=payload.confirm)


@router.post("/imports/{batch_id}/cancel", response_model=ImportBatchResponse)
def cancel_import(
    batch_id: str,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> ImportBatchResponse:
    cancel_batch(session, batch_id, clock)
    return batch_response(session, batch_id, clock, 1, 20)


@router.post("/demo/initialize")
def demo_initialize(
    payload: DemoInitializeRequest,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> dict[str, object]:
    return initialize_demo(session, clock, confirm=payload.confirm)
