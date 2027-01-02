"""Flights that are added by hand, and what happens when their log turns up later."""

from pathlib import Path

import psycopg
import pytest

FIXTURES = Path(__file__).parent / "fixtures"
KML, CSV = "XX123-3f0a1b2c.kml", "XX123_3f0a1b2c.csv"
DATA = {name: (FIXTURES / name).read_bytes() for name in (KML, CSV)}
FLIGHT = {"date": "2030-05-01", "origin": "DUS", "destination": "MUC"}  # the same as in the log


def add(client, **values) -> int:
    response = client.post("/api/flights", json=FLIGHT | values)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def upload(client, *files) -> dict:
    return client.post("/api/uploads", files=[("files", (f, DATA[f])) for f in files]).json()


def test_only_date_and_airports_are_needed(client):
    flight_id = add(client)
    [f] = client.get("/api/flights").json()
    assert (f["id"], f["date"], f["origin"]["iata"], f["destination"]["iata"]) == (
        flight_id,
        "2030-05-01",
        "DUS",
        "MUC",
    )
    assert (f["real_data"], f["rimowa"]) == (False, False)
    assert f["direct_km"] == pytest.approx(486, abs=3)
    # Nothing that only a log can tell is made up.
    unknown = ("callsign", "takeoff", "landing", "takeoff_source", "landing_source", "air_time_s", "flown_km")
    assert [f[name] for name in (*unknown, "max_altitude_ft", "aircraft", "log_source")] == [None] * 10
    details = client.get(f"/api/flights/{flight_id}").json()
    assert (details["track"], details["files"], details["gps_errors"]) == ([], [], [])


def test_the_line_is_the_shortest_route(client):
    add(client, origin="FRA", destination="LAX")
    [f] = client.get("/api/flights").json()
    path = f["path"]
    for end, airport in ((path[0], f["origin"]), (path[-1], f["destination"])):
        assert end == pytest.approx([airport["lon"], airport["lat"]], abs=0.001)
    assert max(lat for _, lat in path) > 60  # over Greenland, far north of both airports
    assert len(path) == pytest.approx(f["direct_km"] / 100, abs=2)


def test_everything_that_can_be_typed_in(client):
    add(client, flight_number=" xx 123 ", airline="Example Air", seat="12A", notes="", rimowa=True)
    [f] = client.get("/api/flights").json()
    assert (f["flight_number"], f["airline"], f["seat"], f["notes"], f["rimowa"]) == (
        *("XX123", "Example Air", "12A"),
        *(None, True),
    )


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"destination": "DUS"}, "The departure and the arrival airport are the same."),
        ({"destination": "QQ0"}, "There is no airport QQ0 in the list."),
        ({"destination": "munich"}, None),
        ({"date": "2030-02-30"}, None),
        ({"date": None}, None),
        ({"takeoff": "2030-05-01T08:00:00Z"}, None),
        ({"real_data": True}, None),
    ],
)
def test_wrong_input_is_refused(client, values, message):
    response = client.post("/api/flights", json=FLIGHT | values)
    assert response.status_code == 422
    if message:
        assert response.json()["detail"] == message
    assert client.get("/api/flights").json() == []


def test_a_manual_flight_can_be_corrected(client):
    flight_id = add(client, seat="12A")
    url = f"/api/flights/{flight_id}"
    assert client.patch(url, json={"date": "2030-05-02", "destination": "LAX", "airline": "Other"}).status_code == 204
    f = client.get(url).json()
    assert (f["date"], f["destination"]["iata"], f["airline"], f["seat"]) == ("2030-05-02", "LAX", "Other", "12A")
    assert f["direct_km"] > 9000  # distance and line move along
    assert f["path"][-1] == pytest.approx([f["destination"]["lon"], f["destination"]["lat"]], abs=0.001)
    assert client.patch(url, json={"origin": "LAX"}).status_code == 422
    assert client.patch(url, json={"date": None}).status_code == 422
    assert client.get(url).json() == f


def test_facts_from_a_log_cannot_be_changed_but_rimowa_can(client):
    upload(client, KML)
    [before] = client.get("/api/flights").json()
    url = f"/api/flights/{before['id']}"
    assert (before["real_data"], before["rimowa"]) == (True, False)
    for body in ({"date": "2030-05-02"}, {"origin": "LAX"}, {"flight_number": "X1", "rimowa": True}):
        assert client.patch(url, json=body).status_code == 422
    assert client.patch(url, json={"rimowa": True}).status_code == 204
    assert client.get("/api/flights").json() == [before | {"rimowa": True}]
    assert client.patch(url, json={"rimowa": False}).status_code == 204
    assert client.get("/api/flights").json() == [before]


def test_a_log_fills_in_the_manual_flight(client):
    flight_id = add(client, seat="12A", notes="Nice", rimowa=True, airline="Typed Air", flight_number="XX999")
    result = upload(client, KML, CSV)
    assert [(e["flight_id"], e["was_manual"]) for e in result["added"]] == [(flight_id, True)]
    [filled] = client.get("/api/flights").json()
    assert (filled["seat"], filled["notes"], filled["rimowa"]) == ("12A", "Nice", True)
    # Apart from these it is the same as a flight that was uploaded straight away: the log knows better.
    client.delete(f"/api/flights/{flight_id}")
    assert upload(client, KML, CSV)["added"][0]["was_manual"] is False
    [uploaded] = client.get("/api/flights").json()
    assert filled == uploaded | {"id": flight_id, "seat": "12A", "notes": "Nice", "rimowa": True}


def test_what_the_log_does_not_know_stays(client):
    add(client, flight_number="XX999")
    log = DATA[KML].replace(b"XX123/XXX12A", b"-/XXX12A")
    assert log != DATA[KML]
    client.post("/api/uploads", files=[("files", (KML, log))])
    [f] = client.get("/api/flights").json()
    assert (f["real_data"], f["flight_number"]) == (True, "XX999")


@pytest.mark.parametrize("other", [{"date": "2030-05-02"}, {"origin": "CGN"}, {"origin": "MUC", "destination": "DUS"}])
def test_a_log_leaves_other_manual_flights_alone(client, other):
    add(client, **other)
    assert upload(client, KML)["added"][0]["was_manual"] is False
    assert sorted(f["real_data"] for f in client.get("/api/flights").json()) == [False, True]


def test_a_log_does_not_choose_between_two_manual_flights(client):
    add(client)
    add(client)
    assert upload(client, KML)["added"][0]["was_manual"] is False
    assert len(client.get("/api/flights").json()) == 3


def test_flights_without_a_time_are_sorted_by_their_date(client):
    before, after = add(client, date="2030-04-30"), add(client, date="2030-05-02")
    log = upload(client, KML)["added"][0]["flight_id"]
    assert [f["id"] for f in client.get("/api/flights").json()] == [after, log, before]


def test_the_airports_to_choose_from(client):
    airports = client.get("/api/airports").json()
    assert len(airports) == 9059
    assert {"iata": "DUS", "name": "Düsseldorf Airport", "city": "Düsseldorf", "country": "DE"} in airports


def test_the_database_refuses_half_a_log(client, conn):
    flight_id = add(client)
    for change in ("takeoff = now()", "first_seen = now()", "flown_km = 1", "origin = NULL"):
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(f"UPDATE flight SET {change} WHERE id = {flight_id}")
    with pytest.raises(psycopg.errors.GeneratedAlways):
        conn.execute("UPDATE flight SET real_data = true")
