"""The web app: the API under /api, and the built frontend for everything else."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

import psycopg
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from flightlog import db

FRONTEND = Path(__file__).parents[2] / "frontend" / "dist"

logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # If this fails (database not up yet, broken migration), the app exits and Docker starts it again.
    db.prepare()
    yield


app = FastAPI(title="Flight log", lifespan=lifespan)


@app.get("/api/health")
def health() -> JSONResponse:
    try:
        with db.connect() as conn:
            conn.execute("SELECT 1")
    except psycopg.Error:
        return JSONResponse({"status": "database unavailable"}, status_code=503)
    return JSONResponse({"status": "ok"})


if FRONTEND.is_dir():  # not there when only the backend is being worked on
    app.mount("/", StaticFiles(directory=FRONTEND, html=True))
