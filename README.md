# Personal flight log

Stores Flightradar24 logs of my own flights in PostgreSQL and shows them in a web app that can be installed on a phone.

> **Status:** all five milestones in [docs/spec.md](docs/spec.md) are built. Not yet tried on a real phone.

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

Keep a copy on another machine, and make one after every import.
