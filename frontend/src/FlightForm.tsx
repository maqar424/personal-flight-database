import { type FormEvent, useState } from "react";
import { AirportField, useAirports } from "./AirportField";
import { addFlight, changeFlight, type Flight, type FlightValues } from "./api";
import { day } from "./format";

/** What the owner types in for a flight without a log. */
function ManualFields({ flight, flights }: { flight?: Flight; flights: Flight[] }) {
  const { airports, error } = useAirports();
  const airlines = [...new Set(flights.map((f) => f.airline).filter((name) => name !== null))].sort();
  return (
    <>
      <label>
        Departure date
        <input
          type="date"
          name="date"
          required
          min="1950-01-01"
          max={new Date().toLocaleDateString("sv-SE")} // today, written as 2030-05-01
          defaultValue={flight?.date}
        />
      </label>
      {error && <p className="error">{error}</p>}
      <AirportField name="origin" label="Departure airport" airports={airports} initial={flight?.origin} />
      <AirportField name="destination" label="Arrival airport" airports={airports} initial={flight?.destination} />
      <label>
        Flight number (optional)
        <input name="flight_number" defaultValue={flight?.flight_number ?? ""} size={10} autoComplete="off" />
      </label>
      <label>
        Airline (optional)
        <input name="airline" defaultValue={flight?.airline ?? ""} list="airlines" autoComplete="off" />
      </label>
      <datalist id="airlines">
        {airlines.map((name) => (
          <option key={name}>{name}</option>
        ))}
      </datalist>
    </>
  );
}

function PersonalFields({ flight }: { flight?: Flight }) {
  const optional = flight ? "" : " (optional)";
  return (
    <>
      <label className="check">
        <input type="checkbox" name="rimowa" defaultChecked={flight?.rimowa} /> Rimowa suitcase was with me
      </label>
      <label>
        Seat{optional}
        <input name="seat" defaultValue={flight?.seat ?? ""} size={6} autoComplete="off" />
      </label>
      <label>
        Notes{optional}
        <textarea name="notes" defaultValue={flight?.notes ?? ""} rows={3} />
      </label>
    </>
  );
}

/** Only the fields that are on the page. The server leaves everything else as it is. */
function read(form: HTMLFormElement): FlightValues {
  const data = new FormData(form);
  return { ...(Object.fromEntries(data) as FlightValues), rimowa: data.has("rimowa") };
}

type AddProps = { flights: Flight[]; offline: boolean; onChange: () => Promise<void> };

export function AddManually({ flights, offline, onChange }: AddProps) {
  const [open, setOpen] = useState(false);
  const [added, setAdded] = useState<{ id: number; name: string }[]>([]);
  const [error, setError] = useState<string>();
  const [sending, setSending] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = read(event.currentTarget);
    const name = `${values.origin} → ${values.destination}, ${day(values.date!)}`;
    const same = (f: Flight) =>
      f.date === values.date && f.origin?.iata === values.origin && f.destination?.iata === values.destination;
    if (flights.some(same) && !confirm(`There is already a flight ${name}.\n\nAdd another one?`)) return;
    setSending(true);
    setError(undefined);
    try {
      const { id } = await addFlight(values);
      setAdded([{ id, name }, ...added]); // also empties the form for the next flight, see its key
      await onChange();
    } catch (error) {
      setError(`Not added. ${(error as Error).message}`);
    }
    setSending(false);
  }

  return (
    <section>
      <h2>No log?</h2>
      <p>
        Add the flight by hand. The distance and the line on the map then come from the two airports. If you find the log
        later, upload it above: it is added to the flight with the same date and airports.
      </p>
      {!open && (
        <button disabled={offline} onClick={() => setOpen(true)}>
          Add manually
        </button>
      )}
      {open && (
        <form key={added.length} onSubmit={onSubmit}>
          <ManualFields flights={flights} />
          <PersonalFields />
          <button disabled={offline || sending}>Add flight</button>
        </form>
      )}
      <div role="status">
        {error && <p className="error">{error}</p>}
        {added.length > 0 && (
          <ul className="added">
            {added.map(({ id, name }) => (
              <li key={id}>
                Added: <a href={`#/flights/${id}`}>{name}</a>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

type EditProps = { flight: Flight; flights: Flight[]; onChange: () => Promise<void> };

export function EditFlight({ flight, flights, onChange }: EditProps) {
  const [message, setMessage] = useState<{ text: string; failed?: boolean }>();
  const [correcting, setCorrecting] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      await changeFlight(flight.id, read(event.currentTarget));
      await onChange();
      setCorrecting(false);
      setMessage({ text: "Saved." });
    } catch (error) {
      setMessage({ text: `Not saved. ${(error as Error).message}`, failed: true });
    }
  }

  return (
    <form onSubmit={onSubmit} onChange={() => setMessage(undefined)}>
      <PersonalFields flight={flight} />
      {!flight.real_data && !correcting && (
        <p>
          <button type="button" onClick={() => setCorrecting(true)}>
            Correct date, airports, flight number or airline
          </button>
        </p>
      )}
      {correcting && <ManualFields flight={flight} flights={flights} />}
      <button>Save</button>{" "}
      <span role="status" className={message?.failed ? "error" : undefined}>
        {message?.text}
      </span>
    </form>
  );
}
