from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.clock import Clock, get_clock
from app.core.database import get_session
from app.schemas.analytics import CoverageReport, CoverageUpdate
from app.services.coverage import coverage_report, set_coverage

router = APIRouter()


@router.get("/coverage", response_model=CoverageReport)
def read_coverage(
    month: str,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> CoverageReport:
    return CoverageReport.model_validate(coverage_report(session, clock, month))


@router.put("/coverage/{account_id}/{month}", response_model=CoverageReport)
def put_coverage(
    account_id: str,
    month: str,
    payload: CoverageUpdate,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
) -> CoverageReport:
    return CoverageReport.model_validate(
        set_coverage(session, clock, account_id, month, payload.status)
    )
