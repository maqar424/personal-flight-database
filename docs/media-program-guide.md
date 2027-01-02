# Working with the flight database: a guide for the media program

For Claude Code, when it builds the program that adds photos and videos to flights. Copy this file into that project, for example as `docs/flight-database.md`, and point to it from the project's `CLAUDE.md`.

## The situation

- The flight log app (`github.com/maqar424/personal-flight-database`) stores the owner's flights in PostgreSQL 18, on a VM. It owns the schema `public`, which holds the flights.
- The media program runs on another machine in the same Tailscale network. It connects directly to that database as the user `flight_media`, and owns the schema `media`. A schema is a named area of the database.
- `media` is empty until this program creates tables in it. The flight log app neither reads nor changes it.
- One user, about 130 flights, a few more each year. Keep it small.

## Rules

1. **Never try to change flights.** The database refuses it. If a feature seems to need it, or needs any other right, stop and ask the owner. Do not work around it with the `flightlog` user or the app's API.
2. **Develop and test against a throwaway database** (see below), never against the real one.
3. **Ask the owner for a backup before any migration that drops or rewrites something in `media`.** The backup command is in the README of the flight log app.
4. **Store photos and videos as files, not in the database.** The database holds only their path, time, caption and the link to the flight.
5. **The password belongs in `.env`, which git ignores.** The owner types it in. Never ask for it in the chat, print it or commit it.
6. **Flights and photos show where the owner was.** Never commit real ones, and use made-up data in tests and examples.
7. **Say when something is an estimate or missing.** Never fill a gap with a guess.

## Connect

`.env`, with the standard PostgreSQL names that most drivers read by themselves:

```bash
PGHOST=            # the VM's full Tailscale name, ending in .ts.net; ask the owner
PGPORT=5432
PGDATABASE=flightlog
PGUSER=flight_media
PGPASSWORD=        # typed in by the owner
```

- Do not demand SSL (`sslmode=require` fails): the server has none. Tailscale already encrypts the connection.
- The VM or Tailscale can be off. Set a connection timeout of about 5 seconds and show a clear message.
- Open a connection when it is needed and close it afterwards. Never keep a transaction open while copying files or waiting for the user: it can block deleting a flight in the app.
- If the password is lost, the owner sets a new one on the VM with `\password flight_media`, as described in the README.

## What it can read

| Table | One row per | Key |
|---|---|---|
| `flight` | flight | `id` |
| `airport` | airport | `iata`, such as `DUS` |
| `aircraft` | aircraft | `registration` |
| `track_point` | recorded position | `flight_id`, `ts` |

It cannot read `flight_file` (the original logs) or `schema_migrations`.

**`flight`**, the columns that matter here:

| Column | Meaning |
|---|---|
| `date` | Local date at the origin. Always there |
| `real_data` | `true`: the flight has a log. `false`: the owner added it by hand, and only `date`, `origin`, `destination`, `direct_km` and `path` are sure to be there. This can change to `true` later, when the log turns up; the `id` stays the same |
| `callsign`, `first_seen` | Together they identify a flight with a log for good, even if it is deleted and uploaded again. Empty without a log |
| `flight_number` | What a passenger knows, such as `XX123`. Can be missing; then show `callsign`, or only the route |
| `airline`, `registration` | Can be missing |
| `origin`, `destination` | Link to `airport`. Can be missing in a log, never in a flight added by hand |
| `takeoff`, `landing` | Empty without a log. Otherwise always there, but sometimes an estimate, see below |
| `takeoff_source`, `landing_source` | `track` or `header`: reliable. `first_point`: the log starts in mid-air, so the real take-off was earlier. `last_point`: the real landing was later |
| `off_block`, `on_block` | Leaving and reaching the stand. Often missing |
| `scheduled_departure`, `scheduled_arrival` | Times at the gate. Often missing |
| `path` | Simplified line for a map, as JSON: `[[lon, lat], …]`. **Longitude comes first**. Without a log it is the shortest route between the airports, not the path flown |
| `seat`, `notes`, `rimowa` | `rimowa` says whether the owner's Rimowa suitcase was there. Typed in by the owner in the flight log app, and changed only there |

**`airport`**: `name`, `city`, `country` (two letters), `lat`, `lon`, `timezone` (such as `Europe/Berlin`). An airport that was added from a log may have only `iata` and `city`.

**`aircraft`**: `type_code` (such as `A20N`) and `model`. Both can be missing.

