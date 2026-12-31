"""Write the made-up logs next to this file. Run it only if the fixtures need to change.

Flight XX123 does not exist. The layout copies a real Flightradar24 export, trimmed to what the parser reads.
"""

import math
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).parent
START = int(datetime(2030, 5, 1, 8, 0, tzinfo=UTC).timestamp())
ORIGIN, DESTINATION = (51.2895, 6.7668), (48.3538, 11.7861)  # DUS, MUC
FLIGHT_S = 3000


def track() -> list[tuple[int, float, float, int, int, int]]:
    (a, b), (c, d) = ORIGIN, DESTINATION
    rows = [(START + 60 * i, a, b, 0, 0, 90) for i in range(5)]  # at the stand until 08:04
    rows += [(START + 300 + 60 * i, a, b + 0.002 * (i + 1), 0, 12, 90) for i in range(5)]  # taxi until 08:09
    b += 0.01
    for i in range(1, FLIGHT_S // 60):  # airborne 08:10 to 08:58
        f = i / (FLIGHT_S / 60)
        alt = int(min(1, f * 5, (1 - f) * 5) * 33000)
        rows.append((START + 540 + 60 * i, a + (c - a) * f, b + (d - 0.01 - b) * f, alt, 420, 122))
    land = START + 540 + FLIGHT_S
    rows += [(land + 60 * i, c, d - 0.01 + 0.002 * i, 0, 12, 90) for i in range(5)]  # taxi in from 08:59
    rows += [(land + 300 + 60 * i, c, d, 0, 0, 90) for i in range(4)]  # at the stand from 09:04
    return [(t, round(la, 6), round(lo, 6), alt, kt, hd) for t, la, lo, alt, kt, hd in rows]


def iso(t: int) -> str:
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%S")


def csv_text(rows, callsign: str) -> str:
    lines = ["Timestamp,UTC,Callsign,Position,Altitude,Speed,Direction"]
    lines += [f'{t},{iso(t)}Z,{callsign},"{la},{lo}",{alt},{kt},{hd}' for t, la, lo, alt, kt, hd in rows]
    return "\n".join(lines) + "\n"


def kml_text(rows, name: str, clocks: dict[str, str], livery: str = "") -> str:
    def airport(iata, city, kind):
        url = f"https://www.flightradar24.com/airport/{iata.lower()}/{kind}"
        return f'<a title="{city} Airport" href="{url}"><h3 style="margin: 0;">{iata}</h3>{city}</a>'

    times = "".join(
        f'<div><span style="color: #c1eaff;" title="{label}">{label} </span>'
        f'<span title="{value}">{value[-5:]}</span></div>'
        for label, value in clocks.items()
    )
    box = (
        f'<div><span><b><a href="https://www.flightradar24.com">{name.split("/")[0]}</a></span>/{name.split("/")[1]}'
        f"<br/>Example &amp; Sons Air{livery}</div>"
        f"{airport('DUS', 'Dusseldorf', 'departures')}{airport('MUC', 'Munich', 'arrivals')}{times}"
        '<div>Aircraft<span style="float: right;">(A20N)</span><br> <span>Airbus A320-251N</span></div>'
        '<div>Registration<br> <span><a href="#">D-TEST</a></span></div>'
    )
    marks = "".join(
        f"<Placemark><description><![CDATA[<div><span><b>Altitude:</b></span> <span>{alt:,} ft</span></div>"
        f"<div><span><b>Speed:</b></span> <span>{kt} kt</span></div>"
        f"<div><span><b>Heading:</b></span> <span>{hd}&deg;</span></div>]]></description>"
        f"<TimeStamp><when>{iso(t)}+00:00</when></TimeStamp>"
        f"<Point><altitudeMode>absolute</altitudeMode><coordinates>{lo},{la},{math.floor(alt * 0.3048)}"
        "</coordinates></Point></Placemark>\n"
        for t, la, lo, alt, kt, hd in rows
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
        f"<name>{name}</name><description><![CDATA[{box}]]></description>\n"
        f"<Folder><name>Route</name>\n{marks}</Folder><Folder><name>Trail</name></Folder></Document></kml>\n"
    )


def write(name: str, text: str) -> None:
    (HERE / name).write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    rows = track()
    clocks = {
        "STD": "2030-05-01 07:55",
        "ATD": "2030-05-01 08:10",
        "STA": "2030-05-01 09:05",
        "ETA": "2030-05-01 08:59",
    }
    # Flightradar24 names the two files differently, so the names must not matter.
    write("XX123-3f0a1b2c.kml", kml_text(rows, "XX123/XXX12A", clocks, " (Retro Livery)"))
    write("XX123_3f0a1b2c.csv", csv_text(rows, "XXX12A"))
    # Old export: no clocks, no flight number, and the log starts and ends in the air.
    old = [(t - 86400, *rest) for t, *rest in rows[15:50]]
    write("old_airborne.kml", kml_text(old, "-/XXX99Z", {}))
