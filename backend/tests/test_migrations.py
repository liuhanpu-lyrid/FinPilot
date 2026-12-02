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
    assert version == "0006_agent"
    assert foreign_keys == 1
    assert {
        "users",
        "accounts",
        "categories",
        "transactions",
        "import_batches",
        "import_rows",
        "merchant_rules",
        "budgets",
        "account_month_coverage",
        "savings_goals",
        "goal_allocations",
        "agent_sessions",
        "agent_messages",
        "agent_runs",
        "agent_tool_calls",
    } <= tables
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


def test_upgrade_m2_database_to_0004_preserves_ledger_rows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    database_path = tmp_path / "m2.db"
    monkeypatch.setenv("FINPILOT_DATABASE_URL", f"sqlite:///{database_path}")
    get_settings.cache_clear()
    engine = create_engine(f"sqlite:///{database_path}")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
        connection.execute(text("INSERT INTO alembic_version (version_num) VALUES ('0003_imports')"))
        connection.execute(
            text(
                "CREATE TABLE users (id VARCHAR(64) PRIMARY KEY, display_name VARCHAR(80) NOT NULL, "
                "currency VARCHAR(3) NOT NULL, timezone VARCHAR(64) NOT NULL, created_at DATETIME NOT NULL)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE accounts (id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, name VARCHAR(80) NOT NULL, "
                "type VARCHAR(16) NOT NULL, opening_balance_cents BIGINT NOT NULL, opening_balance_date DATE NOT NULL, "
                "is_active BOOLEAN NOT NULL, created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE transactions (id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, "
                "account_id VARCHAR(64) NOT NULL, transacted_on DATE NOT NULL, kind VARCHAR(16) NOT NULL, "
                "amount_cents BIGINT NOT NULL, description TEXT NOT NULL)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO users (id, display_name, currency, timezone, created_at) "
                "VALUES ('default-user', 'Demo User', 'HKD', 'Asia/Hong_Kong', '2026-01-01T00:00:00')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO accounts (id, user_id, name, type, opening_balance_cents, opening_balance_date, "
                "is_active, created_at, updated_at) VALUES "
                "('acct-m2', 'default-user', 'Legacy Bank', 'bank', 200000, '2026-08-31', 1, "
                "'2026-08-31T00:00:00', '2026-08-31T00:00:00')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO transactions (id, user_id, account_id, transacted_on, kind, amount_cents, description) "
                "VALUES ('tx-m2', 'default-user', 'acct-m2', '2026-09-02', 'expense', -35000, 'Legacy lunch')"
            )
        )
    engine.dispose()
    command.upgrade(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head")
    engine = create_engine(f"sqlite:///{database_path}")
    with engine.connect() as connection:
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        preserved = connection.execute(
            text("SELECT amount_cents, description, transacted_on FROM transactions WHERE id = 'tx-m2'")
        ).one()
        opening = connection.execute(
            text("SELECT opening_balance_cents, name FROM accounts WHERE id = 'acct-m2'")
        ).one()
        tables = {row[0] for row in connection.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'"))}
        budget_count = connection.execute(text("SELECT COUNT(*) FROM budgets")).scalar_one()
    assert version == "0006_agent"
    assert preserved == (-35000, "Legacy lunch", "2026-09-02")
    assert opening == (200000, "Legacy Bank")
    assert {"budgets", "account_month_coverage", "savings_goals", "goal_allocations"} <= tables
    assert budget_count == 0
    engine.dispose()
    get_settings.cache_clear()


def test_upgrade_m3a_database_to_0005_preserves_budget_and_ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    database_path = tmp_path / "m3a.db"
    monkeypatch.setenv("FINPILOT_DATABASE_URL", f"sqlite:///{database_path}")
    get_settings.cache_clear()
    engine = create_engine(f"sqlite:///{database_path}")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
        connection.execute(text("INSERT INTO alembic_version (version_num) VALUES ('0004_analytics')"))
        connection.execute(
            text(
                "CREATE TABLE users (id VARCHAR(64) PRIMARY KEY, display_name VARCHAR(80) NOT NULL, "
                "currency VARCHAR(3) NOT NULL, timezone VARCHAR(64) NOT NULL, created_at DATETIME NOT NULL)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE accounts (id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, name VARCHAR(80) NOT NULL, "
                "type VARCHAR(16) NOT NULL, opening_balance_cents BIGINT NOT NULL, opening_balance_date DATE NOT NULL, "
                "is_active BOOLEAN NOT NULL, created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE transactions (id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, "
                "account_id VARCHAR(64) NOT NULL, transacted_on DATE NOT NULL, kind VARCHAR(16) NOT NULL, "
                "amount_cents BIGINT NOT NULL, description TEXT NOT NULL)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE budgets (id VARCHAR(64) PRIMARY KEY, user_id VARCHAR(64) NOT NULL, month VARCHAR(7) NOT NULL, "
                "category_id VARCHAR(64) NOT NULL, limit_cents BIGINT NOT NULL, created_at DATETIME NOT NULL, "
                "updated_at DATETIME NOT NULL)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO users (id, display_name, currency, timezone, created_at) "
                "VALUES ('default-user', 'Demo User', 'HKD', 'Asia/Hong_Kong', '2026-01-01T00:00:00')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO accounts (id, user_id, name, type, opening_balance_cents, opening_balance_date, "
                "is_active, created_at, updated_at) VALUES "
                "('acct-m3a', 'default-user', 'Analytics Bank', 'bank', 80000, '2026-08-31', 1, "
                "'2026-08-31T00:00:00', '2026-08-31T00:00:00')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO transactions (id, user_id, account_id, transacted_on, kind, amount_cents, description) "
                "VALUES ('tx-m3a', 'default-user', 'acct-m3a', '2026-10-04', 'expense', -12500, 'Legacy fare')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO budgets (id, user_id, month, category_id, limit_cents, created_at, updated_at) "
                "VALUES ('budget-m3a', 'default-user', '2026-10', 'cat-expense-dining', 100000, "
                "'2026-10-01T00:00:00', '2026-10-01T00:00:00')"
            )
        )
    engine.dispose()
    command.upgrade(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head")
    engine = create_engine(f"sqlite:///{database_path}")
    configure_sqlite(engine)
    with engine.connect() as connection:
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        preserved = connection.execute(
            text("SELECT amount_cents, description FROM transactions WHERE id = 'tx-m3a'")
        ).one()
        opening = connection.execute(text("SELECT opening_balance_cents FROM accounts WHERE id = 'acct-m3a'")).one()
        budget = connection.execute(text("SELECT limit_cents, month FROM budgets WHERE id = 'budget-m3a'")).one()
        goal_count = connection.execute(text("SELECT COUNT(*) FROM savings_goals")).scalar_one()
        allocation_count = connection.execute(text("SELECT COUNT(*) FROM goal_allocations")).scalar_one()
        agent_sessions = connection.execute(text("SELECT COUNT(*) FROM agent_sessions")).scalar_one()
    assert version == "0006_agent"
    assert preserved == (-12500, "Legacy fare")
    assert opening == (80000,)
    assert budget == (100000, "2026-10")
    assert goal_count == 0
    assert allocation_count == 0
    assert agent_sessions == 0
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO savings_goals (id, user_id, name, target_cents, initial_allocated_cents, "
                    "duration_months, deadline_on, status, created_on, created_at, updated_at) "
                    "VALUES ('goal-bad', 'default-user', 'Bad', 0, 0, 6, '2026-12-31', 'active', "
                    "'2026-12-01', '2026-12-01T00:00:00', '2026-12-01T00:00:00')"
                )
            )
    engine.dispose()
    get_settings.cache_clear()


def test_upgrade_0005_to_0006_preserves_goals_and_starts_agent_tables_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database_path = tmp_path / "m3b.db"
    monkeypatch.setenv("FINPILOT_DATABASE_URL", f"sqlite:///{database_path}")
    get_settings.cache_clear()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "0005_planning")
    engine = create_engine(f"sqlite:///{database_path}")
    configure_sqlite(engine)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users (id, display_name, currency, timezone, created_at) "
                "VALUES ('default-user', 'Demo User', 'HKD', 'Asia/Hong_Kong', '2026-12-02T00:00:00')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO savings_goals (id, user_id, name, target_cents, initial_allocated_cents, "
                "duration_months, deadline_on, status, created_on, created_at, updated_at) "
                "VALUES ('goal-keep', 'default-user', 'Kept', 2000000, 0, 6, '2027-06-02', 'active', "
                "'2026-12-02', '2026-12-02T00:00:00', '2026-12-02T00:00:00')"
            )
        )
    engine.dispose()
    command.upgrade(config, "head")
    engine = create_engine(f"sqlite:///{database_path}")
    configure_sqlite(engine)
    with engine.connect() as connection:
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        goal = connection.execute(text("SELECT name, target_cents FROM savings_goals WHERE id = 'goal-keep'")).one()
        counts = {
            name: connection.execute(text(f"SELECT COUNT(*) FROM {name}")).scalar_one()
            for name in ("agent_sessions", "agent_messages", "agent_runs", "agent_tool_calls")
        }
    assert version == "0006_agent"
    assert goal == ("Kept", 2000000)
    assert counts == {
        "agent_sessions": 0,
        "agent_messages": 0,
        "agent_runs": 0,
        "agent_tool_calls": 0,
    }
    engine.dispose()
    get_settings.cache_clear()


