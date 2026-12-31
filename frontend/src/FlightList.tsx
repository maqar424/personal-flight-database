import type { Flight } from "./api";
import { about, airTimeIsEstimate, day, duration, placeName, plural, route } from "./format";

const byText = (text: (f: Flight) => string | null | undefined) => (a: Flight, b: Flight) =>
  // Flights without the value go last.
  Number(!text(a)) - Number(!text(b)) || (text(a) ?? "").localeCompare(text(b) ?? "", "en", { numeric: true });

// The server sends the newest first, and sorting keeps that order among equals.
const SORTS = {
  "Newest first": () => 0,
  "Oldest first": (a: Flight, b: Flight) => Date.parse(a.takeoff) - Date.parse(b.takeoff),
  "Longest first": (a: Flight, b: Flight) => b.air_time_s - a.air_time_s,
  "Shortest first": (a: Flight, b: Flight) => a.air_time_s - b.air_time_s,
  "Flight number": byText((f) => f.flight_number),
  Route: byText(route),
  Airline: byText((f) => f.airline),
  Aircraft: byText((f) => f.aircraft?.model ?? f.aircraft?.type_code),
};

export type View = { search: string; sort: keyof typeof SORTS };
export const INITIAL_VIEW: View = { search: "", sort: "Newest first" };

type Props = { flights: Flight[]; view: View; onView: (view: View) => void };

export function FlightList({ flights, view, onView }: Props) {
  const words = plain(view.search).split(/\s+/);
  const shown = flights
    .filter((flight) => {
      const text = searchText(flight);
      return words.every((word) => text.includes(word));
    })
    .sort(SORTS[view.sort]);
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
              <span className="duration">{about(airTimeIsEstimate(flight), duration(flight.air_time_s))}</span>
            </a>
          </li>
        ))}
      </ul>
    </>
  );
}

function searchText(f: Flight) {
  const airports = [f.origin, f.destination].flatMap((a) => (a ? [a.iata, a.city, a.name] : []));
  return plain(
    [
      ...[f.date, day(f.date), f.flight_number, f.callsign, f.airline, f.seat, f.notes, ...airports],
      ...[f.aircraft?.registration, f.aircraft?.type_code, f.aircraft?.model],
    ].join(" "),
  );
}

/** Lower case and without accents, so that "dusseldorf" finds "Düsseldorf". */
const plain = (text: string) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();
