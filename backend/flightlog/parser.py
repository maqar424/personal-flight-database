"""Read flight logs (CSV + KML) and work out the facts about a flight.

Tested against 136 real logs. The rules and the reasons for them are in docs/log-format.md.
This module has no database or web code in it: bytes in, dataclasses out.
"""

from __future__ import annotations

import csv
import html
import io
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import pairwise
from zoneinfo import ZoneInfo

from defusedxml import ElementTree
from geographiclib.geodesic import Geodesic

KML = "{http://www.opengis.net/kml/2.2}"
CSV_HEADER = ["Timestamp", "UTC", "Callsign", "Position", "Altitude", "Speed", "Direction"]

BRACKET_S = 120  # take-off/landing is exact if ground and air samples are this close together
SILENCE_S = 900  # no signal for longer than this makes a push-back or parking time unusable
STAND_KM = 0.04  # GPS scatter of a parked aircraft
MOVED_KM = 0.08  # further than this from the stand means it has left
TELEPORT_KMH = 1500  # faster than any airliner: a GPS glitch, not a movement


class LogError(ValueError):
    """The file is not a flight log we can read. The message is safe to show to the user."""


@dataclass(frozen=True, slots=True)
class Point:
    ts: int  # Unix seconds, UTC
    lat: float
    lon: float
    altitude_ft: int  # 0 on the ground
    speed_kt: int
    heading: int


@dataclass(slots=True)
class Header:
    """What the KML says about the flight."""

    callsign: str
    flight_number: str | None = None
    airline: str | None = None
    origin: str | None = None
    origin_city: str | None = None
    destination: str | None = None
    destination_city: str | None = None
    type_code: str | None = None
    model: str | None = None
    registration: str | None = None
    scheduled_departure: datetime | None = None
    actual_departure: datetime | None = None
    scheduled_arrival: datetime | None = None
    actual_arrival: datetime | None = None
    source: str = "flightradar24"


@dataclass(slots=True)
class Times:
    takeoff: datetime
    landing: datetime
    takeoff_source: str  # track | header | first_point
    landing_source: str  # track | header | last_point
    off_block: datetime | None
    on_block: datetime | None


@dataclass(slots=True)
class LogPair:
    """One flight as uploaded: a KML, and the CSV that belongs to it if there is one."""

    header: Header
    points: list[Point]
    kml_name: str
    kml: bytes
    csv_name: str | None = None
    csv: bytes | None = None


@dataclass(slots=True)
class LoneCsv:
    """A CSV without its KML. Not enough for a new flight, but it may belong to one that is already stored."""

    name: str
    data: bytes
    callsign: str
    first_ts: int


@dataclass(slots=True)
class PairResult:
    pairs: list[LogPair] = field(default_factory=list)
    lone_csvs: list[LoneCsv] = field(default_factory=list)
    errors: list[tuple[str, str]] = field(default_factory=list)  # (file name, message)


# --- reading files -----------------------------------------------------------------------------


def parse_csv(data: bytes) -> tuple[str, list[Point]]:
    """Return (callsign, points)."""
    try:
        reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
        if reader.fieldnames != CSV_HEADER:
            raise LogError("The CSV does not have the expected columns.")
        points, callsign = [], ""
        for row in reader:
            lat, lon = (float(x) for x in row["Position"].split(","))
            points.append(
                Point(int(row["Timestamp"]), lat, lon, int(row["Altitude"]), int(row["Speed"]), int(row["Direction"]))
            )
            callsign = callsign or row["Callsign"].strip()
    except LogError:
        raise
    except (UnicodeDecodeError, ValueError, TypeError, AttributeError, csv.Error) as exc:
        raise LogError("The CSV could not be read.") from exc
    return callsign, _clean(points)


def parse_kml(data: bytes) -> tuple[Header, list[Point]]:
    """Return (header, points). Accepts Flightradar24 exports and the plain adsb.lol variant."""
    try:
        document = ElementTree.fromstring(data).find(f"{KML}Document")
    except Exception as exc:  # malformed XML, or something defusedxml refuses
        raise LogError("The KML could not be read.") from exc
    if document is None:
        raise LogError("The KML has no Document.")

    number, _, callsign = (document.findtext(f"{KML}name") or "").strip().partition("/")
    if not callsign:
        raise LogError("The KML does not name a flight.")
    header = Header(callsign=callsign, flight_number=None if number in ("", "-") else number)
    extended = {
        d.get("name"): (d.findtext(f"{KML}value") or "").strip() or None
        for d in document.iterfind(f"{KML}ExtendedData/{KML}Data")
    }
    if extended:
        _read_extended(header, extended)
    else:
        _read_flightradar24(header, document.findtext(f"{KML}description") or "")

    points = []
    for folder in document.iterfind(f"{KML}Folder"):
        if folder.findtext(f"{KML}name") != "Route":
            continue
        for mark in folder.iterfind(f"{KML}Placemark"):
            points.append(_read_placemark(mark))
    return header, _clean(points)


