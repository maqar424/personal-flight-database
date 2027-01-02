import type { Airport, Flight } from "./api";

const LOCALE = "en-GB";

export function plural(count: number, noun: string) {
  return `${number(count)} ${noun}${count === 1 ? "" : "s"}`;
}

export const number = (value: number) => Math.round(value).toLocaleString(LOCALE);

export const km = (value: number) => `${number(value)}\u00a0km`; // no line break before the unit

/** 2030-05-01 -> 1 May 2030 */
export function day(date: string) {
  return new Date(date).toLocaleDateString(LOCALE, { timeZone: "UTC", day: "numeric", month: "short", year: "numeric" });
}

/** The local time at an airport, with the date if it is not the date of the flight. */
export function clock(time: string, airport: Airport | null, flightDate: string) {
  const timeZone = airport?.timezone ?? "UTC";
  const at = new Date(time);
  const clock = at.toLocaleTimeString(LOCALE, { timeZone, hour: "2-digit", minute: "2-digit" });
  const date = at.toLocaleDateString("sv-SE", { timeZone }); // Swedish dates look like 2030-05-01
  return clock + (airport?.timezone ? "" : " UTC") + (date === flightDate ? "" : `, ${day(date)}`);
}

export function duration(seconds: number) {
  const minutes = Math.round(seconds / 60);
  const h = Math.floor(minutes / 60);
  return h ? `${h} h ${String(minutes % 60).padStart(2, "0")} min` : `${minutes} min`;
}

export function delay(actual: string, scheduled: string) {
  const minutes = Math.round((Date.parse(actual) - Date.parse(scheduled)) / 60_000);
  if (!minutes) return "on time";
  return `${duration(Math.abs(minutes) * 60)} ${minutes > 0 ? "late" : "early"}`;
}

export const placeName = (airport: Airport) => airport.city ?? airport.name ?? airport.iata;

export const countryName = (code: string | null) =>
  code && new Intl.DisplayNames("en", { type: "region" }).of(code);

/** Lower case and without accents, so that "dusseldorf" finds "Düsseldorf". */
export const plain = (text: string) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();

export const route = (flight: Flight) => `${flight.origin?.iata ?? "?"} → ${flight.destination?.iata ?? "?"}`;

/** Some logs start or end in mid-air. Then the time in the air is too short, unless the log also names the real time. */
export const airTimeIsEstimate = (flight: Flight) =>
  flight.takeoff_source === "first_point" || flight.landing_source === "last_point";

/** The distance is always missing the part that has no positions. Without a log, only the direct distance is known. */
export const distanceIsEstimate = (flight: Flight) =>
  flight.takeoff_source !== "track" || flight.landing_source !== "track";

export const distance = (flight: Flight) => flight.flown_km ?? flight.direct_km ?? 0;

export const about = (isEstimate: boolean, text: string) => (isEstimate ? `about ${text}` : text);
