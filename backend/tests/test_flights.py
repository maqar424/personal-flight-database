from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
KML, CSV, OLD = "XX123-3f0a1b2c.kml", "XX123_3f0a1b2c.csv", "old_airborne.kml"
DATA = {name: (FIXTURES / name).read_bytes() for name in (KML, CSV, OLD)}


def upload(client, *files) -> list[int]:
    """Files are fixture names or (name, content). Returns the ids of the new flights."""
    parts = [("files", (f, DATA[f]) if isinstance(f, str) else f) for f in files]
    return [entry["flight_id"] for entry in client.post("/api/uploads", files=parts).json()["added"]]


def test_no_flights(client):
    assert client.get("/api/flights").json() == []


def test_the_list_has_airports_aircraft_and_path_newest_first(client):
    new, old = upload(client, KML, CSV, OLD)
    flights = client.get("/api/flights").json()
    assert [f["id"] for f in flights] == [new, old]
    f = flights[0]
    assert (f["date"], f["flight_number"], f["callsign"]) == ("2030-05-01", "XX123", "XXX12A")
    assert f["origin"] == {
        "iata": "DUS",
        "name": "Düsseldorf Airport",
        "city": "Düsseldorf",
        "country": "DE",
        "lat": f["origin"]["lat"],
        "lon": f["origin"]["lon"],
        "timezone": "Europe/Berlin",
    }
    assert f["destination"]["iata"] == "MUC"
    assert f["aircraft"] == {"registration": "D-TEST", "type_code": "A20N", "model": "Airbus A320-251N"}
    assert (f["takeoff"], f["landing"]) == ("2030-05-01T08:09:30Z", "2030-05-01T08:58:30Z")
    assert (f["air_time_s"], f["block_time_s"]) == (49 * 60, 60 * 60)
    assert f["path"][0] == [6.7668, 51.2895]
    assert "track" not in f
    # What the old log lacks is null, not a guess.
    assert (flights[1]["takeoff_source"], flights[1]["scheduled_departure"], flights[1]["block_time_s"]) == (
        *("first_point", None),
        None,
    )


def test_the_date_is_the_local_one_at_the_origin(client):
    # Take-off at 08:09 UTC is still the evening before in Honolulu.
    upload(client, ("a.kml", DATA[KML].replace(b">DUS<", b">HNL<")))
    assert client.get("/api/flights").json()[0]["date"] == "2030-04-30"


def test_one_flight_has_every_track_point_and_its_files(client):
    lines = DATA[CSV].splitlines(keepends=True)
    parts = lines[25].split(b'"')
    lines[25] = b'"'.join([parts[0], b"10.0,10.0", parts[2]])  # a GPS error
    [flight_id] = upload(client, KML, ("glitch.csv", b"".join(lines)))
    f = client.get(f"/api/flights/{flight_id}").json()
    assert len(f["track"]) == len(lines) - 1
    assert f["track"][0] == [1903852800, 51.2895, 6.7668, 0, 0, 90]
    assert f["gps_errors"] == [f["track"][24][0]]
    assert f["files"] == [
        {"kind": "kml", "name": "2030-05-01_XX123_DUS-MUC.kml"},
        {"kind": "csv", "name": "2030-05-01_XX123_DUS-MUC.csv"},
    ]


def test_only_seat_and_notes_can_be_changed(client):
    [flight_id] = upload(client, KML)
    url = f"/api/flights/{flight_id}"
    before = client.get(url).json()

    assert client.patch(url, json={"seat": " 12A ", "notes": "Window\nseat"}).status_code == 204
    assert client.get(url).json() == {**before, "seat": "12A", "notes": "Window\nseat"}
    assert client.patch(url, json={"notes": ""}).status_code == 204  # the seat was not sent, so it stays
    assert client.get(url).json() == {**before, "seat": "12A", "notes": None}

    for body in ({"airline": "Other"}, {"seat": "1A", "flown_km": 1}, {"seat": 5}):
        assert client.patch(url, json=body).status_code == 422
    assert client.get(url).json()["seat"] == "12A"


def test_delete_removes_the_flight_with_its_track_and_files(client, conn):
    first, second = upload(client, KML, CSV, OLD)
    assert client.delete(f"/api/flights/{first}").status_code == 204
    assert [f["id"] for f in client.get("/api/flights").json()] == [second]
    for table in ("track_point", "flight_file"):
        assert conn.execute(f"SELECT DISTINCT flight_id FROM {table}").fetchall() == [(second,)]
    assert len(upload(client, KML, CSV)) == 1  # it can be uploaded again


@pytest.mark.parametrize(("kind", "uploaded"), [("kml", KML), ("csv", CSV)])
def test_a_download_is_the_uploaded_file_under_its_stored_name(client, kind, uploaded):
    [flight_id] = upload(client, KML, CSV)
    response = client.get(f"/api/flights/{flight_id}/files/{kind}")
    assert response.content == DATA[uploaded]
    assert response.headers["content-disposition"] == f'attachment; filename="2030-05-01_XX123_DUS-MUC.{kind}"'


def test_what_does_not_exist_is_404(client):
    [flight_id] = upload(client, KML)
    assert client.get(f"/api/flights/{flight_id}/files/csv").status_code == 404
    assert client.get(f"/api/flights/{flight_id}/files/exe").status_code == 422
    for missing in (0, flight_id + 1, 10**15):
        url = f"/api/flights/{missing}"
        assert client.get(url).status_code == 404
        assert client.patch(url, json={"seat": "1A"}).status_code == 404
        assert client.patch(url, json={}).status_code == 404
        assert client.delete(url).status_code == 404
        assert client.get(url + "/files/kml").status_code == 404
