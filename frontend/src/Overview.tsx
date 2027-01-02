import { type ReactNode, useMemo } from "react";
import type { Flight, RealFlight } from "./api";
import { FlightMap, type Line } from "./FlightMap";
import {
  about,
  airTimeIsEstimate,
  day,
  distance,
  distanceIsEstimate,
  duration,
  km,
  number,
  placeName,
  plural,
  route,
} from "./format";

const TOP = 5; // entries of a ranking that are always visible

type Props = {
  title: string;
  flights: Flight[];
  year: string;
  onYear: (year: string) => void;
  showManual: boolean;
  onShowManual: (show: boolean) => void;
};

/** `year` is empty for all years. It applies to everything on this screen; `showManual` only to the map. */
export function Overview({ title, flights: all, year, onYear, showManual, onShowManual }: Props) {
  const years = [...new Set(all.map(yearOf))].sort().reverse();
  const chosen = years.includes(year) ? year : ""; // the last flight of a year can have been deleted
  const flights = useMemo(() => (chosen ? all.filter((f) => yearOf(f) === chosen) : all), [all, chosen]);

  const ends = airportsOf(flights);
  const airports = distinctAirports(flights);

  const real = useMemo(() => flights.filter((f): f is RealFlight => f.real_data), [flights]);
  const manual = flights.length - real.length;
  const onMap = useMemo(() => {
    // The grey lines come first, so that the real ones lie on top of them.
    const shown = [...(showManual ? flights.filter((f) => !f.real_data) : []), ...real];
    const lines = shown.map((f): Line => ({ points: f.path.map(([lon, lat]) => [lat, lon]), manual: !f.real_data }));
    return { lines, airports: distinctAirports(shown) };
  }, [flights, real, showManual]);

  const incomplete = real.filter(distanceIsEstimate).length;
  const timeIsEstimate = real.some(airTimeIsEstimate);
  const byTime = [...real].sort((a, b) => b.air_time_s - a.air_time_s);
  // A log that covers only a part of the flight would win this unfairly.
  const shortest = byTime.findLast((f) => !airTimeIsEstimate(f)) ?? byTime.at(-1);

  return (
    <>
      <header className="title">
        <h1>{title}</h1>
        <select aria-label="Year" value={chosen} onChange={(event) => onYear(event.target.value)}>
          <option value="">All years</option>
          {years.map((y) => (
            <option key={y}>{y}</option>
          ))}
        </select>
      </header>

      <dl className="tiles">
        <Tile name="Flights" value={number(flights.length)} />
        <Tile
          name="In the air"
          value={
            real.length
              ? about(timeIsEstimate, `${number(sum(real, (f) => f.air_time_s) / 3600)}\u00a0h`)
              : "unknown"
          }
        />
        <Tile name="Distance flown" value={about(incomplete + manual > 0, km(sum(flights, distance)))} />
        <Tile name="Airports" value={number(airports.length)} />
        <Tile name="Countries" value={number(distinct(airports.map((a) => a.country)))} />
        <Tile name="Aircraft" value={real.length ? number(distinct(real.map((f) => f.aircraft?.registration))) : "unknown"} />
      </dl>
      {manual > 0 && (
        <p className="hint">
          {plural(manual, "flight")} {manual === 1 ? "was" : "were"} added by hand, without a log. Time in the air and
          aircraft are unknown there, and the distance is the direct one between the airports.
        </p>
      )}
      {incomplete > 0 && (
        <p className="hint">
          {plural(incomplete, "log")} {incomplete === 1 ? "starts or ends" : "start or end"} in mid-air. The real distance{" "}
          {timeIsEstimate ? "and time were" : "was"} longer.
        </p>
      )}

      <FlightMap {...onMap} label="Map of all flights" />
      {manual > 0 && (
        <label className="check">
          <input
            type="checkbox"
            role="switch"
            checked={showManual}
            onChange={(event) => onShowManual(event.target.checked)}
          />{" "}
          Show flights added by hand <span className="swatch" />
        </label>
      )}

      <h2>Flights per {chosen ? "month" : "year"}</h2>
      <Columns bars={chosen ? perMonth(flights) : perYear(flights)} />

      <div className="columns wide">
        <Ranking title="Airlines" names={flights.map((f) => f.airline)} />
        <Ranking
          title="Airports"
          note="Take-offs and landings"
          names={ends.map((a) => a.iata)}
          hint={(iata) => placeName(airports.find((a) => a.iata === iata)!)}
        />
        <Ranking title="Routes" note="Both directions together" names={flights.map(bothWays)} />
        <Ranking
          title="Aircraft types"
          names={flights.map((f) => f.aircraft?.type_code)}
          hint={(code) =>
            [...new Set(flights.filter((f) => f.aircraft?.type_code === code).map((f) => f.aircraft?.model))].join(", ")
          }
        />
      </div>

      {shortest && (
        <div className="columns wide">
          <Extreme title="Longest flight" flight={byTime[0]} />
          <Extreme title="Shortest flight" flight={shortest} />
        </div>
      )}
    </>
  );
}

