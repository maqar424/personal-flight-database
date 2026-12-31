import type { Chosen } from "./files";

/** Of an airport that is not in the airport list, only the code and the city are known. */
export type Airport = {
  iata: string;
  name: string | null;
  city: string | null;
  country: string | null;
  lat: number | null;
  lon: number | null;
  timezone: string | null;
};

export type Aircraft = { registration: string; type_code: string | null; model: string | null };

/** Times are UTC instants. What the log does not say is null. */
export type Flight = {
  id: number;
  callsign: string;
  flight_number: string | null;
  airline: string | null;
  log_source: string;
  date: string; // local date at the origin, YYYY-MM-DD
  origin: Airport | null;
  destination: Airport | null;
  aircraft: Aircraft | null;
  scheduled_departure: string | null;
  scheduled_arrival: string | null;
  off_block: string | null;
  on_block: string | null;
  takeoff: string;
  landing: string;
  takeoff_source: "track" | "header" | "first_point";
  landing_source: "track" | "header" | "last_point";
  air_time_s: number;
  block_time_s: number | null;
  flown_km: number;
  direct_km: number | null;
  max_altitude_ft: number;
  seat: string | null;
  notes: string | null;
  path: [lon: number, lat: number][];
};

export type TrackPoint = [ts: number, lat: number, lon: number, altitudeFt: number, speedKt: number, heading: number];

export type FlightDetails = Flight & {
  files: { kind: "kml" | "csv"; name: string }[];
  track: TrackPoint[];
  gps_errors: number[]; // times of the points whose position is impossible
};

export type FlightFiles = { flight_id: number; flight: string; files: string[] };
export type UploadResult = {
  added: FlightFiles[];
  duplicates: FlightFiles[];
  errors: { file: string; reason: string }[];
};

const UNREACHABLE = "The server could not be reached.";

export const getFlights = async (): Promise<Flight[]> => (await call("GET", "/api/flights")).json();

/** The service worker answers getFlights() from its memory when the server is away; this question it passes on. */
export const isServerReachable = () =>
  fetch("/api/health", { signal: AbortSignal.timeout(5000) }).then(
    () => true,
    () => false,
  );

export const getFlight = async (id: number): Promise<FlightDetails> => (await call("GET", `/api/flights/${id}`)).json();

export const changeFlight = (id: number, changes: { seat: string; notes: string }) =>
  call("PATCH", `/api/flights/${id}`, changes);

export const deleteFlight = (id: number) => call("DELETE", `/api/flights/${id}`);

export const fileUrl = (id: number, kind: string) => `/api/flights/${id}/files/${kind}`;

async function call(method: string, url: string, body?: unknown): Promise<Response> {
  const options = body ? { body: JSON.stringify(body), headers: { "Content-Type": "application/json" } } : {};
  const response = await fetch(url, { method, ...options }).catch(() => {
    throw new Error(UNREACHABLE);
  });
  if (!response.ok) throw new Error(reason(response.status, await response.json().catch(() => null)));
  return response;
}

function reason(status: number, answer: { detail?: unknown } | null): string {
  return typeof answer?.detail === "string" ? answer.detail : `The server answered with error ${status}.`;
}

/** Send all files in one request; otherwise a KML and its CSV could be torn apart. */
export function upload(files: Chosen[], onProgress: (share: number) => void): Promise<UploadResult> {
  const form = new FormData();
  for (const { file, name } of files) form.append("files", file, name);
  // fetch() cannot report how much has been sent; XMLHttpRequest can.
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", "/api/uploads");
    request.responseType = "json";
    request.upload.onprogress = (event) => event.lengthComputable && onProgress(event.loaded / event.total);
    request.onload = () =>
      request.status === 200 ? resolve(request.response) : reject(new Error(reason(request.status, request.response)));
    request.onerror = () => reject(new Error(`${UNREACHABLE} Or a file changed while it was being sent.`));
    request.send(form);
  });
}
