"""Read, change and delete stored flights."""

import psycopg
from psycopg.rows import class_row, dict_row

from flightlog import db, parser

# to_jsonb(row) puts a whole airport or aircraft into one column, as a nested object, or null if there is none.
# The date of a flight is the local date at the origin, so the database converts the take-off time to that zone.
SELECT = """
    SELECT f.id, f.callsign, f.flight_number, f.airline, f.log_source,
           (f.takeoff AT TIME ZONE coalesce(o.timezone, 'UTC'))::date AS date,
           to_jsonb(o) AS origin, to_jsonb(d) AS destination, to_jsonb(a) AS aircraft,
           f.scheduled_departure, f.scheduled_arrival, f.off_block, f.on_block,
           f.takeoff, f.landing, f.takeoff_source, f.landing_source,
           extract(epoch FROM f.air_time)::integer AS air_time_s,
           extract(epoch FROM f.block_time)::integer AS block_time_s,
           f.flown_km, f.direct_km, f.max_altitude_ft, f.seat, f.notes, f.path
    FROM flight f
    LEFT JOIN airport o ON o.iata = f.origin
    LEFT JOIN airport d ON d.iata = f.destination
    LEFT JOIN aircraft a ON a.registration = f.registration
"""


def all_flights() -> list[dict]:
    with db.connect(row_factory=dict_row) as conn:
        return conn.execute(SELECT + " ORDER BY f.takeoff DESC").fetchall()


def one_flight(flight_id: int) -> dict | None:
    """The flight with its files and every track point."""
    with db.connect(row_factory=dict_row) as conn:
        flight = conn.execute(SELECT + " WHERE f.id = %s", (flight_id,)).fetchone()
        if flight is None:
            return None
        flight["files"] = conn.execute(
            "SELECT kind, name FROM flight_file WHERE flight_id = %s ORDER BY kind DESC", (flight_id,)
        ).fetchall()
        with conn.cursor(row_factory=class_row(parser.Point)) as cur:
            points = cur.execute(
                """
                SELECT extract(epoch FROM ts)::bigint AS ts, lat, lon, altitude_ft, speed_kt, heading
                FROM track_point WHERE flight_id = %s ORDER BY ts
                """,
                (flight_id,),
            ).fetchall()
    # Lists instead of objects: there are thousands of points, and the names would be most of the response.
    flight["track"] = [[p.ts, p.lat, p.lon, p.altitude_ft, p.speed_kt, p.heading] for p in points]
    plausible = {p.ts for p in parser.without_teleports(points)}
    flight["gps_errors"] = [p.ts for p in points if p.ts not in plausible]
    return flight


def change(flight_id: int, values: dict[str, str | None]) -> bool:
    """Set `seat` and `notes`, or one of them. Return whether the flight exists."""
    with db.connect() as conn:
        found = conn.execute("SELECT FROM flight WHERE id = %s", (flight_id,)).rowcount
        for column, value in values.items():
            conn.execute(
                psycopg.sql.SQL("UPDATE flight SET {} = %s WHERE id = %s").format(psycopg.sql.Identifier(column)),
                (value, flight_id),
            )
    return found == 1


def delete(flight_id: int) -> bool:
    """Delete a flight. The database removes its track and files with it (ON DELETE CASCADE)."""
    with db.connect() as conn:
        return conn.execute("DELETE FROM flight WHERE id = %s", (flight_id,)).rowcount == 1


def stored_file(flight_id: int, kind: str) -> tuple[str, bytes] | None:
    """(stored name, content)"""
    with db.connect() as conn:
        return conn.execute(
            "SELECT name, content FROM flight_file WHERE flight_id = %s AND kind = %s", (flight_id, kind)
        ).fetchone()
