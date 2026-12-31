"""The web app: the API under /api, and the built frontend for everything else."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from flightlog import db, importer

FRONTEND = Path(__file__).parents[2] / "frontend" / "dist"

logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # If this fails (database not up yet, broken migration), the app exits and Docker starts it again.
    db.prepare()
    yield


def refuse_other_websites(request: Request, sec_fetch_site: Annotated[str | None, Header()] = None) -> None:
    """Without a login, any page open in the owner's browser could otherwise send changes to this app."""
    if request.method not in ("GET", "HEAD") and sec_fetch_site not in (None, "none", "same-origin"):
        raise HTTPException(403, "This request came from another website.")


app = FastAPI(title="Flight log", lifespan=lifespan, dependencies=[Depends(refuse_other_websites)])


@app.get("/api/health")
def health() -> JSONResponse:
    try:
        with db.connect() as conn:
            conn.execute("SELECT 1")
    except psycopg.Error:
        return JSONResponse({"status": "database unavailable"}, status_code=503)
    return JSONResponse({"status": "ok"})


@app.post("/api/uploads")
def upload(files: list[UploadFile]) -> importer.UploadResult:
    return importer.import_files((f.filename, f.file.read()) for f in files)


if FRONTEND.is_dir():  # not there when only the backend is being worked on
    app.mount("/", StaticFiles(directory=FRONTEND, html=True))
