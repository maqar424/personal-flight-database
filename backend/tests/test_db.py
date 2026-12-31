import psycopg
import pytest

from flightlog import db


def count(conn, table: str) -> int:
    return conn.execute(psycopg.sql.SQL("SELECT count(*) FROM {}").format(psycopg.sql.Identifier(table))).fetchone()[0]


def test_first_start_creates_the_tables_and_loads_the_airports(conn):
    assert count(conn, "flight") == 0
    assert count(conn, "airport") == 9058
    assert conn.execute("SELECT name, city FROM airport WHERE iata = 'AAB'").fetchone() == (
        "Arrabury Airport",
        "Tanbar",
    )


def test_second_start_changes_nothing(conn):
    before = conn.execute("SELECT * FROM schema_migrations ORDER BY name").fetchall()
    db.prepare()
    assert conn.execute("SELECT * FROM schema_migrations ORDER BY name").fetchall() == before
    assert count(conn, "airport") == 9058


def test_a_broken_migration_leaves_nothing_behind(conn, tmp_path, monkeypatch):
    (tmp_path / "migrations").mkdir()
    (tmp_path / "migrations" / "999_broken.sql").write_text("CREATE TABLE half_done (); SELECT no_such_column;")
    monkeypatch.setattr(db, "DB_FILES", tmp_path)
    with pytest.raises(psycopg.errors.UndefinedColumn):
        db.prepare()
    assert conn.execute("SELECT to_regclass('half_done')").fetchone() == (None,)
    assert conn.execute("SELECT count(*) FROM schema_migrations WHERE name = '999_broken.sql'").fetchone() == (0,)
