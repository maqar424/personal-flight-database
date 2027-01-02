"""Connect to PostgreSQL, and bring the database up to date when the app starts."""

import logging
from pathlib import Path

import psycopg
from psycopg import sql

DB_FILES = Path(__file__).parents[2] / "db"

log = logging.getLogger(__name__)


def connect(**options) -> psycopg.Connection:
    """Open a connection. Host, user and password come from the PG* environment variables."""
    return psycopg.connect(connect_timeout=5, **options)


def insert(conn: psycopg.Connection, table: str, values: dict[str, object]) -> int:
    """Add a row and return its id. The keys of `values` are column names."""
    query = sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING id").format(
        sql.Identifier(table),
        sql.SQL(", ").join(map(sql.Identifier, values)),
        sql.SQL(", ").join(map(sql.Placeholder, values)),
    )
    return conn.execute(query, values).fetchone()[0]


def update(conn: psycopg.Connection, table: str, row_id: int, values: dict[str, object]) -> None:
    """Change some columns of a row. The keys of `values` are column names."""
    columns = [sql.SQL("{} = {}").format(sql.Identifier(name), sql.Placeholder(name)) for name in values]
    query = sql.SQL("UPDATE {} SET {} WHERE id = {}").format(
        sql.Identifier(table), sql.SQL(", ").join(columns), sql.Literal(row_id)
    )
    conn.execute(query, values)


def prepare() -> None:
    """Apply new migrations, then fill the airport list if it is empty. Safe to run at every start."""
    # autocommit: each conn.transaction() block below is then a complete transaction of its own.
    with connect(autocommit=True) as conn:
        _migrate(conn)
        _seed_airports(conn)


def _migrate(conn: psycopg.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS schema_migrations (
            name        text PRIMARY KEY,
            applied_at  timestamptz NOT NULL DEFAULT now()
        )
    """)
    applied = {name for (name,) in conn.execute("SELECT name FROM schema_migrations")}
    new = [p for p in sorted((DB_FILES / "migrations").glob("*.sql")) if p.name not in applied]
    for path in new:
        # All or nothing: if a statement fails, neither the changes nor the record of them stay.
        with conn.transaction():
            conn.execute(path.read_bytes())
            conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,))
        log.info("Applied migration %s", path.name)
    if not new:
        log.info("No new migrations")


def _seed_airports(conn: psycopg.Connection) -> None:
    if conn.execute("SELECT EXISTS (SELECT FROM airport)").fetchone()[0]:
        return
    # COPY is PostgreSQL's bulk import. "HEADER match" makes it refuse a file with other columns.
    with conn.transaction(), conn.cursor() as cur:
        with cur.copy("""
            COPY airport (iata, name, city, country, lat, lon, timezone)
            FROM STDIN (FORMAT csv, HEADER match, ENCODING 'UTF8')
        """) as copy:
            copy.write((DB_FILES / "seed" / "airports.csv").read_bytes())
        log.info("Loaded %d airports", cur.rowcount)
