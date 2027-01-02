# Personal flight log

Stores Flightradar24 logs of my own flights in PostgreSQL, and flights without a log that are added by hand, and shows them in a web app that can be installed on a phone.

> **Status:** all six milestones in [docs/spec.md](docs/spec.md) are built. Not yet tried on a real phone.

## Install

Needs a Linux machine (amd64) with Docker and the Compose plugin.

```bash
git clone git@github.com:maqar424/personal-flight-database.git
cd personal-flight-database
cp .env.example .env
nano .env                       # set DB_PASSWORD
docker compose up -d --build
curl http://127.0.0.1:8080/api/health
```

If something else already uses port 8080, set another `APP_PORT` in `.env` and use that number in all commands here.

## Open it from other devices

The app has no login and listens only on the machine itself. Tailscale makes it available to your own devices, with the HTTPS address that installing it on a phone requires:

```bash
sudo tailscale serve --bg 8080
tailscale serve status          # shows the https://….ts.net address
```

On the phone, open that address in Chrome and choose "Install app" from the menu. The app then also starts without a connection and shows the flights from the last visit; uploading, tracks and files need the server.

HTTPS certificates must be switched on once in the Tailscale admin console. If another service already uses the address, add `--https=8443`. Never open the port on the router.

## Use the database from another machine

A separate program on one of your own Tailscale devices can read the flights and add photos and videos to them. It logs in as `flight_media`. This database user can read flights, tracks, airports and aircraft, and keeps its own tables in a separate area called `media`. It cannot change or delete flights, or read the original log files.

Set it up once on the VM. The first command opens an SQL prompt; type `\password flight_media` there, choose a long password and leave with `\q`:

```bash
docker compose exec db psql -U flightlog flightlog
sudo tailscale serve --bg --tcp 5432 tcp://127.0.0.1:5432
```

The program connects with:

| | |
|---|---|
| Host and port | the VM's name from `tailscale serve status` (`….ts.net`), port 5432 |
| Database | `flightlog` |
| User | `flight_media`, with the password you chose |

[docs/media-program-guide.md](docs/media-program-guide.md) explains the tables and has tested queries; copy it into the project of that program. The two most important rules:

- Create tables in `media`, for example `media.item`, and link them with `flight_id integer REFERENCES public.flight ON DELETE SET NULL`. If you delete a flight in the app, its photos then stay and only lose their link. Without the `ON DELETE` part, a flight with photos could not be deleted any more.
- Keep the photos and videos as files on the other machine, and only their path, time and caption in the database. Otherwise every backup contains all the videos. Back up these files separately.

Every device in your Tailscale network can reach the port; the password keeps them out. To switch the access off, run `sudo tailscale serve --tcp=5432 off`.

## Everyday commands

| | |
|---|---|
| Update | `git pull && docker compose up -d --build` |
| Pause | `docker compose stop` |
| Resume | `docker compose start` |
| Logs | `docker compose logs -f app` |
| SQL prompt | `docker compose exec db psql -U flightlog flightlog` |

`docker compose down -v` deletes the database. `docker compose down` without `-v` does not.

## Backup

The database contains the uploaded files too, so one file is a complete backup:

```bash
docker compose exec -T db pg_dump -U flightlog -Fc flightlog > flightlog-$(date +%F).dump
```

Restore it. This replaces everything in the database:

```bash
docker compose stop app
docker compose exec -T db dropdb -U flightlog --force flightlog
docker compose exec -T db createdb -U flightlog -T template0 flightlog
docker compose exec -T db pg_restore -U flightlog -d flightlog --exit-on-error < flightlog-2027-01-01.dump
docker compose start app
```

A backup contains the tables in `media`, but no database users and passwords. On a new machine, start the app once before you restore, which creates the user `flight_media`, and then set its password again (see above).

Keep a copy on another machine, and make one after every import.
