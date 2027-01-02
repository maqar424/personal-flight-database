import { type ChangeEvent, type DragEvent, useState } from "react";
import { type Flight, type FlightFiles, type UploadResult, upload } from "./api";
import { type Chosen, fromDrop, fromInput } from "./files";
import { AddManually } from "./FlightForm";
import { plural } from "./format";

type State =
  | { step: "idle" }
  | { step: "sending"; count: number; share: number }
  | { step: "done"; result: UploadResult }
  | { step: "failed"; reason: string };

type Props = { flights: Flight[]; offline: boolean; onChange: () => Promise<void> };

export function Upload({ flights, offline, onChange }: Props) {
  const [state, setState] = useState<State>({ step: "idle" });
  const [over, setOver] = useState(false);
  const disabled = offline || state.step === "sending";

  async function start(choose: () => Chosen[] | Promise<Chosen[]>) {
    try {
      const files = await choose();
      if (!files.length) return setState({ step: "failed", reason: "There are no files in there." });
      const count = files.length;
      setState({ step: "sending", count, share: 0 });
      const result = await upload(files, (share) => setState({ step: "sending", count, share }));
      setState({ step: "done", result });
      if (result.added.length) await onChange();
    } catch (error) {
      setState({ step: "failed", reason: error instanceof Error ? error.message : String(error) });
    }
  }

  function onChoose(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget;
    const files = fromInput(input.files!);
    input.value = ""; // so that choosing the same files again counts as a change
    if (files.length) start(() => files);
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setOver(false);
    const data = event.dataTransfer;
    if (!disabled) start(() => fromDrop(data));
  }

  return (
    <>
      <h1>Upload flights</h1>
      <div
        className={over ? "drop over" : "drop"}
        onDragOver={(event) => {
          event.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={onDrop}
      >
        <p>Drop Flightradar24 logs or a whole folder here, or</p>
        <label className="button">
          Choose files
          <input type="file" multiple disabled={disabled} onChange={onChoose} />
        </label>{" "}
        <label className="button">
          Choose a folder
          <input type="file" webkitdirectory="" disabled={disabled} onChange={onChoose} />
        </label>
        <p className="hint">Each flight is a .kml file, ideally with its .csv. Choose both together.</p>
      </div>
      <div role="status">
        {offline && <p className="notice">The server cannot be reached. Uploading works again as soon as you are online.</p>}
        {state.step === "sending" && <Progress {...state} />}
        {state.step === "failed" && <p className="error">{state.reason}</p>}
        {state.step === "done" && <Result {...state.result} />}
      </div>
      <AddManually flights={flights} offline={offline} onChange={onChange} />
    </>
  );
}

function Progress({ count, share }: { count: number; share: number }) {
  if (share < 1) {
    return (
      <p>
        Sending {plural(count, "file")} … <progress value={share} />
      </p>
    );
  }
  return (
    <p>
      Reading and storing the flights … <progress />
    </p>
  );
}

function Result({ added, duplicates, errors }: UploadResult) {
  return (
    <>
      <Flights title="Added" flights={added} />
      <Flights title="Already there" flights={duplicates} />
      {errors.length > 0 && (
        <section>
          <h2>Failed: {plural(errors.length, "file")}</h2>
          <ul>
            {errors.map(({ file, reason }, i) => (
              <li key={i}>
                <strong>{file}</strong>
                <br />
                <span className="error">{reason}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

function Flights({ title, flights }: { title: string; flights: FlightFiles[] }) {
  if (!flights.length) return null;
  return (
    <section>
      <h2>
        {title}: {plural(flights.length, "flight")}
      </h2>
      <ul>
        {flights.map(({ flight_id, flight, files, was_manual }, i) => (
          <li key={i}>
            <a href={`#/flights/${flight_id}`}>{flight.replaceAll("_", " ")}</a>
            <br />
            <span className="hint">
              {files.join(", ")}
              {was_manual && ". Added to the flight you had entered by hand."}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
