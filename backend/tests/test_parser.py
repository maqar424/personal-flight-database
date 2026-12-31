from datetime import UTC, datetime
from pathlib import Path

import pytest

from flightlog import parser

FIXTURES = Path(__file__).parent / "fixtures"
KML, CSV, OLD = "XX123-3f0a1b2c.kml", "XX123_3f0a1b2c.csv", "old_airborne.kml"


def read(name: str) -> tuple[str, bytes]:
    return name, (FIXTURES / name).read_bytes()


def at(hour: int, minute: int, second: int = 0) -> datetime:
    return datetime(2030, 5, 1, hour, minute, second, tzinfo=UTC)


@pytest.fixture
def pair() -> parser.LogPair:
    [pair] = parser.pair_files([read(CSV), read(KML)]).pairs
    return pair


def test_header(pair):
    h = pair.header
    assert (h.flight_number, h.callsign, h.airline) == ("XX123", "XXX12A", "Example & Sons Air")
    assert (h.origin, h.origin_city, h.destination, h.destination_city) == ("DUS", "Dusseldorf", "MUC", "Munich")
    assert (h.registration, h.type_code, h.model) == ("D-TEST", "A20N", "Airbus A320-251N")
    assert (h.scheduled_departure, h.actual_departure) == (at(7, 55), at(8, 10))
    assert (h.scheduled_arrival, h.actual_arrival) == (at(9, 5), at(8, 59))


def test_files_are_paired_by_content(pair):
    assert (pair.kml_name, pair.csv_name) == (KML, CSV)


def test_stored_file_name(pair):
    takeoff = parser.flight_times(pair.header, pair.points).takeoff
    assert parser.file_name(pair.header, takeoff, "Europe/Berlin", "kml") == "2030-05-01_XX123_DUS-MUC.kml"
    assert parser.file_name(pair.header, takeoff, None, "csv") == "2030-05-01_XX123_DUS-MUC.csv"


def test_stored_file_name_uses_the_local_date():
    header = parser.Header("XXX1", "XX1", origin="JFK", destination="FRA")
    after_midnight_utc = datetime(2030, 5, 2, 1, 30, tzinfo=UTC)
    assert parser.file_name(header, after_midnight_utc, "America/New_York", "kml") == "2030-05-01_XX1_JFK-FRA.kml"


def test_stored_file_name_without_flight_number_or_with_odd_characters():
    header = parser.Header('XX/9"\r\n..', origin="DUS")
    assert parser.file_name(header, at(8, 0), "Europe/Berlin", "kml") == "2030-05-01_XX9_DUS-unknown.kml"


def test_kml_alone_gives_the_same_points(pair):
    result = parser.pair_files([read(KML)])
    assert not result.errors
    assert result.pairs[0].csv is None
    assert result.pairs[0].points == pair.points


def test_times(pair):
    t = parser.flight_times(pair.header, pair.points)
    assert (t.off_block, t.takeoff, t.landing, t.on_block) == (at(8, 4), at(8, 9, 30), at(8, 58, 30), at(9, 4))
    assert (t.takeoff_source, t.landing_source) == ("track", "track")


def test_distance(pair):
    t = parser.flight_times(pair.header, pair.points)
    direct = parser.direct_km(51.2895, 6.7668, 48.3538, 11.7861)
    assert direct == pytest.approx(486, abs=3)
    # The track is sampled once a minute, so the first and last stretch are cut short.
    assert 0.9 * direct < parser.flown_km(pair.points, t) < 1.02 * direct


def test_log_without_clocks_flight_number_or_ground():
    [old] = parser.pair_files([read(OLD)]).pairs
    t = parser.flight_times(old.header, old.points)
    assert old.header.flight_number is None
    assert old.header.scheduled_departure is None
    assert (t.takeoff_source, t.landing_source) == ("first_point", "last_point")
    assert (t.off_block, t.on_block) == (None, None)


def test_touching_zero_feet_in_the_middle_is_not_a_landing(pair):
    points = list(pair.points)
    middle = len(points) // 2
    points[middle] = parser.Point(*[getattr(points[middle], f) for f in ("ts", "lat", "lon")], 0, 140, 122)
    assert parser.flight_times(pair.header, points).landing == at(8, 58, 30)


def test_teleports_are_dropped(pair):
    points = list(pair.points)
    p = points[20]
    points[20] = parser.Point(p.ts, p.lat + 5, p.lon, p.altitude_ft, p.speed_kt, p.heading)
    assert len(parser.without_teleports(points)) == len(points) - 1


@pytest.mark.parametrize(
    ("name", "data", "message"),
    [
        ("notes.txt", b"hello", "Only .csv and .kml"),
        ("broken.kml", b"<kml", "could not be read"),
        ("other.kml", b'<kml xmlns="http://www.opengis.net/kml/2.2"/>', "no Document"),
        ("other.csv", b"a,b\n1,2\n", "expected columns"),
        ("empty.csv", b"Timestamp,UTC,Callsign,Position,Altitude,Speed,Direction\n", "no airborne positions"),
        ("bad.csv", b"Timestamp,UTC,Callsign,Position,Altitude,Speed,Direction\n1,x,Y\n", "could not be read"),
        ("binary.csv", b"\xff\xfe\x00\x01", "could not be read"),
        (
            "bomb.kml",
            b'<!DOCTYPE k [<!ENTITY a "aaaa">]><kml xmlns="http://www.opengis.net/kml/2.2"><Document>&a;</Document></kml>',
            "could not be read",
        ),
    ],
)
def test_bad_files_get_a_clear_message(name, data, message):
    result = parser.pair_files([(name, data)])
    assert not result.pairs
    [(bad, text)] = result.errors
    assert bad == name
    assert message in text


def test_a_csv_without_its_kml_is_kept_apart(pair):
    result = parser.pair_files([read(CSV)])
    assert not result.pairs
    assert not result.errors
    [lone] = result.lone_csvs
    assert (lone.name, lone.callsign, lone.first_ts) == (CSV, pair.header.callsign, pair.points[0].ts)


def test_one_bad_file_does_not_stop_the_others():
    result = parser.pair_files([("broken.kml", b"<kml"), read(KML), read(CSV)])
    assert len(result.pairs) == 1
    assert len(result.errors) == 1
