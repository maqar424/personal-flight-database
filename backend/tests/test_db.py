import psycopg
import pytest

from flightlog import db


def count(conn, table: str) -> int:
    return conn.execute(psycopg.sql.SQL("SELECT count(*) FROM {}").format(psycopg.sql.Identifier(table))).fetchone()[0]


def test_first_start_creates_the_tables_and_loads_the_airports(conn):
    assert count(conn, "flight") == 0
    assert count(conn, "airport") == 9059
    assert conn.execute("SELECT name, city FROM airport WHERE iata = 'AAB'").fetchone() == (
        "Arrabury Airport",
        "Tanbar",
    )


def test_second_start_changes_nothing(conn):
    before = conn.execute("SELECT * FROM schema_migrations ORDER BY name").fetchall()
    db.prepare()
    assert conn.execute("SELECT * FROM schema_migrations ORDER BY name").fetchall() == before
    assert count(conn, "airport") == 9059


def test_tegel_is_added_to_a_list_that_was_loaded_without_it(conn):
    tegel = "SELECT * FROM airport WHERE iata = 'TXL'"
    migration = (db.DB_FILES / "migrations" / "005_add_tegel.sql").read_bytes()
    with conn.transaction(force_rollback=True):
        from_the_list = conn.execute(tegel).fetchone()
        conn.execute("DELETE FROM airport WHERE iata = 'TXL'")
        conn.execute(migration)
        assert conn.execute(tegel).fetchone() == from_the_list is not None
        # In a new database the table must stay empty, or the list would not be loaded.
        conn.execute("DELETE FROM airport")
        conn.execute(migration)
        assert count(conn, "airport") == 0


def test_a_broken_migration_leaves_nothing_behind(conn, tmp_path, monkeypatch):
    (tmp_path / "migrations").mkdir()
    (tmp_path / "migrations" / "999_broken.sql").write_text("CREATE TABLE half_done (); SELECT no_such_column;")
    monkeypatch.setattr(db, "DB_FILES", tmp_path)
    with pytest.raises(psycopg.errors.UndefinedColumn):
        db.prepare()
    assert conn.execute("SELECT to_regclass('half_done')").fetchone() == (None,)
    assert conn.execute("SELECT count(*) FROM schema_migrations WHERE name = '999_broken.sql'").fetchone() == (0,)


def test_the_media_user_can_link_to_flights_but_not_change_them(conn):
    with conn.transaction(force_rollback=True):
        conn.execute("""
            INSERT INTO flight (date, callsign, first_seen, takeoff, landing, takeoff_source, landing_source,
                                flown_km, max_altitude_ft, path, log_source)
            VALUES ('2030-05-01', 'XXX1', '2030-05-01 10:00Z', '2030-05-01 10:00Z', '2030-05-01 11:00Z', 'track', 'track',
                    500, 30000, '[]', 'test')
        """)
        conn.execute("SET LOCAL ROLE flight_media")
        for table in ("flight", "airport", "aircraft", "track_point"):
            count(conn, table)
        conn.execute("""
            CREATE TABLE media.item (flight_id integer REFERENCES public.flight ON DELETE SET NULL, path text);
            INSERT INTO media.item SELECT id, 'photo.jpg' FROM flight;
        """)

        for forbidden in (
            "INSERT INTO flight (callsign) VALUES ('XXX2')",
            "UPDATE flight SET notes = 'changed'",
            "DELETE FROM flight",
            "TRUNCATE flight CASCADE",
            "DELETE FROM track_point",
            "SELECT * FROM flight_file",
            "CREATE TABLE public.item ()",
        ):
            # The inner transaction undoes only the refused statement.
            with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
                conn.execute(forbidden)

        # The owner can still delete the flight in the app. The photo stays, without its link.
        conn.execute("RESET ROLE")
        assert conn.execute("DELETE FROM flight").rowcount == 1
        assert conn.execute("SELECT flight_id, path FROM media.item").fetchall() == [(None, "photo.jpg")]
