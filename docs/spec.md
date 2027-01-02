# Specification

## Goal

The owner opens the app a few times a year, drops in the logs of recent flights and looks at the collection. The first import is about 130 flights (260 files, 150 MB, in one subfolder per year).

The flight tables start empty. Only the airport list is filled in at the first start.

## Behaviour of the `app` container

At startup it applies the files in `db/migrations/` that have not run yet, in order, each in a transaction, and records them in a `schema_migrations` table. It then loads `db/seed/airports.csv` into `airport` if that table is empty.

One process, one worker, one database connection per request. When nobody uses the app, it does nothing.

Run it as a non-root user. Build in stages: `npm run build` first, then a slim Python image that contains the result.

## API

| Request | Result |
|---|---|
| `GET /api/health` | 200 if the database answers, else 503 |
| `POST /api/uploads` | Multipart field `files`, many files. Returns `added` and `duplicates` (one entry per flight, naming its files) and `errors` (one entry per file, with the reason). Every file appears once. |
| `GET /api/flights` | All flights with airports, aircraft and `path` |
| `POST /api/flights` | Add a flight without a log: `date`, `origin` and `destination`, optionally `flight_number`, `airline`, `seat`, `notes` and `rimowa`. Returns its `id` |
| `GET /api/airports` | Code, name, city and country of all airports, to choose from |
| `GET /api/flights/{id}` | One flight with its files, all its track points, and the times of those whose position is a GPS error |
| `PATCH /api/flights/{id}` | Change `seat`, `notes` and `rimowa`; without a log also everything else that was typed in |
| `DELETE /api/flights/{id}` | Delete a flight with its track and files |
| `GET /api/flights/{id}/files/{kind}` | The stored file (`csv` or `kml`), downloaded under its stored name |

**Upload rules**

- Hand all files of a request to `parser.pair_files`. All files must arrive in one request, or pairs get torn apart.
- Save each flight in its own transaction, so one bad file never blocks the others.
- Store both files unchanged, but under the name from `parser.file_name`: date, flight number and route, such as `2030-05-01_XX123_DUS-MUC.kml`. The uploaded name is not stored. Only the result of the upload shows it, so the owner can tell which file is meant.
- An airport that is not in the list is added with its code and city, and without a name, position or time zone. A flight whose log has no three-character airport code is refused.
- If a flight already exists and the upload brings a file it lacks (the CSV, say), add that file. This also applies to a CSV that arrives alone.
- If there is no such flight, but exactly one flight was added by hand for the same date, origin and destination, the log fills in that one. It keeps its `id`, seat, notes and Rimowa; for everything else the log wins where it has a value. With two of them, nobody can say which one it is, so the log becomes a new flight.
- Allow at least 300 MB per request.
- Refuse changes that another website sends through the owner's browser (`Sec-Fetch-Site`).

`GET /api/flights` returns everything at once. That is about 150 kB for 130 flights, and it lets the browser filter, count and work offline without further requests.

## Access for the media program

A separate program on another machine adds photos and videos to flights. It connects to the database directly, over Tailscale, as the user `flight_media`. It may read `flight`, `airport`, `aircraft` and `track_point`, and it creates its own tables in the schema `media`, linked to `flight`. It can change nothing else. This app does not use `media`.

## Flights without a log

They are added by hand on the upload screen. Only the date (local, at the origin) and both airports are required. From the airports come `direct_km` and `path`, here the shortest route instead of a track. Everything that only a log can tell stays empty; nothing is guessed.

`real_data` says whether a flight has a log. The database works it out itself, and a rule on the table refuses a flight with only half of the log's facts.

## Screens

Works on a phone (360 px wide) and on a desktop. Light and dark follow the system.

**Overview**: number of flights, hours in the air, distance flown, airports, countries, aircraft; a map of all paths; flights per year; the most frequent airlines, airports, routes and aircraft types; longest and shortest flight. A year filter applies to everything on the screen.

Flights without a log count in all numbers, with their direct distance, and the total is then marked with "about". Where a value is missing, the rankings show "Unknown". On the map they are grey, and a switch hides them there, but not in the numbers.

**Rimowa**: the same screen as the overview, only for the flights with the Rimowa suitcase.

**Flights**: a list, newest first, with date, flight number, route, airline, aircraft and time in the air. Search and sort. A box next to each flight says whether the Rimowa was there and saves at once.

**Flight**: the path on a map, altitude and speed over time, all facts, seat and notes (editable), download links for both files, labelled with their stored names, delete with a confirmation. Mark estimated times with "about" and leave missing ones out. Show the delay only if both times exist.

**Upload**: drop files or a whole folder, or choose files, or choose a folder. Then show what was added, what was already there and what failed, with the reason next to each file name. Below that, a form to add a flight by hand. It asks before it adds a second flight with the same date and airports.

An empty database shows a short invitation to upload, not empty charts.

**Details that are easy to get wrong**

- The date of a flight is the local date at the origin.
- Count distinct airports over origins and destinations together.
- A route is the same in both directions. A flight whose log starts or ends in mid-air cannot be the shortest one.
- With a year chosen, "flights per year" becomes "flights per month"; a single bar would say nothing.
- Do not restrict the file picker with `accept`: phones often do not know the `.kml` type and grey the files out. Check on the server.
- Use OpenStreetMap tiles with their attribution, and do not store tiles for offline use; their usage policy forbids it.
- Paths can cross the 180° meridian. None of the first 130 do, but the map must not draw a line around the world.

## PWA

Installable, with a name, icons (192 px, 512 px, maskable) and a theme colour. The app shell and the last `GET /api/flights` response are available offline; offline, the upload button is disabled with a short explanation. A new version is loaded at the next start without a manual cache reset.

## Milestones

Each one ends with something that runs. Stop for review after each.

1. **Skeleton.** `Dockerfile`, migrations and seed at startup, `/api/health`, an almost empty page.
   *Check:* a fresh `docker compose up -d --build` becomes healthy. `flight` has 0 rows and `airport` 9,058. A second start changes nothing. After `docker compose down` and `up`, the data is still there.
2. **Upload.** `POST /api/uploads` and the upload screen. Database tests start a throwaway PostgreSQL with `testcontainers`.
   *Check:* the fixtures give 2 flights. Uploading them again gives 2 duplicates and no new rows. A folder with 260 files goes through in one go.
3. **Browse.** Flight list and flight page, including edit, delete and download.
   *Check:* a downloaded file is byte-identical to the uploaded one and has the stored name, not the uploaded one.
4. **Overview.** Numbers, map, rankings, year filter.
   *Check:* the totals equal a hand-written SQL query.
5. **PWA.** Manifest, icons, service worker.
   *Check:* installs on Android over the Tailscale address, and opens in flight mode with the last known flights. Back up and restore once with the commands in `README.md`.

6. **Flights by hand, and Rimowa.** The form, the grey lines with their switch, the Rimowa field and its tab.
   *Check:* a flight added by hand becomes a real one when its log is uploaded, and keeps seat, notes and Rimowa.

## Later, not now

- Countries flown over (PostGIS and country borders)
- Recalculating all flights from the stored files after a parser change
- Sharing files to the app from the phone's share menu
