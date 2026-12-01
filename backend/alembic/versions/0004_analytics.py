"""Add budgets and account-month coverage.

Revision ID: 0004_analytics
Revises: 0003_imports
Create Date: 2026-12-02

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004_analytics"
down_revision: Union[str, Sequence[str], None] = "0003_imports"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "budgets" not in tables:
        op.create_table(
            "budgets",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("user_id", sa.String(64), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("month", sa.String(7), nullable=False),
            sa.Column("category_id", sa.String(64), sa.ForeignKey("categories.id"), nullable=False),
            sa.Column("limit_cents", sa.BigInteger(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("limit_cents > 0", name="ck_budgets_positive_limit"),
            sa.UniqueConstraint("user_id", "month", "category_id", name="uq_budgets_user_month_category"),
        )
        op.create_index("ix_budgets_user_month", "budgets", ["user_id", "month"])
    if "account_month_coverage" not in tables:
        op.create_table(
            "account_month_coverage",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("user_id", sa.String(64), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("account_id", sa.String(64), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
            sa.Column("month", sa.String(7), nullable=False),
            sa.Column("status", sa.String(16), nullable=False),
            sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
            sa.CheckConstraint("status IN ('unconfirmed', 'confirmed')", name="ck_coverage_status"),
            sa.UniqueConstraint("account_id", "month", name="uq_coverage_account_month"),
        )
        op.create_index("ix_coverage_user_month", "account_month_coverage", ["user_id", "month"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "account_month_coverage" in tables:
        op.drop_index("ix_coverage_user_month", table_name="account_month_coverage")
        op.drop_table("account_month_coverage")
    if "budgets" in tables:
        op.drop_index("ix_budgets_user_month", table_name="budgets")
        op.drop_table("budgets")
