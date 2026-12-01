from datetime import date, datetime

from sqlalchemy import BigInteger, CheckConstraint, Date, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class SavingsGoal(Base):
    __tablename__ = "savings_goals"
    __table_args__ = (
        CheckConstraint("target_cents > 0", name="ck_savings_goals_positive_target"),
        CheckConstraint("initial_allocated_cents >= 0", name="ck_savings_goals_nonnegative_initial"),
        CheckConstraint("duration_months >= 1 AND duration_months <= 36", name="ck_savings_goals_duration"),
        CheckConstraint("deadline_on > created_on", name="ck_savings_goals_deadline"),
        CheckConstraint("status IN ('active', 'completed', 'archived')", name="ck_savings_goals_status"),
        Index("ix_savings_goals_user_status", "user_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    target_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    initial_allocated_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    duration_months: Mapped[int] = mapped_column(nullable=False)
    deadline_on: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_on: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class GoalAllocation(Base):
    __tablename__ = "goal_allocations"
    __table_args__ = (
        CheckConstraint("delta_cents != 0", name="ck_goal_allocations_nonzero"),
        Index("ix_goal_allocations_goal_date", "goal_id", "allocated_on", "id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    goal_id: Mapped[str] = mapped_column(ForeignKey("savings_goals.id", ondelete="CASCADE"), nullable=False)
    allocated_on: Mapped[date] = mapped_column(Date, nullable=False)
    delta_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    note: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
