"""Store uploaded flight logs in the database."""

import hashlib
import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime

import psycopg
from psycopg.types.json import Jsonb

from flightlog import db, parser
from flightlog.parser import Header, LogError, LogPair, LoneCsv, Point

KML_MISSING = "The matching KML is missing. It holds the airline, airports and aircraft."

log = logging.getLogger(__name__)


@dataclass
class FlightFiles:
    """One flight, and the uploaded files that belong to it."""

    flight_id: int
    flight: str  # the stored file name without its ending, e.g. 2030-05-01_XX123_DUS-MUC
    files: list[str]
    was_manual: bool = False  # the log was added to a flight that had been entered by hand


@dataclass
class FileError:
    file: str
    reason: str


@dataclass
class UploadResult:
    """What happened to each uploaded file. Every file is in exactly one of the lists."""

    added: list[FlightFiles] = field(default_factory=list)
    duplicates: list[FlightFiles] = field(default_factory=list)
    errors: list[FileError] = field(default_factory=list)


def import_files(files: Iterable[tuple[str, bytes]]) -> UploadResult:
    """Store every flight in a transaction of its own, so that one bad file never blocks the others."""
    logs = parser.pair_files(files)
    result = UploadResult(errors=[FileError(name, reason) for name, reason in logs.errors])
    with db.connect(autocommit=True) as conn:
        # The lone CSVs come last: their flight may be among the pairs of this very upload.
        for item in [*logs.pairs, *logs.lone_csvs]:
            uploaded = _uploaded_files(item)
            try:
                was_manual = False
                with conn.transaction():
                    flight_id = _find_flight(conn, item)
                    if flight_id is None:
                        if isinstance(item, LoneCsv):
                            raise LogError(KML_MISSING)
                        flight_id, was_manual = _store_flight(conn, item.header, item.points)
                    flight, new = _add_files(conn, flight_id, item, uploaded)
            except LogError as exc:
                result.errors += [FileError(name, str(exc)) for name, _ in uploaded.values()]
            except Exception:  # whatever is wrong with this log, the next one may be fine
                log.exception("A flight could not be stored")
                reason = "The flight could not be stored. The app's log says why."
                result.errors += [FileError(name, reason) for name, _ in uploaded.values()]
            else:
                for target, kinds in ((result.added, new), (result.duplicates, uploaded.keys() - new)):
                    if kinds:
                        names = [name for kind, (name, _) in uploaded.items() if kind in kinds]
                        target.append(FlightFiles(flight_id, flight, names, was_manual))
    return result


def _uploaded_files(item: LogPair | LoneCsv) -> dict[str, tuple[str, bytes]]:
    """{kind: (uploaded name, content)}"""
    if isinstance(item, LoneCsv):
        return {"csv": (item.name, item.data)}
    files = {"kml": (item.kml_name, item.kml)}
    if item.csv is not None:
        files["csv"] = (item.csv_name, item.csv)
    return files


def _find_flight(conn: psycopg.Connection, item: LogPair | LoneCsv) -> int | None:
    if isinstance(item, LoneCsv):
        callsign, first_ts = item.callsign, item.first_ts
    else:
        callsign, first_ts = item.header.callsign, item.points[0].ts
    row = conn.execute(
        "SELECT id FROM flight WHERE callsign = %s AND first_seen = %s", (callsign, _utc(first_ts))
    ).fetchone()
    return row and row[0]


def _add_files(
    conn: psycopg.Connection, flight_id: int, item: LogPair | LoneCsv, uploaded: dict[str, tuple[str, bytes]]
) -> tuple[str, set[str]]:
    """Store the files the flight does not have yet. Return its stored name and the kinds that were new."""
    stored = dict(conn.execute("SELECT kind, name FROM flight_file WHERE flight_id = %s", (flight_id,)).fetchall())
    if stored:  # use the name the flight already has
        flight = next(iter(stored.values())).rpartition(".")[0]
    else:
        flight = _stored_name(conn, flight_id, item.header)
    new = uploaded.keys() - stored.keys()
    for kind in new:
        content = uploaded[kind][1]
        conn.execute(
            "INSERT INTO flight_file (flight_id, kind, name, sha256, content) VALUES (%s, %s, %s, %s, %s)",
            (flight_id, kind, f"{flight}.{kind}", hashlib.sha256(content).digest(), content),
        )
    return flight, new


