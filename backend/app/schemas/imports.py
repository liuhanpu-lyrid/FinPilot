from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CommitRequest(ApiModel):
    confirm: bool


class DemoInitializeRequest(ApiModel):
    confirm: bool


class RowUpdateRequest(ApiModel):
    included: bool | None = None
    chosen_category_id: str | None = None
    clear_category: bool = False
    chosen_kind: Literal["income", "expense", "refund"] | None = None
    duplicate_decision: Literal["include", "exclude"] | None = None
    original_transaction_id: str | None = None
    original_import_row_id: str | None = None


class RuleCreateRequest(ApiModel):
    merchant_pattern: str = Field(min_length=1, max_length=120)
    category_id: str
    priority: int = 0


class RuleUpdateRequest(ApiModel):
    merchant_pattern: str | None = Field(default=None, min_length=1, max_length=120)
    category_id: str | None = None
    priority: int | None = None
    is_active: bool | None = None


class ImportRowResponse(ApiModel):
    id: str
    row_no: int
    raw_data: dict[str, str] | None
    parsed_date: date | None
    parsed_amount_cents: int | None
    parsed_description: str | None
    parsed_merchant: str | None
    external_id: str | None
    suggested_kind: str | None
    chosen_kind: str | None
    suggested_category_id: str | None
    chosen_category_id: str | None
    original_transaction_id: str | None
    original_import_row_id: str | None
    duplicate_decision: str | None
    included: bool
    excluded_by_user: bool
    review_state: str
    error_codes: list[str]
    warnings: list[str]


class ImportBatchResponse(ApiModel):
    id: str
    account_id: str
    filename: str
    status: str
    total_rows: int
    valid_rows: int
    invalid_rows: int
    excluded_rows: int
    included_rows: int
    committed_rows: int
    reupload_warning: bool
    expires_at: datetime
    commit_eligible: bool
    unresolved_duplicate_count: int
    unresolved_type_count: int
    invalid_selected_count: int
    unresolved_duplicate_rows: list[dict[str, str | int]]
    unresolved_type_rows: list[dict[str, str | int]]
    commit_summary: dict[str, object] | None
    rows: list[ImportRowResponse]
    page: int
    page_size: int
    row_total: int


class RuleResponse(ApiModel):
    id: str
    merchant_pattern: str
    category_id: str
    priority: int
    is_active: bool
    created_at: datetime
