import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.database import get_engine


def test_sqlite_pragmas_and_foreign_keys(database_url: str) -> None:
    del database_url
    engine = get_engine()

    with engine.connect() as connection:
        foreign_keys = connection.execute(text("PRAGMA foreign_keys")).scalar_one()
        busy_timeout = connection.execute(text("PRAGMA busy_timeout")).scalar_one()

    assert foreign_keys == 1
    assert busy_timeout == 5000

    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE parent (id TEXT PRIMARY KEY)"))
        connection.execute(
            text("CREATE TABLE child (id TEXT PRIMARY KEY, parent_id TEXT REFERENCES parent(id))")
        )
        with pytest.raises(IntegrityError):
            connection.execute(text("INSERT INTO child (id, parent_id) VALUES ('c', 'missing')"))