def _stored_name(conn: psycopg.Connection, flight_id: int, header: Header) -> str:
    takeoff, timezone = conn.execute(
        "SELECT takeoff, timezone FROM flight LEFT JOIN airport ON iata = origin WHERE id = %s", (flight_id,)
    ).fetchone()
    return parser.file_name(header, takeoff, timezone, "kml").rpartition(".")[0]


def _store_flight(conn: psycopg.Connection, header: Header, points: list[Point]) -> tuple[int, bool]:
    """Return the id, and whether the flight had been entered by hand. Then it keeps its id, seat, notes and Rimowa."""
    _add_airport(conn, header.origin, header.origin_city)
    _add_airport(conn, header.destination, header.destination_city)
    if header.registration:
        # A log can lack the type. Fill it in when a later one has it, but never overwrite it.
        conn.execute(
            """
            INSERT INTO aircraft (registration, type_code, model) VALUES (%s, %s, %s)
            ON CONFLICT (registration) DO UPDATE
            SET type_code = coalesce(aircraft.type_code, excluded.type_code),
                model = coalesce(aircraft.model, excluded.model)
            """,
            (header.registration, header.type_code, header.model),
        )

    times = parser.flight_times(header, points)
    path = parser.simplify(parser.without_teleports(points))
    [date] = conn.execute(
        "SELECT (%s AT TIME ZONE coalesce((SELECT timezone FROM airport WHERE iata = %s), 'UTC'))::date",
        (times.takeoff, header.origin),
    ).fetchone()
    values = {
        "date": date,
        "callsign": header.callsign,
        "flight_number": header.flight_number,
        "airline": header.airline,
        "registration": header.registration,
        "origin": header.origin,
        "destination": header.destination,
        "scheduled_departure": header.scheduled_departure,
        "actual_departure": header.actual_departure,
        "scheduled_arrival": header.scheduled_arrival,
        "actual_arrival": header.actual_arrival,
        "first_seen": _utc(points[0].ts),
        "takeoff": times.takeoff,
        "landing": times.landing,
        "takeoff_source": times.takeoff_source,
        "landing_source": times.landing_source,
        "off_block": times.off_block,
        "on_block": times.on_block,
        "flown_km": parser.flown_km(points, times),
        "direct_km": _direct_km(conn, header.origin, header.destination),
        "max_altitude_ft": max(p.altitude_ft for p in points),
        "path": Jsonb([[p.lon, p.lat] for p in path]),
        "log_source": header.source,
    }
    manual = conn.execute(
        "SELECT id FROM flight WHERE NOT real_data AND date = %s AND origin = %s AND destination = %s",
        (date, header.origin, header.destination),
    ).fetchall()
    was_manual = len(manual) == 1  # with two of them, nobody can say which one it is
    if was_manual:
        [[flight_id]] = manual
        # What the log does not know stays as it was typed in.
        db.update(conn, "flight", flight_id, {k: v for k, v in values.items() if v is not None})
    else:
        flight_id = db.insert(conn, "flight", values)
    with (
        conn.cursor() as cur,
        cur.copy("COPY track_point (flight_id, ts, lat, lon, altitude_ft, speed_kt, heading) FROM STDIN") as copy,
    ):
        for p in points:
            copy.write_row((flight_id, _utc(p.ts), p.lat, p.lon, p.altitude_ft, p.speed_kt, p.heading))
    return flight_id, was_manual


def _add_airport(conn: psycopg.Connection, code: str | None, city: str | None) -> None:
    if code is None:
        return
    if not re.fullmatch("[A-Z0-9]{3}", code):
        raise LogError(f"“{code}” is not a three-character airport code.")
    conn.execute("INSERT INTO airport (iata, city) VALUES (%s, %s) ON CONFLICT DO NOTHING", (code, city))


def _direct_km(conn: psycopg.Connection, origin: str | None, destination: str | None) -> float | None:
    row = conn.execute(
        """
        SELECT o.lat, o.lon, d.lat, d.lon FROM airport o, airport d
        WHERE o.iata = %s AND d.iata = %s AND o.lat IS NOT NULL AND d.lat IS NOT NULL
        """,
        (origin, destination),
    ).fetchone()
    return parser.direct_km(*row) if row else None


def _utc(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, UTC)
