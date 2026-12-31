import type { Chosen } from "./files";

export type FlightFiles = { flight_id: number; flight: string; files: string[] };
export type UploadResult = {
  added: FlightFiles[];
  duplicates: FlightFiles[];
  errors: { file: string; reason: string }[];
};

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
    request.onload = () => {
      if (request.status === 200) return resolve(request.response);
      const detail = request.response?.detail;
      reject(new Error(typeof detail === "string" ? detail : `The server answered with error ${request.status}.`));
    };
    request.onerror = () => reject(new Error("The server could not be reached, or a file changed while it was read."));
    request.send(form);
  });
}
