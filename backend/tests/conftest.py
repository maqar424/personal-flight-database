"""A throwaway PostgreSQL in Docker for the tests that need a database. The real one is never touched."""

import pytest
from fastapi.testclient import TestClient
from testcontainers.community.postgres import PostgresContainer
from testcontainers.core.config import testcontainers_config

from flightlog import db
from flightlog.app import app

IMAGE = "postgis/postgis:18-3.6"  # the same as in compose.yaml

# Ryuk is a helper that removes leftover containers, but it needs the Docker socket. We stop ours ourselves.
testcontainers_config.ryuk_disabled = True


@pytest.fixture(scope="session")
def _server():
    container = PostgresContainer(IMAGE, username="test", password="test", dbname="test", driver=None)
    with container as server, pytest.MonkeyPatch.context() as env:
        env.setenv("PGHOST", server.get_container_host_ip())
        env.setenv("PGPORT", str(server.get_exposed_port(5432)))
        for name in ("PGUSER", "PGPASSWORD", "PGDATABASE"):
            env.setenv(name, "test")
        db.prepare()
        yield


@pytest.fixture
def conn(_server):
    """A connection to a database with all airports and no flights."""
    with db.connect(autocommit=True) as conn:
        conn.execute("TRUNCATE flight, aircraft CASCADE")
        conn.execute("DELETE FROM airport WHERE name IS NULL")
        yield conn


@pytest.fixture
def client(conn):
    with TestClient(app) as client:  # "with" runs the startup code, as in the real app
        yield client
