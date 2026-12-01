from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.database import configure_sqlite


def test_alembic_upgrade_head_on_empty_database(tmp_path: Path, monkeypatch) -> None:
    database_path = tmp_path / "migrated.db"
    monkeypatch.setenv("FINPILOT_DATABASE_URL", f"sqlite:///{database_path}")
    get_settings.cache_clear()

    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "head")

    assert database_path.exists()
    engine = create_engine(f"sqlite:///{database_path}")
    configure_sqlite(engine)
    with engine.connect() as connection:
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        foreign_keys = connection.execute(text("PRAGMA foreign_keys")).scalar_one()
        tables = {
            row[0]
            for row in connection.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'"))
        }
    assert version == "0003_imports"
    assert foreign_keys == 1
    assert {"users", "accounts", "categories", "transactions", "import_batches", "import_rows", "merchant_rules"} <= tables
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO accounts "
                    "(id, user_id, name, type, opening_balance_cents, opening_balance_date, is_active, created_at, updated_at) "
                    "VALUES ('acct-1', 'missing-user', 'Cash', 'cash', 0, '2026-08-31', 1, '2026-08-31T00:00:00', '2026-08-31T00:00:00')"
                )
            )
    engine.dispose()
    get_settings.cache_clear()
