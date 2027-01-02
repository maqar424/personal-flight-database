import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useEffect, useRef } from "react";
import type { Airport } from "./api";
import { placeName } from "./format";

export type Line = { points: [lat: number, lon: number][]; gap?: boolean; manual?: boolean };

/**
 * Paths and airports on OpenStreetMap. A `gap` is a stretch without any positions and is drawn dashed.
 * A `manual` line is the shortest route of a flight without a log and is drawn in grey.
 */
export function FlightMap({ lines, airports, label }: { lines: Line[]; airports: Airport[]; label: string }) {
  const element = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map>(null);

  useEffect(() => {
    map.current = L.map(element.current!, { zoomSnap: 0.5 }).setView([30, 10], 1);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map.current);
    return () => {
      map.current!.remove();
      map.current = null;
    };
  }, []);

  useEffect(() => {
    const layer = L.featureGroup();
    const bounds = L.latLngBounds([]);
    const unwrapped = lines.map((line) => ({ ...line, points: unwrap(line.points) }));
    // The background repeats every 360° when it is moved sideways, so everything on it has to repeat as well.
    for (const shift of [0, -360, 360]) {
      for (const { points, gap, manual } of unwrapped) {
        const line = points.map(([lat, lon]) => L.latLng(lat, lon + shift));
        const className = ["path", gap && "gap", manual && "manual"].filter(Boolean).join(" ");
        // Leaflet leaves out points to draw faster; on a long arc one can see that.
        L.polyline(line, { className, interactive: false, smoothFactor: manual ? 0.2 : 1 }).addTo(layer);
        if (!shift) bounds.extend(L.latLngBounds(line));
      }
      for (const airport of airports) {
        if (airport.lat === null || airport.lon === null) continue;
        if (!shift && bounds.isValid()) {
          // An airport can be far from the line if the log starts or ends in mid-air: show it too.
          const turns = Math.round((bounds.getCenter().lng - airport.lon) / 360);
          bounds.extend([airport.lat, airport.lon + 360 * turns]);
        }
        L.circleMarker([airport.lat, airport.lon + shift], { className: "airport", radius: 5 })
          .bindTooltip(document.createTextNode(`${airport.iata} ${placeName(airport)}`) as unknown as HTMLElement)
          .addTo(layer);
      }
    }
    layer.addTo(map.current!);
    if (bounds.isValid()) map.current!.fitBounds(bounds, { padding: [20, 20], animate: false });
    return () => void layer.remove();
  }, [lines, airports]);

  return <div ref={element} className="map" role="region" aria-label={label} />;
}

/** Let longitudes run past ±180° instead of jumping, or the line would go once around the world. */
function unwrap(points: Line["points"]): Line["points"] {
  let last = points[0]?.[1] ?? 0;
  const line = points.map(([lat, lon]): [number, number] => {
    last = lon + 360 * Math.round((last - lon) / 360);
    return [lat, last];
  });
  // Tokyo to Los Angeles ends at 242°, the way back at -220°. Move both to the same side of the map.
  const lons = line.map(([, lon]) => lon);
  const turns = Math.round((Math.min(...lons) + Math.max(...lons)) / 2 / 360);
  return line.map(([lat, lon]) => [lat, lon - 360 * turns]);
}
