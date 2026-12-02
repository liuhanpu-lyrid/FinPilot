from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.common import NonZeroCents, OpeningCents, PositiveCents, StrictDate


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SettingsResponse(ApiModel):
    display_name: str
    currency: str
    timezone: str
    model_configured: bool
    model_availability: Literal["not_configured", "configured"]
    llm_provider: str
    llm_model: str


class AccountCreate(ApiModel):
    name: str = Field(min_length=1, max_length=80)
    type: Literal["cash", "bank", "other"]
    opening_balance_cents: OpeningCents
    opening_balance_date: StrictDate


class AccountUpdate(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    type: Literal["cash", "bank", "other"] | None = None
    opening_balance_cents: OpeningCents | None = None
    opening_balance_date: StrictDate | None = None
    is_active: bool | None = None


class AccountResponse(ApiModel):
    id: str
    name: str
    type: str
    opening_balance_cents: int
    opening_balance_date: date
    is_active: bool
    current_balance_cents: int
    balance_as_of: date


class AccountListResponse(ApiModel):
    balance_as_of: date
    tracked_balance_cents: int
    accounts: list[AccountResponse]


class CategoryCreate(ApiModel):
    name: str = Field(min_length=1, max_length=80)
    direction: Literal["income", "expense"]


class CategoryResponse(ApiModel):
    id: str
    name: str
    direction: str
    is_system: bool
    is_active: bool


class TransactionCreate(ApiModel):
    account_id: str
    transacted_on: StrictDate
    kind: Literal["income", "expense", "refund"]
    amount_cents: NonZeroCents
    merchant: str | None = Field(default=None, max_length=120)
    description: str = Field(min_length=1, max_length=500)
    category_id: str | None = None
    original_transaction_id: str | None = None


class TransactionUpdate(ApiModel):
    transacted_on: StrictDate | None = None
    amount_cents: NonZeroCents | None = None
    merchant: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, min_length=1, max_length=500)
    category_id: str | None = None


class TransactionResponse(ApiModel):
    id: str
    account_id: str
    transacted_on: date
    kind: str
    amount_cents: int
    merchant: str | None
    description: str
    category_id: str | None
    classification_source: str
    review_status: str
    original_transaction_id: str | None
    transfer_group_id: str | None
    external_id: str | None
    import_row_id: str | None = None
    source: str
    created_at: datetime
    updated_at: datetime


class TransactionListResponse(ApiModel):
    items: list[TransactionResponse]
    page: int
    page_size: int
    total: int


class TransferCreate(ApiModel):
    from_account_id: str
    to_account_id: str
    transacted_on: StrictDate
    amount_cents: PositiveCents
    description: str = Field(min_length=1, max_length=500)


class TransferUpdate(ApiModel):
    transacted_on: StrictDate | None = None
    amount_cents: PositiveCents | None = None
    description: str | None = Field(default=None, min_length=1, max_length=500)

    @model_validator(mode="after")
    def require_a_change(self) -> "TransferUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one field is required")
        return self


class TransferResponse(ApiModel):
    transfer_group_id: str
    from_account_id: str
    to_account_id: str
    transacted_on: date
    amount_cents: int
    description: str
    leg_ids: list[str]


class CategoryListResponse(ApiModel):
    items: list[CategoryResponse]
