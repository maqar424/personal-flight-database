# Personal flight log

A private web app for one person. It stores Flightradar24 logs (one `.kml` and one `.csv` per flight) in PostgreSQL and shows them on a map and in statistics. It is used a few times a year and runs with Docker Compose on a Linux VM (amd64).

Read `docs/spec.md` before building anything: it has the screens, the API and the milestones. Read `docs/log-format.md` before touching the import.

## What exists

- `backend/flightlog/parser.py`: reads the files, pairs them and works out times and distances. It is finished and was tested on 136 real logs. Use it; do not write a second parser.
- `db/migrations/001_init.sql`: the schema. It was tested on PostgreSQL 16 with the same logs.
- `db/seed/airports.csv`: airport names, positions, countries and time zones.
- `compose.yaml` and `Dockerfile`: the two services, both with a health check.
- `backend/flightlog/db.py`: the connection, and the migrations and airport list at startup.
- `backend/flightlog/importer.py`: stores uploaded logs, one transaction per flight.
- `backend/flightlog/flights.py`: reads, changes and deletes stored flights, and adds flights by hand (without a log; `real_data` is then false).
- `backend/flightlog/app.py`: the web app: the API and the built frontend.
- `frontend/`: the overview, the flight list, the flight page, the Rimowa tab (the overview for some of the flights) and the upload screen with the form for flights by hand. The overview counts in the browser, from `GET /api/flights`. The part of the address after `#` says which one is open.
- `docs/media-program-guide.md`: for the separate media program: how to use this database. Update it when a migration changes a table that program can read.
- `frontend/vite.config.ts`: the web app manifest and the service worker, which keeps the app and the last flight list for offline use.

All six milestones are built. Still open: installing it on an Android phone over the Tailscale address.

## Stack

- `db`: PostgreSQL 18 with PostGIS (official PostGIS image)
- `app`: one container. Python 3.13, FastAPI, psycopg 3, plain SQL without an ORM. It also serves the built frontend.
- Frontend in `frontend/`: Vite, React, TypeScript, `vite-plugin-pwa`, Leaflet
- `uv` for Python, `npm` for the frontend. Commit both lock files.

## Commands

```bash
cd backend && uv run pytest             # tests; needs Docker for a throwaway database; checks real logs in samples/ too
cd backend && uv run ruff check . && uv run ruff format .
docker compose up -d --build            # needs .env, see .env.example
docker compose logs -f app
```

## Rules

- **This repository is public. Never commit real flight logs, database contents, dumps or `.env`**, and never use `git add -f`. The logs show where the owner was. Real logs belong in `samples/`, which git ignores. Tests use the made-up flight in `backend/tests/fixtures/`.
- Never run `docker compose down -v`: it deletes the database. Never delete or reset the `db-data` volume.
- Change the schema only with a new file in `db/migrations/`. Never edit one that exists: the database holds the owner's real flights, and each file runs only once.
- Store times in UTC. Convert to the airport's local time only for display.
- Say when a value is an estimate (`takeoff_source`, `landing_source`) or missing. A flight without a log has no times, aircraft or flown distance. Never fill a gap with a guess.
- The app has no login. Do not change the default `127.0.0.1` binding or mount the Docker socket.
- The database port is published on `127.0.0.1` only, and Tailscale Serve passes it on to the owner's devices. Never bind it to another address.
- The schema `media` and its tables belong to a separate program on another machine, which logs in as `flight_media` (see `README.md`). Do not change them here, and do not give that user more rights without asking.
- Keep it small: one user, a few hundred flights. No message queue, cache server, state library or connection pool.
- Explain database decisions in a sentence or two of plain language; the owner is new to databases.

## Pitfalls

- From PostgreSQL 18 on, the volume is mounted at `/var/lib/postgresql`, not `/var/lib/postgresql/data`.
- `postgis/postgis` has no ARM image, so this does not run on a Raspberry Pi.
- Service workers and "Install app" work only over HTTPS or on `localhost`.
- After a change to the service worker, check that a new version still replaces an old one at the next start. It needs `skipWaiting` and `clientsClaim`.
- The owner edits on Windows and runs on Linux: keep LF line endings.

## Done means

Tests and `ruff` pass, `docker compose up -d --build` starts cleanly, and you have used the changed feature in the running app. If you could not run something, say so. Work on one milestone at a time and stop after it for review.
