from datetime import date, datetime
from typing import Literal

from pydantic import Field, model_validator

from app.schemas.analytics import ApiModel
from app.schemas.common import NonNegativeCents, NonZeroCents, OpeningCents, PositiveCents, StrictDate


class GoalCreate(ApiModel):
    name: str
    target_cents: PositiveCents
    initial_allocated_cents: NonNegativeCents = 0
    duration_months: int | None = Field(default=None, ge=1, le=36)
    deadline_on: StrictDate | None = None


class GoalUpdate(ApiModel):
    name: str | None = None
    target_cents: PositiveCents | None = None
    deadline_on: StrictDate | None = None
    status: Literal["active", "archived"] | None = None

    @model_validator(mode="after")
    def require_change(self) -> "GoalUpdate":
        if self.name is None and self.target_cents is None and self.deadline_on is None and self.status is None:
            raise ValueError("at least one field is required")
        return self


class AllocationCreate(ApiModel):
    delta_cents: NonZeroCents
    allocated_on: StrictDate
    note: str | None = None


class AllocationEntry(ApiModel):
    id: str | None
    source: Literal["initial", "adjustment"]
    allocated_on: date
    delta_cents: int
    note: str | None
    created_at: datetime | None


class GoalView(ApiModel):
    id: str
    name: str
    target_cents: int
    initial_allocated_cents: int
    duration_months: int
    created_on: date
    deadline_on: date
    stored_status: Literal["active", "completed", "archived"]
    as_of: date
    remaining_months: int
    overdue: bool
    state: Literal["active", "completed", "overdue", "archived"]
    allocated_cents: int
    remaining_cents: int
    completion_percent: str
    required_per_month_cents: int | None
    feasible_alone: bool | None = None


class GoalDetail(GoalView):
    allocations: list[AllocationEntry]


class AllocationResult(ApiModel):
    goal: GoalDetail
    allocation: AllocationEntry


class BasisMonth(ApiModel):
    month: str
    income_cents: int
    net_expense_cents: int
    surplus_cents: int
    confirmed_zero_activity: bool


class MissingMonth(ApiModel):
    month: str
    reason: Literal["unconfirmed", "mid_month_opening", "no_applicable_account"]


class DataPeriod(ApiModel):
    start_month: str
    end_month: str


class PortfolioSummary(ApiModel):
    as_of: date
    active_required_per_month_cents: int
    shared_capacity_cents: int | None
    confidence: Literal["low", "medium"] | None
    sample_size: int
    status: Literal["ok", "insufficient_data"]
    aggregate_gap_cents: int | None
    jointly_feasible: bool | None
    overdue_goal_ids: list[str]
    total_allocated_cents: int
    tracked_balance_cents: int
    allocation_exceeds_balance: bool
    window_months: list[str]
    basis_months: list[BasisMonth]
    missing_months: list[MissingMonth]
    assumptions: list[str]
    warnings: list[str]


class GoalListResponse(ApiModel):
    goals: list[GoalView]
    portfolio: PortfolioSummary


class ForecastMonth(ApiModel):
    month: str
    expected_surplus_cents: int
    projected_balance_cents: int


class CashflowForecast(ApiModel):
    as_of: date
    method: Literal["historical_mean_v1"]
    horizon_months: int
    status: Literal["ok", "insufficient_data"]
    confidence: Literal["low", "medium"] | None
    sample_size: int
    window_months: list[str]
    basis_months: list[BasisMonth]
    missing_months: list[MissingMonth]
    mean_surplus_cents: int | None
    opening_balance_cents: int
    forecast_start_month: str
    months: list[ForecastMonth] | None
    assumptions: list[str]
    warnings: list[str]


class CategoryBaseline(ApiModel):
    category_id: str
    category_name: str
    mean_net_expense_cents: int
    reduction_cap_cents: int


class SimulationRequest(ApiModel):
    target_cents: PositiveCents
    already_allocated_cents: NonNegativeCents = 0
    duration_months: int = Field(ge=1, le=36)
    monthly_income_adjustment_cents: OpeningCents = 0
    monthly_expense_reductions_cents: dict[str, PositiveCents] = Field(default_factory=dict)


class SimulationResponse(ApiModel):
    target_cents: int
    already_allocated_cents: int
    remaining_cents: int
    duration_months: int
    required_per_month_cents: int
    target_met: bool
    status: Literal["ok", "insufficient_data"]
    confidence: Literal["low", "medium"] | None
    sample_size: int
    basis_months: list[BasisMonth]
    missing_months: list[MissingMonth]
    data_period: DataPeriod | None
    historical_capacity_cents: int | None
    mean_income_cents: int | None
    category_baselines: list[CategoryBaseline]
    monthly_income_adjustment_cents: int
    monthly_expense_reductions_cents: dict[str, int]
    adjusted_capacity_cents: int | None
    monthly_gap_cents: int | None
    projected_additional_savings_cents: int | None
    estimated_total_savings_cents: int | None
    feasible: bool | None
    assumptions: list[str]
    warnings: list[str]
