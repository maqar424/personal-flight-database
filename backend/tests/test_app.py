from fastapi.testclient import TestClient

from flightlog.app import app


def test_health_is_503_without_a_database(monkeypatch):
    monkeypatch.setenv("PGHOST", "127.0.0.1")
    monkeypatch.setenv("PGPORT", "1")  # nothing listens there
    response = TestClient(app).get("/api/health")  # without "with", the startup code does not run
    assert response.status_code == 503
