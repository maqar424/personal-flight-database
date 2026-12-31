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
    if (screen === "upload") return <Upload offline={offline} onAdded={reload} />;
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