const yearOf = (flight: Flight) => flight.date.slice(0, 4);
const sum = <T extends Flight>(flights: T[], value: (f: T) => number) => flights.reduce((n, f) => n + value(f), 0);
const airportsOf = (flights: Flight[]) => flights.flatMap((f) => [f.origin, f.destination]).filter((a) => a !== null);
const distinctAirports = (flights: Flight[]) => [...new Map(airportsOf(flights).map((a) => [a.iata, a])).values()];
const distinct = (values: (string | null | undefined)[]) => new Set(values.filter(Boolean)).size;

function bothWays({ origin, destination }: Flight) {
  return origin && destination ? [origin.iata, destination.iata].sort().join(" – ") : null;
}

function Tile({ name, value }: { name: string; value: string }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{value}</dd>
    </div>
  );
}

type Bar = { label: string; count: number };

function perYear(flights: Flight[]): Bar[] {
  const years = flights.map((f) => Number(yearOf(f)));
  const first = Math.min(...years);
  // Years without a flight are part of the picture.
  return Array.from({ length: Math.max(...years) - first + 1 }, (_, i) => ({
    label: String(first + i),
    count: years.filter((y) => y === first + i).length,
  }));
}

function perMonth(flights: Flight[]): Bar[] {
  return ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"].map((label, i) => ({
    label,
    count: flights.filter((f) => Number(f.date.slice(5, 7)) === i + 1).length,
  }));
}

function Columns({ bars }: { bars: Bar[] }) {
  const highest = Math.max(...bars.map((bar) => bar.count));
  return (
    <ol className="bars">
      {bars.map(({ label, count }) => (
        <li key={label}>
          <span className="count">{count || ""}</span>
          <span className="bar" style={{ height: `${(count / highest) * 8}rem` }} />
          <span className="hint">{label}</span>
        </li>
      ))}
    </ol>
  );
}

type RankingProps = {
  title: string;
  note?: string;
  names: (string | null | undefined)[]; // one per flight; those without a value are counted as unknown
  hint?: (name: string) => ReactNode;
};

function Ranking({ title, note, names, hint }: RankingProps) {
  const counts = new Map<string, number>();
  for (const name of names) if (name) counts.set(name, (counts.get(name) ?? 0) + 1);
  const ranked = [...counts].sort(([a, m], [b, n]) => n - m || a.localeCompare(b));
  const unknown = names.filter((name) => !name).length;
  if (!names.length) return null;

  const most = Math.max(ranked[0]?.[1] ?? 0, unknown);
  const row = ([name, count]: [string, number]) => (
    <li key={name}>
      <span className="name">
        {name} {hint && <span className="hint">{hint(name)}</span>}
      </span>
      <span>{number(count)}</span>
      <span className="bar" style={{ width: `${(count / most) * 100}%` }} />
    </li>
  );
  return (
    <section>
      <h2>
        {title} {note && <span className="hint">{note}</span>}
      </h2>
      <ol className="ranking">
        {ranked.slice(0, TOP).map(row)}
        {unknown > 0 && (
          <li className="unknown">
            <span className="name">Unknown</span>
            <span>{number(unknown)}</span>
            <span className="bar" style={{ width: `${(unknown / most) * 100}%` }} />
          </li>
        )}
      </ol>
      {ranked.length > TOP && (
        <details>
          <summary>{ranked.length - TOP} more</summary>
          <ol className="ranking">{ranked.slice(TOP).map(row)}</ol>
        </details>
      )}
    </section>
  );
}

function Extreme({ title, flight }: { title: string; flight: RealFlight }) {
  return (
    <section>
      <h2>{title}</h2>
      <a href={`#/flights/${flight.id}`}>{route(flight)}</a>, {about(airTimeIsEstimate(flight), duration(flight.air_time_s))}
      <br />
      <span className="hint">
        {day(flight.date)}, {about(distanceIsEstimate(flight), km(flight.flown_km))}
      </span>
    </section>
  );
}
