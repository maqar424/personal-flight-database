"""Checks against the real logs, if there are any in samples/ (git-ignored). Skipped otherwise."""

from pathlib import Path

import pytest

from flightlog import parser

SAMPLES = Path(__file__).parents[2] / "samples"
FILES = sorted(p for p in SAMPLES.rglob("*") if p.suffix.lower() in (".csv", ".kml"))

pytestmark = pytest.mark.skipif(not FILES, reason="no real logs in samples/")


@pytest.fixture(scope="module")
def result() -> parser.PairResult:
    return parser.pair_files((str(p.relative_to(SAMPLES)), p.read_bytes()) for p in FILES)


def test_every_file_is_understood(result):
    assert result.errors == []
    assert result.lone_csvs == []


def test_header_is_complete(result):
    for pair in result.pairs:
        h = pair.header
        assert all((h.callsign, h.airline, h.origin, h.destination, h.type_code, h.registration)), pair.kml_name


def test_results_are_plausible(result):
    for pair in result.pairs:
        t = parser.flight_times(pair.header, pair.points)
        hours = (t.landing - t.takeoff).total_seconds() / 3600
        assert 0 < hours < 20, pair.kml_name
        assert t.off_block is None or t.off_block < t.takeoff, pair.kml_name
        assert t.on_block is None or t.on_block > t.landing, pair.kml_name
        assert parser.flown_km(pair.points, t) / hours < 1300, pair.kml_name
