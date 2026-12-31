import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import { type Flight, getFlights } from "./api";
import { FlightList, INITIAL_VIEW } from "./FlightList";
import { FlightPage } from "./FlightPage";
import { Overview } from "./Overview";
import { Upload } from "./Upload";

// The address after "#" says which screen is open, so links, reloading and the back button work.
// popstate comes before the browser restores the scroll position; hashchange would come too late.
function subscribe(onChange: () => void) {
  addEventListener("popstate", onChange);
  return () => removeEventListener("popstate", onChange);
}

export function App() {
  const [, screen = "", id] = useSyncExternalStore(subscribe, () => location.hash).split("/");
  const [flights, setFlights] = useState<Flight[]>();
  const [error, setError] = useState<string>();
  const [view, setView] = useState(INITIAL_VIEW); // these two are kept here so that they survive looking at a flight
  const [year, setYear] = useState("");

  const reload = useCallback(async () => {
    try {
      setFlights(await getFlights());
      setError(undefined);
    } catch (error) {
      setError((error as Error).message);
    }
  }, []);
  useEffect(() => void reload(), [reload]);

  function content() {
    if (screen === "upload") return <Upload onAdded={reload} />;
    if (!flights) {
      if (!error) return <p role="status">Loading …</p>;
      return (
        <>
          <p className="error">{error}</p>
          <button onClick={reload}>Try again</button>
        </>
      );
    }
    if (screen === "flights" && id) {
      const flight = flights.find((f) => f.id === Number(id));
      if (!flight) return <p>There is no such flight.</p>;
      return <FlightPage key={flight.id} flight={flight} onChange={reload} />;
    }
    if (!flights.length) {
      return (
        <>
          <h1>No flights yet</h1>
          <p>
            <a href="#/upload">Upload your Flightradar24 logs</a> to see them here.
          </p>
        </>
      );
    }
    if (screen === "flights") return <FlightList flights={flights} view={view} onView={setView} />;
    return <Overview flights={flights} year={year} onYear={setYear} />;
  }

  const link = (to: string, label: string) => (
    <a href={`#/${to}`} aria-current={to === screen ? "page" : undefined}>
      {label}
    </a>
  );
  return (
    <>
      <nav>
        {link("", "Overview")}
        {link("flights", "Flights")}
        {link("upload", "Upload")}
      </nav>
      <main>{content()}</main>
    </>
  );
}
