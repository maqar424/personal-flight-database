import { type FormEvent, type ReactNode, useEffect, useMemo, useState } from "react";
import {
  type Airport,
  changeFlight,
  deleteFlight,
  fileUrl,
  type Flight,
  type FlightDetails,
  getFlight,
  type TrackPoint,
} from "./api";
import { FlightMap, type Line } from "./FlightMap";
import { about, airTimeIsEstimate, clock, day, delay, distanceIsEstimate, duration, km, number, route } from "./format";
import { TrackCharts } from "./TrackCharts";

const SILENCE_S = 900; // no signal for longer than this is a gap, not a straight line; the parser uses the same limit

/** Shows what the flight list already knows at once, and the track and files as soon as they are loaded. */
export function FlightPage({ flight, onChange }: { flight: Flight; onChange: () => Promise<void> }) {
  const [details, setDetails] = useState<FlightDetails>();
  const [error, setError] = useState<string>();

  useEffect(() => {
    scrollTo(0, 0);
    getFlight(flight.id).then(setDetails, (error: Error) => setError(error.message));
  }, [flight.id]);

  const { origin, destination, aircraft } = flight;
  const stretches = useMemo(() => details && split(details.track), [details]);
  const airports = useMemo(() => [origin, destination].filter((a) => a !== null), [origin, destination]);
  const lines = useMemo(
    () => (details ? trackLines(details) : [{ points: flight.path.map(([lon, lat]) => [lat, lon]) } as Line]),
    [details, flight.path],
  );

  return (
    <>
      <h1>
        {route(flight)} <span className="hint">{flight.flight_number ?? flight.callsign}</span>
      </h1>
      <div>{day(flight.date)}</div>
      <FlightMap lines={lines} airports={airports} label="Map of the flight" />
      {lines.some((line) => line.gap) && <p className="hint">Dashed: no positions were recorded there.</p>}

      <div className="columns">
        <Facts title="Departure">
          <Fact name="From">{origin && <AirportName airport={origin} />}</Fact>
          <Times
            flight={flight}
            airport={origin}
            scheduled={flight.scheduled_departure}
            stand={flight.off_block}
            standLabel="Left the stand"
          />
          <Fact name="Take-off">
            {about(flight.takeoff_source === "first_point", clock(flight.takeoff, origin, flight.date))}
          </Fact>
        </Facts>
        <Facts title="Arrival">
          <Fact name="To">{destination && <AirportName airport={destination} />}</Fact>
          <Times
            flight={flight}
            airport={destination}
            scheduled={flight.scheduled_arrival}
            stand={flight.on_block}
            standLabel="At the stand"
          />
          <Fact name="Landing">
            {about(flight.landing_source === "last_point", clock(flight.landing, destination, flight.date))}
          </Fact>
        </Facts>
        <Facts title="Flight">
          <Fact name="Airline">{flight.airline}</Fact>
          <Fact name="Callsign">{flight.callsign}</Fact>
          <Fact name="Time in the air">{about(airTimeIsEstimate(flight), duration(flight.air_time_s))}</Fact>
          <Fact name="Stand to stand">{flight.block_time_s && duration(flight.block_time_s)}</Fact>
          <Fact name="Distance flown">{about(distanceIsEstimate(flight), km(flight.flown_km))}</Fact>
          <Fact name="Direct distance">{flight.direct_km && km(flight.direct_km)}</Fact>
          <Fact name="Highest altitude">
            {number(flight.max_altitude_ft)} ft ({number(flight.max_altitude_ft * 0.3048)} m)
          </Fact>
        </Facts>
        <Facts title="Aircraft">
          <Fact name="Model">{aircraft?.model}</Fact>
          <Fact name="Type">{aircraft?.type_code}</Fact>
          <Fact name="Registration">{aircraft?.registration}</Fact>
          <Fact name="Log from">{flight.log_source}</Fact>
        </Facts>
      </div>
      <Incomplete flight={flight} />

      {error && <p className="error">The track and the files could not be loaded. {error}</p>}
      {stretches && (
        <>
          <h2>Altitude and speed</h2>
          <TrackCharts stretches={stretches} takeoff={Date.parse(flight.takeoff) / 1000} />
        </>
      )}

      <h2>Seat and notes</h2>
      <SeatAndNotes flight={flight} onChange={onChange} />

      {details && (
        <>
          <h2>Files</h2>
          <ul>
            {details.files.map(({ kind, name }) => (
              <li key={kind}>
                <a href={fileUrl(flight.id, kind)} download={name}>
                  {name}
                </a>
              </li>
            ))}
          </ul>
        </>
      )}
      <Delete flight={flight} onChange={onChange} />
    </>
  );
}

