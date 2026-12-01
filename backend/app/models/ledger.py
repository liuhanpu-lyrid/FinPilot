from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (Index("ix_accounts_user_active", "user_id", "is_active"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    opening_balance_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    opening_balance_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (
        Index("uq_categories_user_name_direction", "user_id", "name", "direction", unique=True),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("amount_cents != 0", name="ck_transactions_nonzero"),
        CheckConstraint(
            "("
            "kind = 'income' AND amount_cents > 0 AND category_id IS NOT NULL "
            "AND original_transaction_id IS NULL AND transfer_group_id IS NULL"
            ") OR ("
            "kind = 'expense' AND amount_cents < 0 AND category_id IS NOT NULL "
            "AND original_transaction_id IS NULL AND transfer_group_id IS NULL"
            ") OR ("
            "kind = 'refund' AND amount_cents > 0 AND category_id IS NOT NULL "
            "AND original_transaction_id IS NOT NULL AND transfer_group_id IS NULL"
            ") OR ("
            "kind = 'transfer' AND category_id IS NULL "
            "AND original_transaction_id IS NULL AND transfer_group_id IS NOT NULL"
            ")",
            name="ck_transactions_kind_shape",
        ),
        Index("ix_transactions_user_date", "user_id", "transacted_on", "id"),
        Index("ix_transactions_user_account_date", "user_id", "account_id", "transacted_on"),
        Index("ix_transactions_user_category_date", "user_id", "category_id", "transacted_on"),
        Index("ix_transactions_transfer_group", "transfer_group_id"),
        Index("ix_transactions_original", "original_transaction_id"),
        Index(
            "uq_transactions_account_external_id",
            "account_id",
            "external_id",
            unique=True,
            sqlite_where=text("external_id IS NOT NULL"),
        ),
        Index(
            "uq_transactions_import_row_id",
            "import_row_id",
            unique=True,
            sqlite_where=text("import_row_id IS NOT NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    account_id: Mapped[str] = mapped_column(ForeignKey("accounts.id"), nullable=False)
    transacted_on: Mapped[date] = mapped_column(Date, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    merchant: Mapped[str | None] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category_id: Mapped[str | None] = mapped_column(ForeignKey("categories.id"))
    classification_source: Mapped[str] = mapped_column(String(32), nullable=False)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False)
    original_transaction_id: Mapped[str | None] = mapped_column(ForeignKey("transactions.id"))
    transfer_group_id: Mapped[str | None] = mapped_column(String(64))
    external_id: Mapped[str | None] = mapped_column(String(120))
    import_row_id: Mapped[str | None] = mapped_column(ForeignKey("import_rows.id", use_alter=True))
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