def test_upgrade_0002_to_0006_preserves_transaction_amount(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    database_path = tmp_path / "m1.db"
    monkeypatch.setenv("FINPILOT_DATABASE_URL", f"sqlite:///{database_path}")
    get_settings.cache_clear()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "0002_ledger")
    engine = create_engine(f"sqlite:///{database_path}")
    configure_sqlite(engine)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users (id, display_name, currency, timezone, created_at) "
                "VALUES ('default-user', 'Demo User', 'HKD', 'Asia/Hong_Kong', '2026-08-31T00:00:00')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO categories (id, user_id, name, direction, is_system, is_active) "
                "VALUES ('cat-m1', 'default-user', 'Transport', 'expense', 0, 1)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO accounts (id, user_id, name, type, opening_balance_cents, opening_balance_date, "
                "is_active, created_at, updated_at) VALUES "
                "('acct-m1', 'default-user', 'Legacy Cash', 'cash', 50000, '2026-08-31', 1, "
                "'2026-08-31T00:00:00', '2026-08-31T00:00:00')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO transactions (id, user_id, account_id, transacted_on, kind, amount_cents, "
                "description, category_id, classification_source, review_status, source, created_at, updated_at) "
                "VALUES ('tx-m1', 'default-user', 'acct-m1', '2026-09-02', 'expense', -4800, "
                "'Legacy bus', 'cat-m1', 'manual', 'confirmed', 'manual', "
                "'2026-09-02T00:00:00', '2026-09-02T00:00:00')"
            )
        )
    engine.dispose()
    command.upgrade(config, "head")
    engine = create_engine(f"sqlite:///{database_path}")
    configure_sqlite(engine)
    with engine.connect() as connection:
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        preserved = connection.execute(
            text("SELECT amount_cents, description FROM transactions WHERE id = 'tx-m1'")
        ).one()
        opening = connection.execute(text("SELECT opening_balance_cents FROM accounts WHERE id = 'acct-m1'")).scalar_one()
        agent_sessions = connection.execute(text("SELECT COUNT(*) FROM agent_sessions")).scalar_one()
    assert version == "0006_agent"
    assert preserved == (-4800, "Legacy bus")
    assert opening == 50000
    assert agent_sessions == 0
    engine.dispose()
    get_settings.cache_clear()