function Facts({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2>{title}</h2>
      <dl>{children}</dl>
    </section>
  );
}

/** A missing value is left out together with its name. */
function Fact({ name, children }: { name: string; children: ReactNode }) {
  if (!children) return null;
  return (
    <div>
      <dt>{name}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function AirportName({ airport }: { airport: Airport }) {
  const country = airport.country && new Intl.DisplayNames("en", { type: "region" }).of(airport.country);
  return (
    <>
      {airport.name ?? airport.iata}
      <br />
      <span className="hint">{[airport.city, country].filter(Boolean).join(", ")}</span>
    </>
  );
}

type TimesProps = {
  flight: Flight;
  airport: Airport | null;
  scheduled: string | null;
  stand: string | null;
  standLabel: string;
};

/** The scheduled times are gate times, so only the time at the stand can be compared with them. */
function Times({ flight, airport, scheduled, stand, standLabel }: TimesProps) {
  return (
    <>
      <Fact name="Scheduled">{scheduled && clock(scheduled, airport, flight.date)}</Fact>
      {stand && (
        <Fact name={standLabel}>
          {clock(stand, airport, flight.date)}
          {scheduled && <span className="hint"> {delay(stand, scheduled)}</span>}
        </Fact>
      )}
    </>
  );
}

function Incomplete({ flight }: { flight: Flight }) {
  const parts = [flight.takeoff_source !== "track" && "starts", flight.landing_source !== "track" && "ends"];
  if (!parts.some(Boolean)) return null;
  const missing = airTimeIsEstimate(flight) ? "The real flight was longer than shown" : "The real distance was longer";
  return (
    <p className="hint">
      The log {parts.filter(Boolean).join(" and ")} in mid-air. {missing}.
    </p>
  );
}

function SeatAndNotes({ flight, onChange }: { flight: Flight; onChange: () => Promise<void> }) {
  const [message, setMessage] = useState<{ text: string; failed?: boolean }>();

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      await changeFlight(flight.id, { seat: String(form.get("seat")), notes: String(form.get("notes")) });
      await onChange();
      setMessage({ text: "Saved." });
    } catch (error) {
      setMessage({ text: `Not saved. ${(error as Error).message}`, failed: true });
    }
  }

  return (
    <form onSubmit={onSubmit} onChange={() => setMessage(undefined)}>
      <label>
        Seat
        <input name="seat" defaultValue={flight.seat ?? ""} size={6} autoComplete="off" />
      </label>
      <label>
        Notes
        <textarea name="notes" defaultValue={flight.notes ?? ""} rows={3} />
      </label>
      <button>Save</button>{" "}
      <span role="status" className={message?.failed ? "error" : undefined}>
        {message?.text}
      </span>
    </form>
  );
}

function Delete({ flight, onChange }: { flight: Flight; onChange: () => Promise<void> }) {
  const [error, setError] = useState<string>();

  async function onClick() {
    const name = `${flight.flight_number ?? flight.callsign}, ${route(flight)}, ${day(flight.date)}`;
    if (!confirm(`Delete this flight with its track, notes and files?\n\n${name}\n\nThis cannot be undone.`)) return;
    try {
      await deleteFlight(flight.id);
      location.replace("#/flights"); // the page of a deleted flight should not stay in the history
      await onChange();
    } catch (error) {
      setError(`Not deleted. ${(error as Error).message}`);
    }
  }

  return (
    <p>
      <button className="danger" onClick={onClick}>
        Delete this flight
      </button>{" "}
      <span className="error">{error}</span>
    </p>
  );
}

/** Cut the track where there was no signal for a long time. */
function split(track: TrackPoint[]): TrackPoint[][] {
  const stretches: TrackPoint[][] = [];
  track.forEach((point, i) => {
    if (!i || point[0] - track[i - 1][0] > SILENCE_S) stretches.push([]);
    stretches[stretches.length - 1].push(point);
  });
  return stretches;
}

function trackLines({ track, gps_errors }: FlightDetails): Line[] {
  const wrong = new Set(gps_errors);
  const stretches = split(track.filter((point) => !wrong.has(point[0])));
  const lines: Line[] = stretches.map((points) => ({ points: points.map(([, lat, lon]) => [lat, lon]) }));
  const gaps = lines.slice(1).map(({ points }, i) => ({ points: [lines[i].points.at(-1)!, points[0]], gap: true }));
  return [...lines, ...gaps];
}
