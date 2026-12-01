from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ImportBatch(Base):
    __tablename__ = "import_batches"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False)
    valid_rows: Mapped[int] = mapped_column(Integer, nullable=False)
    committed_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reupload_warning: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    commit_summary_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ImportRow(Base):
    __tablename__ = "import_rows"
    __table_args__ = (
        UniqueConstraint("batch_id", "row_no", name="uq_import_rows_batch_row"),
        Index("ix_import_rows_batch", "batch_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    batch_id: Mapped[str] = mapped_column(ForeignKey("import_batches.id"), nullable=False)
    row_no: Mapped[int] = mapped_column(Integer, nullable=False)
    raw_data_json: Mapped[str | None] = mapped_column(Text)
    parsed_date: Mapped[date | None] = mapped_column(Date)
    parsed_amount_cents: Mapped[int | None] = mapped_column(BigInteger)
    parsed_description: Mapped[str | None] = mapped_column(Text)
    parsed_merchant: Mapped[str | None] = mapped_column(String(120))
    external_id: Mapped[str | None] = mapped_column(String(120))
    fingerprint: Mapped[str | None] = mapped_column(String(64))
    suggested_kind: Mapped[str | None] = mapped_column(String(16))
    chosen_kind: Mapped[str | None] = mapped_column(String(16))
    suggested_category_id: Mapped[str | None] = mapped_column(ForeignKey("categories.id"))
    chosen_category_id: Mapped[str | None] = mapped_column(ForeignKey("categories.id"))
    original_transaction_id: Mapped[str | None] = mapped_column(ForeignKey("transactions.id", use_alter=True))
    original_import_row_id: Mapped[str | None] = mapped_column(String(64))
    duplicate_decision: Mapped[str | None] = mapped_column(String(16))
    included: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    excluded_by_user: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    kind_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    review_state: Mapped[str] = mapped_column(String(32), nullable=False)
    error_codes_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    warnings_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")


class MerchantRule(Base):
    __tablename__ = "merchant_rules"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    merchant_pattern: Mapped[str] = mapped_column(String(120), nullable=False)
    category_id: Mapped[str] = mapped_column(ForeignKey("categories.id"), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
