"""Read, change and delete stored flights, and add flights by hand."""

import psycopg
from psycopg.rows import class_row, dict_row
from psycopg.types.json import Jsonb

from flightlog import db, parser

# to_jsonb(row) puts a whole airport or aircraft into one column, as a nested object, or null if there is none.
SELECT = """
    SELECT f.id, f.callsign, f.flight_number, f.airline, f.log_source,
           f.date, f.real_data, f.rimowa,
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

# Without a take-off time, a flight is sorted in as if it had left at noon. Nothing else uses that time.
NEWEST_FIRST = """
    ORDER BY coalesce(f.takeoff, (f.date + time '12:00') AT TIME ZONE coalesce(o.timezone, 'UTC')) DESC, f.id DESC
"""

FROM_LOG = {"date", "origin", "destination", "flight_number", "airline"}  # can be typed in only without a log


class NotAllowed(ValueError):
    """The change makes no sense. The message is safe to show to the user."""


def all_flights() -> list[dict]:
    with db.connect(row_factory=dict_row) as conn:
        return conn.execute(SELECT + NEWEST_FIRST).fetchall()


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


def all_airports() -> list[dict]:
    """To choose from when a flight is added by hand."""
    with db.connect(row_factory=dict_row) as conn:
        return conn.execute("SELECT iata, name, city, country FROM airport ORDER BY iata").fetchall()


def add(values: dict[str, object]) -> int:
    """Add a flight that has no log. Needs at least `date`, `origin` and `destination`. Returns its id."""
    with db.connect() as conn:
        return db.insert(conn, "flight", values | _direct(conn, values["origin"], values["destination"]))


def change(flight_id: int, values: dict[str, object]) -> bool:
    """Set some columns. Return whether the flight exists."""
    with db.connect() as conn:
        row = conn.execute("SELECT real_data, origin, destination FROM flight WHERE id = %s", (flight_id,)).fetchone()
        if row is None:
            return False
        real_data, origin, destination = row
        if real_data and values.keys() & FROM_LOG:
            raise NotAllowed("This flight has a log, so its date, airports, number and airline cannot be changed.")
        if values.keys() & {"origin", "destination"}:
            values = values | _direct(conn, values.get("origin", origin), values.get("destination", destination))
        if values:
            db.update(conn, "flight", flight_id, values)
    return True


def _direct(conn: psycopg.Connection, origin: str, destination: str) -> dict[str, object]:
    """The distance and the line between two airports, as far as their positions are known."""
    if origin == destination:
        raise NotAllowed("The departure and the arrival airport are the same.")
    places = []
    for code in (origin, destination):
        place = conn.execute("SELECT lat, lon FROM airport WHERE iata = %s", (code,)).fetchone()
        if place is None:
            raise NotAllowed(f"There is no airport {code} in the list.")
        places += place
    if None in places:
        return {"direct_km": None, "path": Jsonb([])}
    return {"direct_km": parser.direct_km(*places), "path": Jsonb(parser.shortest_route(*places))}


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