**`track_point`**: `ts`, `lat`, `lon`, `altitude_ft` (0 on the ground), `speed_kt`, `heading`. Usually one point every few seconds to a minute, but gaps can last hours, for example over an ocean. Some positions are GPS errors. Flights without a log have no points.

All times are `timestamptz`, which means exact moments, and the server shows them in UTC. Convert them to the airport's time zone only for display.

Name the columns in every query instead of using `SELECT *`: the flight log app may add columns. Do not create views on its tables, because they can block its migrations.

## Its own tables

A starting point. Settle the details with the owner before creating it:

<!-- sql: schema -->
```sql
CREATE TABLE media.item (
    id                  integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    flight_id           integer REFERENCES public.flight ON DELETE SET NULL,
    flight_callsign     text,         -- copies, to find the flight again if it is uploaded anew
    flight_first_seen   timestamptz,
    kind                text NOT NULL CHECK (kind IN ('photo', 'video')),
    path                text NOT NULL UNIQUE,   -- relative to the media folder
    sha256              bytea NOT NULL UNIQUE,  -- fingerprint of the file; refuses the same file twice
    taken_at            timestamptz,  -- null if unknown
    taken_at_estimated  boolean NOT NULL DEFAULT false,
    caption             text,
    created_at          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX item_flight_idx ON media.item (flight_id);
```

- **`ON DELETE SET NULL` is required.** If the owner deletes a flight, the entry stays and only loses its link. Without it, the owner could no longer delete a flight that has photos.
- So `flight_id` can become empty at any time. Show such entries as "without a flight" instead of hiding them.
- A flight that is deleted and uploaded again gets a **new `id`**. This finds it again, if it has a log:

<!-- sql: relink -->
```sql
UPDATE media.item AS i
SET flight_id = f.id
FROM public.flight AS f
WHERE i.flight_id IS NULL
  AND f.callsign = i.flight_callsign
  AND f.first_seen = i.flight_first_seen;
```

- If the owner removes a link on purpose, empty the two copies as well, or this query brings the link back.
- Write `media.` in front of every own table. Without it, PostgreSQL looks in `public`, where this user may not create anything.
- Keep numbered migration files and record the applied ones in a table of its own, such as `media.schema_migrations`. Run each file and its record in one transaction.

## Useful queries

`:name` stands for a parameter. Always pass values as parameters of the driver, never by joining text.

**Flights to choose from, newest first:**

<!-- sql: list -->
```sql
SELECT f.id, f.callsign, f.first_seen,
       coalesce(f.flight_number, f.callsign) AS number,
       f.date, f.real_data,
       f.origin, o.city AS origin_city, f.destination, d.city AS destination_city
FROM public.flight f
LEFT JOIN public.airport o ON o.iata = f.origin
LEFT JOIN public.airport d ON d.iata = f.destination
ORDER BY f.date DESC, f.takeoff DESC NULLS LAST;
```

**Suggest flights for a photo.** The two hours are a generous margin for photos at the gate. Flights without a log have no times, so there only the day is compared. This is a suggestion, so let the owner confirm it:

<!-- sql: suggest -->
```sql
SELECT f.id, f.date, f.origin, f.destination, f.takeoff, f.landing
FROM public.flight f
LEFT JOIN public.airport o ON o.iata = f.origin
WHERE :taken_at BETWEEN coalesce(f.off_block, f.takeoff) - interval '2 hours'
                    AND coalesce(f.on_block, f.landing) + interval '2 hours'
   OR (NOT f.real_data AND f.date = (:taken_at AT TIME ZONE coalesce(o.timezone, 'UTC'))::date)
ORDER BY greatest(f.takeoff - :taken_at, :taken_at - f.landing) NULLS LAST;
```

**Where was the aircraft at that moment?** The last point before and the first point after:

<!-- sql: position -->
```sql
(SELECT ts, lat, lon, altitude_ft FROM public.track_point
 WHERE flight_id = :flight_id AND ts <= :taken_at ORDER BY ts DESC LIMIT 1)
UNION ALL
(SELECT ts, lat, lon, altitude_ft FROM public.track_point
 WHERE flight_id = :flight_id AND ts > :taken_at ORDER BY ts LIMIT 1);
```

Work out a position in between only if both points exist and are at most about two minutes apart. Treat it as unknown if the aircraft would have needed more than 1,500 km/h between them: one of the two is then a GPS error.

## When was a photo taken?

This is the easiest part to get wrong.

