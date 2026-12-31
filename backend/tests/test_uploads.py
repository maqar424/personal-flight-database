import hashlib
from datetime import UTC, datetime
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
KML, CSV, OLD = "XX123-3f0a1b2c.kml", "XX123_3f0a1b2c.csv", "old_airborne.kml"
NAME, OLD_NAME = "2030-05-01_XX123_DUS-MUC", "2030-04-30_XXX99Z_DUS-MUC"
DATA = {name: (FIXTURES / name).read_bytes() for name in (KML, CSV, OLD)}
TABLES = ("flight", "flight_file", "track_point", "aircraft", "airport")


def upload(client, *files, **options):
    """Files are fixture names or (name, content)."""
    parts = [("files", (f, DATA[f]) if isinstance(f, str) else f) for f in files]
    response = client.post("/api/uploads", files=parts, **options)
    assert response.status_code == 200, response.text
    result = response.json()
    return (
        [(e["flight"], e["files"]) for e in result["added"]],
        [(e["flight"], e["files"]) for e in result["duplicates"]],
        [(e["file"], e["reason"]) for e in result["errors"]],
    )


def rows(conn) -> list:
    return [conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in TABLES]


def changed(old: bytes, new: bytes, name: str = KML) -> bytes:
    assert old in DATA[name]
    return DATA[name].replace(old, new)


def test_the_fixtures_are_two_flights_and_then_two_duplicates(client, conn):
    both = [(NAME, [KML, CSV]), (OLD_NAME, [OLD])]
    assert upload(client, CSV, KML, OLD) == (both, [], [])
    before = rows(conn)
    assert before[:2] == [2, 3]
    assert upload(client, CSV, KML, OLD) == ([], both, [])
    assert rows(conn) == before


def test_what_is_stored(client, conn):
    upload(client, KML, CSV)
    at = lambda hour, minute, second=0: datetime(2030, 5, 1, hour, minute, second, tzinfo=UTC)
    assert conn.execute("""
        SELECT callsign, flight_number, airline, registration, origin, destination, scheduled_departure,
               first_seen, takeoff, landing, takeoff_source, landing_source, off_block, on_block, log_source
        FROM flight
    """).fetchone() == (
        *("XXX12A", "XX123", "Example & Sons Air", "D-TEST", "DUS", "MUC", at(7, 55)),
        *(at(8, 0), at(8, 9, 30), at(8, 58, 30), "track", "track", at(8, 4), at(9, 4), "flightradar24"),
    )
    flown, direct, path = conn.execute("SELECT flown_km, direct_km, path FROM flight").fetchone()
    assert direct == pytest.approx(486, abs=3)
    assert 0.9 * direct < flown < 1.02 * direct
    assert path[0] == [6.7668, 51.2895]
    assert path[-1] == [11.7861, 48.3538]
    assert conn.execute("SELECT * FROM aircraft").fetchall() == [("D-TEST", "A20N", "Airbus A320-251N")]
    assert conn.execute("SELECT count(*), min(ts), max(altitude_ft) FROM track_point").fetchone() == (
        *(DATA[CSV].count(b"\n") - 1, at(8, 0)),
        33000,
    )


def test_files_are_stored_unchanged_but_under_a_new_name(client, conn):
    upload(client, KML, CSV)
    stored = conn.execute("SELECT kind, name, sha256, content FROM flight_file ORDER BY kind").fetchall()
    assert stored == [
        (kind, f"{NAME}.{kind}", hashlib.sha256(DATA[f]).digest(), DATA[f]) for kind, f in (("csv", CSV), ("kml", KML))
    ]


def test_a_csv_is_added_later_with_or_without_the_kml(client, conn):
    upload(client, KML)
    assert upload(client, KML, CSV) == ([(NAME, [CSV])], [(NAME, [KML])], [])
    conn.execute("DELETE FROM flight_file WHERE kind = 'csv'")
    assert upload(client, CSV) == ([(NAME, [CSV])], [], [])
    assert conn.execute("SELECT name, content FROM flight_file WHERE kind = 'csv'").fetchone() == (
        f"{NAME}.csv",
        DATA[CSV],
    )
    assert rows(conn)[:2] == [1, 2]


def test_a_csv_whose_flight_is_unknown_is_an_error(client, conn):
    added, duplicates, [(file, reason)] = upload(client, CSV)
    assert (added, duplicates, file) == ([], [], CSV)
    assert "matching KML is missing" in reason
    assert rows(conn)[0] == 0


