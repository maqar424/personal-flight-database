"""The web app: the API under /api, and the built frontend for everything else."""

import logging
import re
from contextlib import asynccontextmanager
from datetime import date as Date
from pathlib import Path
from typing import Annotated, Literal

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from flightlog import db, flights, importer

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
app.add_middleware(GZipMiddleware)  # makes the flight list and the tracks several times smaller on the way to a phone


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


AirportCode = Annotated[str, Field(pattern="^[A-Z0-9]{3}$")]
# Written as in the logs: "xx 123" becomes "XX123".
FlightNumber = Annotated[str, AfterValidator(lambda text: re.sub(r"\s", "", text).upper())]


class Changes(BaseModel):
    """What the owner can edit. Anything else in the request is an error."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    seat: str | None = None
    notes: str | None = None
    rimowa: bool = False
    # These only for a flight without a log.
    date: Date = None
    origin: AirportCode = None
    destination: AirportCode = None
    flight_number: FlightNumber | None = None
    airline: str | None = None

    def values(self) -> dict[str, object]:
        """Only the fields that were sent; an empty text clears the field."""
        return {k: None if v == "" else v for k, v in self.model_dump(exclude_unset=True).items()}


class NewFlight(Changes):
    """A flight without a log."""

    date: Date
    origin: AirportCode
    destination: AirportCode


@app.exception_handler(flights.NotAllowed)
def not_allowed(_: Request, exc: flights.NotAllowed) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=422)


@app.get("/api/airports")
def list_airports() -> list[dict]:
    return flights.all_airports()


@app.get("/api/flights")
def list_flights() -> list[dict]:
    return flights.all_flights()


@app.post("/api/flights", status_code=201)
def add_flight(flight: NewFlight) -> dict[str, int]:
    return {"id": flights.add(flight.values())}


@app.get("/api/flights/{flight_id}")
def get_flight(flight_id: int) -> dict:
    return found(flights.one_flight(flight_id))


@app.patch("/api/flights/{flight_id}", status_code=204)
def change_flight(flight_id: int, changes: Changes) -> None:
    found(flights.change(flight_id, changes.values()))


@app.delete("/api/flights/{flight_id}", status_code=204)
def delete_flight(flight_id: int) -> None:
    found(flights.delete(flight_id))


@app.get("/api/flights/{flight_id}/files/{kind}")
def download_file(flight_id: int, kind: Literal["csv", "kml"]) -> Response:
    name, content = found(flights.stored_file(flight_id, kind))
    # parser.file_name leaves only harmless characters in the name, so it needs no quoting here.
    return Response(
        content,
        media_type={"csv": "text/csv", "kml": "application/vnd.google-earth.kml+xml"}[kind],
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


def found[T](result: T | None) -> T:
    if not result:
        raise HTTPException(404, "There is no such flight or file.")
    return result


class Frontend(StaticFiles):
    """Makes the browser ask whether a file has changed before it uses its copy, so an update shows at once."""

    def file_response(self, *args, **kwargs) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


if FRONTEND.is_dir():  # not there when only the backend is being worked on
    app.mount("/", Frontend(directory=FRONTEND, html=True))
