"""Add agent sessions, messages, runs, and tool calls.

Revision ID: 0006_agent
Revises: 0005_planning
Create Date: 2026-12-02

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006_agent"
down_revision: Union[str, Sequence[str], None] = "0005_planning"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "agent_sessions" not in tables:
        op.create_table(
            "agent_sessions",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("user_id", sa.String(64), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("title", sa.String(80), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_agent_sessions_user_updated", "agent_sessions", ["user_id", "updated_at", "id"])
    if "agent_messages" not in tables:
        op.create_table(
            "agent_messages",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("session_id", sa.String(64), sa.ForeignKey("agent_sessions.id", ondelete="CASCADE"), nullable=False),
            sa.Column("role", sa.String(16), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("status", sa.String(32), nullable=False),
            sa.Column("reply_json", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("role IN ('user', 'assistant')", name="ck_agent_messages_role"),
        )
        op.create_index("ix_agent_messages_session_created", "agent_messages", ["session_id", "created_at", "id"])
    if "agent_runs" not in tables:
        op.create_table(
            "agent_runs",
            sa.Column("trace_id", sa.String(64), primary_key=True),
            sa.Column("session_id", sa.String(64), sa.ForeignKey("agent_sessions.id", ondelete="CASCADE"), nullable=False),
            sa.Column("message_id", sa.String(64), sa.ForeignKey("agent_messages.id", ondelete="CASCADE"), nullable=True),
            sa.Column("provider", sa.String(40), nullable=False),
            sa.Column("model", sa.String(80), nullable=False),
            sa.Column("status", sa.String(32), nullable=False),
            sa.Column("provider_request_count", sa.Integer(), nullable=False),
            sa.Column("tool_round_count", sa.Integer(), nullable=False),
            sa.Column("tool_call_count", sa.Integer(), nullable=False),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("duration_ms", sa.Integer(), nullable=False),
            sa.Column("prompt_tokens", sa.BigInteger(), nullable=True),
            sa.Column("completion_tokens", sa.BigInteger(), nullable=True),
            sa.Column("total_tokens", sa.BigInteger(), nullable=True),
            sa.Column("cached_tokens", sa.BigInteger(), nullable=True),
            sa.Column("estimated_cost_usd", sa.String(32), nullable=True),
            sa.Column("estimated_cost_usd_upper", sa.String(32), nullable=True),
            sa.Column("estimated_cost_basis", sa.String(64), nullable=True),
            sa.Column("billed_cost_usd", sa.String(32), nullable=True),
            sa.Column("error_code", sa.String(64), nullable=True),
        )
        op.create_index("ix_agent_runs_session", "agent_runs", ["session_id", "started_at"])
    if "agent_tool_calls" not in tables:
        op.create_table(
            "agent_tool_calls",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("trace_id", sa.String(64), sa.ForeignKey("agent_runs.trace_id", ondelete="CASCADE"), nullable=False),
            sa.Column("provider_tool_call_id", sa.String(80), nullable=False),
            sa.Column("tool_name", sa.String(64), nullable=False),
            sa.Column("arguments_json", sa.Text(), nullable=False),
            sa.Column("result_summary_json", sa.Text(), nullable=False),
            sa.Column("status", sa.String(16), nullable=False),
            sa.Column("duration_ms", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_agent_tool_calls_trace", "agent_tool_calls", ["trace_id", "created_at"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "agent_tool_calls" in tables:
        op.drop_index("ix_agent_tool_calls_trace", table_name="agent_tool_calls")
        op.drop_table("agent_tool_calls")
    if "agent_runs" in tables:
        op.drop_index("ix_agent_runs_session", table_name="agent_runs")
        op.drop_table("agent_runs")
    if "agent_messages" in tables:
        op.drop_index("ix_agent_messages_session_created", table_name="agent_messages")
        op.drop_table("agent_messages")
    if "agent_sessions" in tables:
        op.drop_index("ix_agent_sessions_user_updated", table_name="agent_sessions")
        op.drop_table("agent_sessions")
