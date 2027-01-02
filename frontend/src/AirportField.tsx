import { type KeyboardEvent, useEffect, useId, useMemo, useRef, useState } from "react";
import { type AirportChoice, getAirports } from "./api";
import { countryName, plain } from "./format";

const SUGGESTIONS = 8;

type Entry = AirportChoice & { text: string; plainCity: string };
let airportList: Promise<Entry[]> | undefined; // loaded once, when a form first needs it

export function useAirports() {
  const [airports, setAirports] = useState<Entry[]>();
  const [error, setError] = useState<string>();
  useEffect(() => {
    airportList ??= getAirports().then((list) =>
      list.map((a) => ({ ...a, text: plain([a.iata, a.city, a.name].join(" ")), plainCity: plain(a.city ?? "") })),
    );
    airportList.then(setAirports, (error: Error) => {
      airportList = undefined; // so that the next form tries again
      setError(`The airports could not be loaded. ${error.message}`);
    });
  }, []);
  return { airports, error };
}

function search(airports: Entry[], text: string): Entry[] {
  const wanted = plain(text);
  if (!wanted) return [];
  const words = wanted.split(/\s+/);
  const rank = (a: Entry) => (a.iata.toLowerCase() === wanted ? 0 : a.plainCity.startsWith(wanted) ? 1 : 2);
  return airports
    .filter((a) => words.every((word) => a.text.includes(word)))
    .sort((a, b) => rank(a) - rank(b) || a.plainCity.localeCompare(b.plainCity))
    .slice(0, SUGGESTIONS);
}

const title = (airport: AirportChoice) => [airport.iata, airport.city ?? airport.name].filter(Boolean).join(" – ");

type Props = { name: string; label: string; airports: Entry[] | undefined; initial?: AirportChoice | null };

/** A text field that suggests airports. The form receives the code of the chosen one under `name`. */
export function AirportField({ name, label, airports = [], initial }: Props) {
  const [text, setText] = useState(initial ? title(initial) : "");
  const [chosen, setChosen] = useState(initial?.iata ?? "");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const id = useId();
  const found = useMemo(() => (open ? search(airports, text) : []), [open, airports, text]);

  useEffect(() => input.current!.setCustomValidity(chosen ? "" : "Choose an airport from the list."), [chosen]);

  function choose(airport: Entry) {
    setChosen(airport.iata);
    setText(title(airport));
    setOpen(false);
  }

  function onKeyDown(event: KeyboardEvent) {
    if (!found.length) return;
    if (event.key === "ArrowDown") setActive((active + 1) % found.length);
    else if (event.key === "ArrowUp") setActive((active + found.length - 1) % found.length);
    else if (event.key === "Enter") choose(found[active]);
    else if (event.key === "Escape") setOpen(false);
    else return;
    event.preventDefault();
  }

  function onBlur() {
    // Typing a code and moving on is enough.
    if (!chosen && found[0]?.iata === text.trim().toUpperCase()) choose(found[0]);
    setOpen(false);
  }

  return (
    <div className="airport-field">
      <label>
        {label}
        <input
          ref={input}
          role="combobox"
          aria-expanded={found.length > 0}
          aria-controls={id}
          aria-activedescendant={found.length ? `${id}-${active}` : undefined}
          aria-autocomplete="list"
          autoComplete="off"
          placeholder="City or code"
          value={text}
          onChange={(event) => {
            setText(event.target.value);
            setChosen("");
            setActive(0);
            setOpen(true);
          }}
          onKeyDown={onKeyDown}
          onBlur={onBlur}
        />
      </label>
      <input type="hidden" name={name} value={chosen} />
      {found.length > 0 && (
        <ul role="listbox" id={id} aria-label={label}>
          {found.map((airport, i) => (
            <li
              key={airport.iata}
              id={`${id}-${i}`}
              role="option"
              aria-selected={i === active}
              onMouseDown={(event) => event.preventDefault()} // keeps the field focused until the click arrives
              onClick={() => choose(airport)}
            >
              <strong>{airport.iata}</strong> {airport.city}
              <br />
              <span className="hint">{[airport.name, countryName(airport.country)].filter(Boolean).join(", ")}</span>
            </li>
          ))}
        </ul>
      )}
      {open && airports.length > 0 && text.trim().length > 1 && !found.length && (
        <p className="hint">No airport with this name or code.</p>
      )}
    </div>
  );
}
