"""Add savings goals and allocation history.

Revision ID: 0005_planning
Revises: 0004_analytics
Create Date: 2026-12-02

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005_planning"
down_revision: Union[str, Sequence[str], None] = "0004_analytics"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "savings_goals" not in tables:
        op.create_table(
            "savings_goals",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("user_id", sa.String(64), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("name", sa.String(100), nullable=False),
            sa.Column("target_cents", sa.BigInteger(), nullable=False),
            sa.Column("initial_allocated_cents", sa.BigInteger(), nullable=False),
            sa.Column("duration_months", sa.Integer(), nullable=False),
            sa.Column("deadline_on", sa.Date(), nullable=False),
            sa.Column("status", sa.String(16), nullable=False),
            sa.Column("created_on", sa.Date(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("target_cents > 0", name="ck_savings_goals_positive_target"),
            sa.CheckConstraint("initial_allocated_cents >= 0", name="ck_savings_goals_nonnegative_initial"),
            sa.CheckConstraint("duration_months >= 1 AND duration_months <= 36", name="ck_savings_goals_duration"),
            sa.CheckConstraint("deadline_on > created_on", name="ck_savings_goals_deadline"),
            sa.CheckConstraint("status IN ('active', 'completed', 'archived')", name="ck_savings_goals_status"),
        )
        op.create_index("ix_savings_goals_user_status", "savings_goals", ["user_id", "status"])
    if "goal_allocations" not in tables:
        op.create_table(
            "goal_allocations",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("goal_id", sa.String(64), sa.ForeignKey("savings_goals.id", ondelete="CASCADE"), nullable=False),
            sa.Column("allocated_on", sa.Date(), nullable=False),
            sa.Column("delta_cents", sa.BigInteger(), nullable=False),
            sa.Column("note", sa.String(200), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("delta_cents != 0", name="ck_goal_allocations_nonzero"),
        )
        op.create_index("ix_goal_allocations_goal_date", "goal_allocations", ["goal_id", "allocated_on", "id"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "goal_allocations" in tables:
        op.drop_index("ix_goal_allocations_goal_date", table_name="goal_allocations")
        op.drop_table("goal_allocations")
    if "savings_goals" in tables:
        op.drop_index("ix_savings_goals_user_status", table_name="savings_goals")
        op.drop_table("savings_goals")