def test_the_same_files_twice_in_one_upload(client, conn):
    copies = ("2030/copy.kml", DATA[KML]), ("2030/copy.csv", DATA[CSV])
    added, duplicates, errors = upload(client, KML, CSV, *copies)
    assert (added, errors) == ([(NAME, [KML, CSV])], [])
    assert duplicates == [(NAME, ["2030/copy.kml", "2030/copy.csv"])]
    # A second CSV without a second KML is a duplicate too, not a CSV whose KML is missing.
    conn.execute("TRUNCATE flight CASCADE")
    assert upload(client, KML, CSV, copies[1]) == ([(NAME, [KML, CSV])], [(NAME, ["2030/copy.csv"])], [])
    assert rows(conn)[:2] == [1, 2]


def test_bad_files_do_not_block_the_others(client, conn):
    files = [
        ("notes.txt", b"hello"),
        ("broken.kml", b"<kml"),
        ("no code.kml", changed(b">DUS<", b">EDXX<").replace(b"XXX12A", b"XXX1")),
        # Readable, but the database refuses it: the speed does not fit the column.
        ("too fast.kml", changed(b"420 kt", b"99999 kt").replace(b"XXX12A", b"XXX2")),
        # A year that no date can hold.
        ("far future.csv", CSV_HEAD + b'999999999999999,x,XXX3,"1,1",9,9,9\n999999999999998,x,XXX3,"1,1",9,9,9\n'),
        KML,
    ]
    added, duplicates, errors = upload(client, *files)
    assert (added, duplicates) == ([(NAME, [KML])], [])
    reasons = dict(errors)
    assert set(reasons) == {"notes.txt", "broken.kml", "no code.kml", "too fast.kml", "far future.csv"}
    assert reasons["no code.kml"] == "“EDXX” is not a three-character airport code."
    # Nothing of the refused flights is left, not even their airports.
    assert rows(conn)[0] == 1
    assert conn.execute("SELECT count(*) FROM airport WHERE name IS NULL").fetchone() == (0,)


CSV_HEAD = b"Timestamp,UTC,Callsign,Position,Altitude,Speed,Direction\n"


def test_an_unknown_airport_is_added_without_name_and_position(client, conn):
    assert conn.execute("SELECT FROM airport WHERE iata = 'QQ0'").fetchone() is None
    added, _, errors = upload(client, ("a.kml", changed(b">DUS<", b">QQ0<")))
    assert (added, errors) == ([("2030-05-01_XX123_QQ0-MUC", ["a.kml"])], [])
    assert conn.execute("SELECT * FROM airport WHERE iata = 'QQ0'").fetchone() == (
        *("QQ0", None, "Dusseldorf"),
        *(None, None, None, None),
    )
    assert conn.execute("SELECT direct_km FROM flight").fetchone() == (None,)


def test_the_type_of_an_aircraft_is_filled_in_later_but_never_overwritten(client, conn):
    aircraft = lambda: conn.execute("SELECT * FROM aircraft").fetchall()
    upload(client, ("a.kml", changed(b"(A20N)", b"()").replace(b"XXX12A", b"XXX1")))
    assert aircraft() == [("D-TEST", None, "Airbus A320-251N")]
    upload(client, KML)
    assert aircraft() == [("D-TEST", "A20N", "Airbus A320-251N")]
    upload(client, ("b.kml", changed(b"(A20N)", b"(B738)").replace(b"XXX12A", b"XXX2")))
    assert aircraft() == [("D-TEST", "A20N", "Airbus A320-251N")]


def test_gps_errors_are_left_out_of_the_map_line_only(client, conn):
    lines = DATA[CSV].splitlines(keepends=True)
    parts = lines[25].split(b'"')
    lines[25] = b'"'.join([parts[0], b"10.0,10.0", parts[2]])
    upload(client, KML, ("glitch.csv", b"".join(lines)))
    assert conn.execute("SELECT count(*) FROM track_point WHERE lat = 10").fetchone() == (1,)
    [path] = conn.execute("SELECT path FROM flight").fetchone()
    assert [10.0, 10.0] not in path


@pytest.mark.parametrize(("site", "status"), [("cross-site", 403), ("same-site", 403), ("same-origin", 200)])
def test_other_websites_cannot_upload(client, conn, site, status):
    response = client.post("/api/uploads", files=[("files", (KML, DATA[KML]))], headers={"Sec-Fetch-Site": site})
    assert response.status_code == status
    assert rows(conn)[0] == (1 if status == 200 else 0)
