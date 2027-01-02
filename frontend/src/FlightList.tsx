import { useState } from "react";
import { changeFlight, type Flight } from "./api";
import { about, airTimeIsEstimate, day, duration, placeName, plain, plural, route } from "./format";

const byText = (text: (f: Flight) => string | null | undefined) => (a: Flight, b: Flight) =>
  // Flights without the value go last.
  Number(!text(a)) - Number(!text(b)) || (text(a) ?? "").localeCompare(text(b) ?? "", "en", { numeric: true });

const byAirTime = (direction: 1 | -1) => (a: Flight, b: Flight) =>
  // Flights without a time go last, whatever the direction.
  Number(!a.real_data) - Number(!b.real_data) || direction * ((a.air_time_s ?? 0) - (b.air_time_s ?? 0));

// The server sends the newest first, and sorting keeps that order among equals.
const SORTS = {
  "Newest first": () => 0,
  "Oldest first": () => 0, // turned round below
  "Longest first": byAirTime(-1),
  "Shortest first": byAirTime(1),
  "Flight number": byText((f) => f.flight_number),
  Route: byText(route),
  Airline: byText((f) => f.airline),
  Aircraft: byText((f) => f.aircraft?.model ?? f.aircraft?.type_code),
};

export type View = { search: string; sort: keyof typeof SORTS };
export const INITIAL_VIEW: View = { search: "", sort: "Newest first" };

type Props = {
  flights: Flight[];
  view: View;
  offline: boolean;
  onView: (view: View) => void;
  onChange: () => Promise<void>;
};

export function FlightList({ flights, view, offline, onView, onChange }: Props) {
  const words = plain(view.search).split(/\s+/);
  const shown = flights
    .filter((flight) => {
      const text = searchText(flight);
      return words.every((word) => text.includes(word));
    })
    .sort(SORTS[view.sort]);
  if (view.sort === "Oldest first") shown.reverse();
  return (
    <>
      <h1>Flights</h1>
      <div className="controls">
        <input
          type="search"
          aria-label="Search"
          placeholder="Search: city, airline, aircraft, 2024 …"
          value={view.search}
          onChange={(event) => onView({ ...view, search: event.target.value })}
        />
        <select
          aria-label="Sort"
          value={view.sort}
          onChange={(event) => onView({ ...view, sort: event.target.value as View["sort"] })}
        >
          {Object.keys(SORTS).map((name) => (
            <option key={name}>{name}</option>
          ))}
        </select>
      </div>
      <p className="hint" role="status">
        {shown.length === flights.length
          ? plural(flights.length, "flight")
          : `${shown.length} of ${plural(flights.length, "flight")}`}
      </p>
      <ul className="flights">
        {shown.map((flight) => (
          <li key={flight.id}>
            <a href={`#/flights/${flight.id}`}>
              <span className="date">{day(flight.date)}</span>
              <span className="number">{flight.flight_number ?? flight.callsign}</span>
              <span className="route">
                <strong>{route(flight)}</strong>{" "}
                <span className="hint">
                  {[flight.origin, flight.destination].map((a) => (a ? placeName(a) : "unknown")).join(" – ")}
                </span>
              </span>
              <span className="airline">{flight.airline}</span>
              <span className="aircraft">{flight.aircraft?.model ?? flight.aircraft?.type_code}</span>
              <span className="duration">
                {flight.real_data ? (
                  about(airTimeIsEstimate(flight), duration(flight.air_time_s))
                ) : (
                  <span className="hint">added by hand</span>
                )}
              </span>
            </a>
            <Rimowa flight={flight} disabled={offline} onChange={onChange} />
          </li>
        ))}
      </ul>
    </>
  );
}

/** Saves at once, so that many flights can be ticked one after another. */
function Rimowa({ flight, disabled, onChange }: { flight: Flight; disabled: boolean; onChange: () => Promise<void> }) {
  const [saving, setSaving] = useState<boolean>(); // the new value, until the server has it
  const [error, setError] = useState<string>();

  async function save(rimowa: boolean) {
    setSaving(rimowa);
    setError(undefined);
    try {
      await changeFlight(flight.id, { rimowa });
      await onChange();
    } catch (error) {
      setError((error as Error).message);
    }
    setSaving(undefined);
  }

  return (
    <label className="rimowa">
      <input
        type="checkbox"
        aria-label={`Rimowa on ${route(flight)}, ${day(flight.date)}`}
        checked={saving ?? flight.rimowa}
        disabled={disabled || saving !== undefined}
        onChange={(event) => save(event.target.checked)}
      />
      <span className={error ? "error" : "hint"}>{error ? "Not saved" : "Rimowa"}</span>
    </label>
  );
}

function searchText(f: Flight) {
  const airports = [f.origin, f.destination].flatMap((a) => (a ? [a.iata, a.city, a.name] : []));
  return plain(
    [
      ...[f.date, day(f.date), f.flight_number, f.callsign, f.airline, f.seat, f.notes, ...airports],
      ...[f.aircraft?.registration, f.aircraft?.type_code, f.aircraft?.model],
      ...[f.rimowa && "Rimowa", !f.real_data && "added by hand"].filter(Boolean),
    ].join(" "),
  );
}
