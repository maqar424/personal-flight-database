# Flight log format

What the files contain and how `backend/flightlog/parser.py` reads them. Based on 131 Flightradar24 exports from 2023 to 2026 and 5 logs rebuilt from adsb.lol.

## The two files

**CSV**: one row per position.

```
Timestamp,UTC,Callsign,Position,Altitude,Speed,Direction
1903852800,2030-05-01T08:00:00Z,XXX12A,"51.2895,6.7668",0,0,90
```

Unix seconds, UTC, `lat,lon`, feet, knots, degrees. Altitude is 0 on the ground.

**KML**: the same positions, plus everything known about the flight.

| Where | What |
|---|---|
| `Document/name` | `flight number/callsign`. The number can be `-`. |
| `Document/description` | An HTML box: airline, both airports, aircraft, registration, clock times |
| `Folder` named `Route` | One `Placemark` per position |
| `Folder` named `Trail` | Lines for Google Earth. Ignored. |

The positions were identical in all 131 pairs. **A KML alone is therefore enough; a CSV alone is not**, because it has no airline, airports or aircraft.

The adsb.lol logs use the same layout, but carry the facts in `Document/ExtendedData` instead of the HTML box.

## Always there, sometimes there

| Field | Present in the 131 exports |
|---|---|
| Callsign, airline, airports, aircraft type and model, registration | all |
| Flight number | 128 |
| Actual times (`ATD`, `ETA`) | 90 |
| Scheduled times (`STD`, `STA`) | 89 |

Everything exported before mid-2024 lacks the clock times.

- `ATD` is the **take-off** time and `ETA` the **landing** time, despite the names. They match the track to within about half a minute at the median. `STD` and `STA` are gate times.
- So a delay is `off_block - scheduled_departure` or `on_block - scheduled_arrival`. Comparing `ATD` with `STD` would count the taxi time as delay.
- Airport titles are generic ("Brussels Airport" for Charleroi). Use the IATA code and the `airport` table.
- The airline can carry a livery note, such as "(Oneworld Livery)", which is removed.

## Pairing and duplicates

- Flightradar24 names the two files differently (`XX123-3f0a1b2c.kml`, `XX123_3f0a1b2c.csv`), and people rename them. Files are paired by callsign and first timestamp.
- The database refuses a second flight with the same callsign and first timestamp, and a second file with the same SHA-256.

## Stored names

The uploaded file names are not kept. `parser.file_name` builds a new one from the flight:

```
2030-05-01_XX123_DUS-MUC.kml
2030-05-01_XX123_DUS-MUC.csv
```

The date is the local date at the origin. If the log has no flight number, the callsign takes its place. The names sort by date.

## Worked-out values

**Take-off** is halfway between the last ground sample and the first airborne one, if they are at most 120 s apart (`track`). Otherwise it is the `ATD` (`header`), and if that is missing too, the first airborne sample (`first_point`): the log starts in mid-air and the real take-off was earlier. **Landing** works the same way in reverse (`last_point`).

Only the first and last airborne samples count. A low go-around also reads 0 ft and must not become a landing.

**Off-block** is the last sample within 40 m of the stand before the aircraft moves more than 80 m away. It stays empty if the log starts while the aircraft is moving, or if there is no signal for 15 minutes around that moment. **On-block** is the mirror image. About two thirds of the flights have both.

**Distance flown** adds up the track between take-off and landing. Positions that would need more than 1,500 km/h are dropped first; they are GPS errors, common near GPS jamming. If the log starts or ends in mid-air, the distance is too short by the missing part.

**Direct distance** is the shortest line between the two airports on the WGS 84 ellipsoid.
