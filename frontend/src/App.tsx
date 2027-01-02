import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import { type Flight, getFlights, isServerReachable } from "./api";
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
  const [offline, setOffline] = useState(false);
  const [view, setView] = useState(INITIAL_VIEW); // these two are kept here so that they survive looking at a flight
  const [year, setYear] = useState("");
  const [showManual, setShowManual] = useState(true);

  const reload = useCallback(async () => {
    isServerReachable().then((reachable) => setOffline(!reachable));
    try {
      setFlights(await getFlights());
      setError(undefined);
    } catch (error) {
      setError((error as Error).message);
    }
  }, []);
  useEffect(() => void reload(), [reload]);

  useEffect(() => {
    // Switching a VPN on fires no "online" event, so also look again when the app comes back to the front.
    const onVisible = () => offline && document.visibilityState === "visible" && reload();
    addEventListener("online", reload);
    addEventListener("offline", reload);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      removeEventListener("online", reload);
      removeEventListener("offline", reload);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [offline, reload]);

  function content() {
    if (screen === "upload") return <Upload flights={flights ?? []} offline={offline} onChange={reload} />;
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
      return <FlightPage key={flight.id} flight={flight} flights={flights} onChange={reload} />;
    }
    if (!flights.length) {
      return (
        <>
          <h1>No flights yet</h1>
          <p>
            <a href="#/upload">Upload your Flightradar24 logs</a>, or add flights by hand there, to see them here.
          </p>
        </>
      );
    }
    if (screen === "flights") {
      return <FlightList flights={flights} view={view} offline={offline} onView={setView} onChange={reload} />;
    }
    const settings = { year, onYear: setYear, showManual, onShowManual: setShowManual };
    if (screen !== "rimowa") return <Overview title="Overview" flights={flights} {...settings} />;
    const withRimowa = flights.filter((f) => f.rimowa);
    if (withRimowa.length) return <Overview title="Rimowa" flights={withRimowa} {...settings} />;
    return (
      <>
        <h1>Rimowa</h1>
        <p>
          No flight with the Rimowa yet. Tick the box next to a flight in the <a href="#/flights">flight list</a>.
        </p>
      </>
    );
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
        {link("rimowa", "Rimowa")}
        {link("upload", "Upload")}
      </nav>
      <main>
        {offline && flights && screen !== "upload" && (
          <p className="notice" role="status">
            The server cannot be reached. These are the flights from the last visit.
          </p>
        )}
        {content()}
      </main>
    </>
  );
}