def _read_placemark(mark) -> Point:
    try:
        when = datetime.fromisoformat(mark.findtext(f"{KML}TimeStamp/{KML}when").strip())
        lon, lat, *_ = mark.findtext(f"{KML}Point/{KML}coordinates").strip().split(",")
        text = re.sub(r"<[^>]+>", " ", mark.findtext(f"{KML}description"))
        altitude, speed, heading = (
            int(re.search(rf"{label}:\s*(-?[\d,]+)", text).group(1).replace(",", ""))
            for label in ("Altitude", "Speed", "Heading")
        )
        return Point(int(when.timestamp()), float(lat), float(lon), altitude, speed, heading)
    except (AttributeError, ValueError, TypeError) as exc:
        raise LogError("The KML has a position that could not be read.") from exc


def _read_extended(h: Header, x: dict[str, str | None]) -> None:
    h.airline, h.origin, h.destination = x.get("airline"), x.get("origin"), x.get("destination")
    h.type_code, h.model, h.registration = x.get("type_code"), x.get("model"), x.get("registration")
    h.source = "adsb.lol" if "adsb.lol" in (x.get("source") or "") else "other"


def _read_flightradar24(h: Header, box: str) -> None:
    def first(pattern: str) -> str | None:
        m = re.search(pattern, box, re.DOTALL)
        value = html.unescape(m.group(1)).strip() if m else ""
        return value if value not in ("", "-") else None

    airline = first(r"<br/>([^<]*)</div>")
    h.airline = re.sub(r"\s*\([^()]*\)$", "", airline) if airline else None  # "(Oneworld Livery)"
    for code, kind, iata, city in re.findall(
        r'/airport/(\w+)/(departures|arrivals)"><h3[^>]*>([^<]*)</h3>([^<]*)</a>', box
    ):
        iata, city = (iata.strip() or code).upper(), html.unescape(city).strip() or None
        if kind == "departures":
            h.origin, h.origin_city = iata, city
        else:
            h.destination, h.destination_city = iata, city
    h.type_code = first(r"Aircraft<span[^>]*>\(([^)]*)\)</span>")
    h.model = first(r"Aircraft<span[^>]*>\([^)]*\)</span><br>\s*<span[^>]*>([^<]*)</span>")
    h.registration = first(r"Registration<br>\s*<span[^>]*>(?:<a[^>]*>)?([^<]*)")

    def clock(label: str) -> datetime | None:
        value = first(rf'>{label} </span>\s*<span title="([^"]*)"')
        try:
            return datetime.strptime(value or "", "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
        except ValueError:
            return None

    h.scheduled_departure, h.actual_departure = clock("STD"), clock("ATD")
    h.scheduled_arrival, h.actual_arrival = clock("STA"), clock("ETA")


def _clean(points: Iterable[Point]) -> list[Point]:
    """Sort by time, keep one point per second, insist on something that flew."""
    by_time: dict[int, Point] = {}
    for p in points:
        by_time.setdefault(p.ts, p)
    result = [by_time[t] for t in sorted(by_time)]
    if sum(p.altitude_ft > 0 for p in result) < 2:
        raise LogError("The log has no airborne positions.")
    return result


def pair_files(files: Iterable[tuple[str, bytes]]) -> PairResult:
    """Match CSVs to KMLs by content (callsign and first timestamp), never by file name."""
    result, csvs = PairResult(), {}
    kmls: list[LogPair] = []
    for name, data in files:
        try:
            if name.lower().endswith(".csv"):
                callsign, points = parse_csv(data)
                csvs.setdefault((callsign, points[0].ts), []).append((name, data, points))
            elif name.lower().endswith(".kml"):
                header, points = parse_kml(data)
                kmls.append(LogPair(header, points, name, data))
            else:
                result.errors.append((name, "Only .csv and .kml files can be read."))
        except LogError as exc:
            result.errors.append((name, str(exc)))
    for pair in kmls:
        waiting = csvs.get((pair.header.callsign, pair.points[0].ts))
        if waiting:
            pair.csv_name, pair.csv, pair.points = waiting.pop(0)
        result.pairs.append(pair)
    for (callsign, first_ts), waiting in csvs.items():
        for name, data, _ in waiting:
            result.lone_csvs.append(LoneCsv(name, data, callsign, first_ts))
    return result


def file_name(header: Header, takeoff: datetime, timezone: str | None, kind: str) -> str:
    """The name a file is stored under, e.g. 2030-05-01_XX123_DUS-MUC.kml. The uploaded name is not kept.

    The date is the local one at the origin, so pass that airport's time zone.
    """
    date = takeoff.astimezone(ZoneInfo(timezone)) if timezone else takeoff
    number = header.flight_number or header.callsign
    route = f"{header.origin or 'unknown'}-{header.destination or 'unknown'}"
    # These come from the file, and the result ends up in an HTTP header: keep only harmless characters.
    number, route = (re.sub(r"[^A-Za-z0-9-]", "", text) for text in (number, route))
    return f"{date:%Y-%m-%d}_{number}_{route}.{kind}"


# --- working things out ------------------------------------------------------------------------


def flight_times(header: Header, points: list[Point]) -> Times:
    # First and last airborne sample, not the first change from 0: a low go-around also reads 0 ft.
    air = [i for i, p in enumerate(points) if p.altitude_ft > 0]
    a, b = air[0], air[-1]
    if a > 0 and points[a].ts - points[a - 1].ts <= BRACKET_S:
        takeoff, takeoff_source = _utc((points[a - 1].ts + points[a].ts) / 2), "track"
    elif header.actual_departure and header.actual_departure.timestamp() <= points[a].ts + 60:
        takeoff, takeoff_source = header.actual_departure, "header"
    else:
        takeoff, takeoff_source = _utc(points[a].ts), "first_point"
    if b + 1 < len(points) and points[b + 1].ts - points[b].ts <= BRACKET_S:
        landing, landing_source = _utc((points[b].ts + points[b + 1].ts) / 2), "track"
    elif header.actual_arrival and header.actual_arrival.timestamp() >= points[b].ts - 60:
        landing, landing_source = header.actual_arrival, "header"
    else:
        landing, landing_source = _utc(points[b].ts), "last_point"
    off = _left_stand(points[: a + 1])
    on = _left_stand(points[b:][::-1])
    return Times(takeoff, landing, takeoff_source, landing_source, _utc(off) if off else None, _utc(on) if on else None)


def _left_stand(points: list[Point]) -> int | None:
    """Last moment at the stand. Works for arrivals too if the points are reversed."""
    if len(points) < 4 or points[0].speed_kt > 5:
        return None  # the log starts while the aircraft is already moving
    stand = points[0]
    moved = next((i for i, p in enumerate(points) if _km(stand, p) > MOVED_KM), None)
    if not moved:
        return None
    last = max(i for i in range(moved) if _km(stand, points[i]) <= STAND_KM)
    if abs(points[last + 1].ts - points[last].ts) > SILENCE_S:
        return None
    return points[last].ts


def without_teleports(points: list[Point]) -> list[Point]:
    """Drop positions that would need an impossible speed. Common near GPS interference."""
    kept = points[:1]
    for p in points[1:]:
        km, seconds = _km(kept[-1], p), p.ts - kept[-1].ts
        if km > 3 and km / seconds * 3600 > TELEPORT_KMH:
            continue
        kept.append(p)
    return kept


def flown_km(points: list[Point], times: Times) -> float:
    """Distance over the ground between take-off and landing, as far as the track covers it."""
    start, end = times.takeoff.timestamp() - 1, times.landing.timestamp() + 1
    track = [p for p in without_teleports(points) if start <= p.ts <= end]
    return sum(_km(p, q) for p, q in pairwise(track))


def direct_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    return Geodesic.WGS84.Inverse(lat1, lon1, lat2, lon2)["s12"] / 1000


def shortest_route(lat1: float, lon1: float, lat2: float, lon2: float) -> list[list[float]]:
    """The line that `direct_km` measures, as [lon, lat] every 100 km at most. On a map it looks like an arc."""
    line = Geodesic.WGS84.InverseLine(lat1, lon1, lat2, lon2)
    steps = max(1, math.ceil(line.s13 / 100_000))
    places = [line.Position(line.s13 * i / steps) for i in range(steps + 1)]
    return [[round(p["lon2"], 4), round(p["lat2"], 4)] for p in places]


def simplify(points: list[Point], tolerance_deg: float = 0.02) -> list[Point]:
    """Douglas-Peucker, for drawing on a map."""
    keep, stack = {0, len(points) - 1}, [(0, len(points) - 1)]
    while stack:
        lo, hi = stack.pop()
        far, distance = 0, 0.0
        for i in range(lo + 1, hi):
            if (d := _off_line(points[i], points[lo], points[hi])) > distance:
                far, distance = i, d
        if distance > tolerance_deg:
            keep.add(far)
            stack += [(lo, far), (far, hi)]
    return [points[i] for i in sorted(keep)]


def _off_line(p: Point, a: Point, b: Point) -> float:
    dx, dy = b.lon - a.lon, b.lat - a.lat
    if not (length := math.hypot(dx, dy)):
        return math.hypot(p.lon - a.lon, p.lat - a.lat)
    return abs(dx * (a.lat - p.lat) - (a.lon - p.lon) * dy) / length


def _utc(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, UTC)


def _km(p: Point, q: Point) -> float:
    f1, f2 = math.radians(p.lat), math.radians(q.lat)
    h = math.sin((f2 - f1) / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(math.radians(q.lon - p.lon) / 2) ** 2
    return 2 * 6371.0088 * math.asin(min(1.0, math.sqrt(h)))
