"""Add import batches, preview rows, and merchant rules.

Revision ID: 0003_imports
Revises: 0002_ledger
Create Date: 2026-12-01

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_imports"
down_revision: Union[str, Sequence[str], None] = "0002_ledger"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "import_batches" not in tables:
        op.create_table(
            "import_batches",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("user_id", sa.String(64), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("account_id", sa.String(64), sa.ForeignKey("accounts.id"), nullable=False),
            sa.Column("filename", sa.String(255), nullable=False),
            sa.Column("file_sha256", sa.String(64), nullable=False),
            sa.Column("status", sa.String(16), nullable=False),
            sa.Column("total_rows", sa.Integer(), nullable=False),
            sa.Column("valid_rows", sa.Integer(), nullable=False),
            sa.Column("committed_rows", sa.Integer(), nullable=False),
            sa.Column("reupload_warning", sa.Boolean(), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("commit_summary_json", sa.Text()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("committed_at", sa.DateTime(timezone=True)),
        )
    if "import_rows" not in tables:
        op.create_table(
            "import_rows",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("batch_id", sa.String(64), sa.ForeignKey("import_batches.id"), nullable=False),
            sa.Column("row_no", sa.Integer(), nullable=False),
            sa.Column("raw_data_json", sa.Text()),
            sa.Column("parsed_date", sa.Date()),
            sa.Column("parsed_amount_cents", sa.BigInteger()),
            sa.Column("parsed_description", sa.Text()),
            sa.Column("parsed_merchant", sa.String(120)),
            sa.Column("external_id", sa.String(120)),
            sa.Column("fingerprint", sa.String(64)),
            sa.Column("suggested_kind", sa.String(16)),
            sa.Column("chosen_kind", sa.String(16)),
            sa.Column("suggested_category_id", sa.String(64), sa.ForeignKey("categories.id")),
            sa.Column("chosen_category_id", sa.String(64), sa.ForeignKey("categories.id")),
            sa.Column("original_transaction_id", sa.String(64)),
            sa.Column("original_import_row_id", sa.String(64)),
            sa.Column("duplicate_decision", sa.String(16)),
            sa.Column("included", sa.Boolean(), nullable=False),
            sa.Column("excluded_by_user", sa.Boolean(), nullable=False),
            sa.Column("kind_confirmed", sa.Boolean(), nullable=False),
            sa.Column("review_state", sa.String(32), nullable=False),
            sa.Column("error_codes_json", sa.Text(), nullable=False),
            sa.Column("warnings_json", sa.Text(), nullable=False),
            sa.UniqueConstraint("batch_id", "row_no", name="uq_import_rows_batch_row"),
        )
        op.create_index("ix_import_rows_batch", "import_rows", ["batch_id"])
    if "merchant_rules" not in tables:
        op.create_table(
            "merchant_rules",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("user_id", sa.String(64), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("merchant_pattern", sa.String(120), nullable=False),
            sa.Column("category_id", sa.String(64), sa.ForeignKey("categories.id"), nullable=False),
            sa.Column("priority", sa.Integer(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    inspector = sa.inspect(bind)
    transaction_columns = {column["name"] for column in inspector.get_columns("transactions")}
    if "import_row_id" not in transaction_columns:
        with op.batch_alter_table("transactions") as batch:
            batch.add_column(sa.Column("import_row_id", sa.String(64), nullable=True))
        op.create_index(
            "uq_transactions_import_row_id",
            "transactions",
            ["import_row_id"],
            unique=True,
            sqlite_where=sa.text("import_row_id IS NOT NULL"),
        )
    _ensure_uncategorized(bind)


def _ensure_uncategorized(bind: sa.Connection) -> None:
    users = bind.execute(sa.text("SELECT id FROM users")).fetchall()
    for (user_id,) in users:
        for direction in ("income", "expense"):
            exists = bind.execute(
                sa.text(
                    "SELECT 1 FROM categories WHERE user_id = :user_id AND name = 'Uncategorized' AND direction = :direction"
                ),
                {"user_id": user_id, "direction": direction},
            ).first()
            if exists is None:
                bind.execute(
                    sa.text(
                        "INSERT INTO categories (id, user_id, name, direction, is_system, is_active) "
                        "VALUES (:id, :user_id, 'Uncategorized', :direction, 1, 1)"
                    ),
                    {"id": f"cat-{direction}-uncategorized", "user_id": user_id, "direction": direction},
                )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    indexes = {index["name"] for index in inspector.get_indexes("transactions")}
    if "uq_transactions_import_row_id" in indexes:
        op.drop_index("uq_transactions_import_row_id", table_name="transactions")
    columns = {column["name"] for column in inspector.get_columns("transactions")}
    if "import_row_id" in columns:
        with op.batch_alter_table("transactions") as batch:
            batch.drop_column("import_row_id")
    for table in ("import_rows", "merchant_rules", "import_batches"):
        if table in inspector.get_table_names():
            op.drop_table(table)