- Photos usually store the **local time of the phone without a time zone** (`DateTimeOriginal`). Newer phones add the offset (`OffsetTimeOriginal`). Use it if it is there.
- Videos usually store UTC (`creation_time`), but some cameras write local time there.
- In flight mode, a phone often keeps the time zone of the origin until it has a connection again.
- If the offset is missing, try the time zones of the origin and the destination, set `taken_at_estimated`, and let the owner confirm the flight.
- The date of a file on disk is often the date it was copied. Do not use it as the time of the photo.
- Messengers remove this information. Then `taken_at` stays empty and the owner chooses the flight by hand.

## Files

- Store paths relative to one media folder that is set in `.env`, so that the folder can move.
- Leave the originals unchanged, and keep previews in a separate folder that can be rebuilt.
- First copy the file, then add the row. If the second step fails, there is a spare file, but never an entry without one.
- The backup of the flight log app contains the tables in `media`, but **not the files**. They need their own backup.
- Restoring such a backup also sets `media` back to that day. Have a command that compares the folder with the table and reports what is missing on either side.

## Throwaway database for development and tests

The flight tables need no PostGIS, so the plain `postgres:18` image is enough. It also runs on ARM. Get `db/migrations/` from the flight log repository; take all files, because later ones change the tables. Then run this next to it:

<!-- sh: testdb -->
```bash
docker run -d --name media-test-db -p 127.0.0.1:5433:5432 \
  -e POSTGRES_USER=flightlog -e POSTGRES_PASSWORD=test -e POSTGRES_DB=flightlog postgres:18
until docker exec media-test-db pg_isready -q -h 127.0.0.1 -U flightlog; do sleep 1; done
cat db/migrations/*.sql | docker exec -i media-test-db psql -q -v ON_ERROR_STOP=1 -U flightlog flightlog
docker exec media-test-db psql -q -U flightlog flightlog -c "ALTER ROLE flight_media PASSWORD 'test'"
```

Add two made-up flights as the user `flightlog`, one with a log and one without:

<!-- sql: testdata -->
```sql
INSERT INTO airport (iata, name, city, country, lat, lon, timezone) VALUES
    ('DUS', 'Düsseldorf Airport', 'Düsseldorf', 'DE', 51.2895, 6.7668, 'Europe/Berlin'),
    ('MUC', 'Munich Airport', 'Munich', 'DE', 48.3538, 11.7861, 'Europe/Berlin');
WITH new AS (
    INSERT INTO flight (date, callsign, flight_number, origin, destination, first_seen, takeoff, landing,
                        takeoff_source, landing_source, flown_km, max_altitude_ft, path, log_source)
    VALUES ('2030-05-01', 'XXX12A', 'XX123', 'DUS', 'MUC', '2030-05-01 08:00Z', '2030-05-01 08:15Z', '2030-05-01 09:15Z',
            'track', 'track', 490, 33000, '[[6.7668, 51.2895], [11.7861, 48.3538]]', 'made up')
    RETURNING id
)
INSERT INTO track_point (flight_id, ts, lat, lon, altitude_ft, speed_kt, heading)
SELECT id, ts::timestamptz, lat, lon, altitude_ft, speed_kt, heading
FROM new, (VALUES
    ('2030-05-01 08:00Z', 51.2895, 6.7668, 0, 0, 90),
    ('2030-05-01 08:45:00Z', 49.82, 9.27, 33000, 430, 130),
    ('2030-05-01 08:46:00Z', 49.74, 9.41, 33000, 430, 130),
    ('2030-05-01 09:20Z', 48.3538, 11.7861, 0, 0, 90)
) AS p (ts, lat, lon, altitude_ft, speed_kt, heading);
INSERT INTO flight (date, origin, destination, direct_km, path)
VALUES ('2030-05-03', 'MUC', 'DUS', 486, '[[11.7861, 48.3538], [6.7668, 51.2895]]');
```

Then connect as `flight_media` on port 5433. Always test as this user: as `flightlog`, mistakes with rights stay hidden. Remove the database with `docker rm -f -v media-test-db`.

Worth a test of its own: deleting a flight (as `flightlog`) keeps its media entries, and uploading it again restores the link.

## Link back to the flight log app

The page of a flight is `<address of the app>/#/flights/<id>`. The app has its own address with its own port; `tailscale serve status` on the VM shows it, so ask the owner. Show photos in the media program. Showing them in the flight log app would be a change to that app, which the owner decides on.

## Ask the owner before building

- Which machine does it run on, and where do the files go?
- Is it a web app, a command or something that watches a folder?
- Should photos be found by their time, chosen by hand, or both?
- Who may open it? The flight log app has no login and relies on Tailscale.
