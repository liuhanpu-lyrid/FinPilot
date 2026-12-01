"""Create the local ledger tables.

Revision ID: 0002_ledger
Revises: 0001_baseline
Create Date: 2026-12-01

"""

from typing import Sequence, Union

from alembic import op

revision: str = "0002_ledger"
down_revision: Union[str, Sequence[str], None] = "0001_baseline"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    import app.models  # noqa: F401
    from app.models.base import Base

    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    op.drop_table("transactions")
    op.drop_table("categories")
    op.drop_table("accounts")
    op.drop_table("users")
