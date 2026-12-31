import { type KeyboardEvent, type PointerEvent, useEffect, useRef, useState } from "react";
import type { TrackPoint } from "./api";
import { duration, number } from "./format";

const LEFT = 40;
const RIGHT = 12;
const TOP = 8;
const HEIGHT = 110;

type Measure = { title: string; value: (p: TrackPoint) => number; step: number; tick: (value: number) => string };
const MEASURES: Measure[] = [
  { title: "Altitude (ft)", value: (p) => p[3], step: 10_000, tick: (v) => (v ? `${v / 1000}K` : "0") },
  { title: "Speed over ground (kt)", value: (p) => p[4], step: 200, tick: String },
];

/** Altitude and speed over time: two charts, because they have different scales, with one common reading line. */
export function TrackCharts({ stretches, takeoff }: { stretches: TrackPoint[][]; takeoff: number }) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [cursor, setCursor] = useState<number>(); // index in `track`

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);

  const track = stretches.flat();
  const start = track[0][0];
  const end = track[track.length - 1][0];
  const x = (ts: number) => LEFT + ((ts - start) / (end - start)) * (width - LEFT - RIGHT);

  function onPointer(event: PointerEvent) {
    const left = event.clientX - box.current!.getBoundingClientRect().left;
    const ts = start + ((left - LEFT) / (width - LEFT - RIGHT)) * (end - start);
    setCursor(nearest(track, ts));
  }

  function onKey(event: KeyboardEvent) {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const by = step * Math.ceil(track.length / 100);
    setCursor(Math.min(track.length - 1, Math.max(0, (cursor ?? 0) + by)));
  }

  const point = cursor === undefined ? undefined : track[cursor];
  return (
    <div
      ref={box}
      className="charts"
      tabIndex={0}
      role="group"
      aria-label="Altitude and speed over time. The arrow keys read out values."
      onPointerMove={onPointer}
      onPointerDown={onPointer}
      onPointerLeave={() => setCursor(undefined)}
      onKeyDown={onKey}
      onBlur={() => setCursor(undefined)}
    >
      <p className="readout" aria-live="polite">
        {point ? <Readout point={point} takeoff={takeoff} /> : "The time counts from take-off. Point at a chart to read its values."}
      </p>
      {width > 0 &&
        MEASURES.map((measure) => (
          <Chart key={measure.title} {...{ ...measure, stretches, x, width, takeoff, end, point }} />
        ))}
    </div>
  );
}

function Readout({ point: [ts, , , altitude, speed], takeoff }: { point: TrackPoint; takeoff: number }) {
  const seconds = ts - takeoff;
  return (
    <>
      <strong>{number(altitude)} ft</strong> ({number(altitude * 0.3048)} m), <strong>{speed} kt</strong> (
      {number(speed * 1.852)} km/h)
      <br />
      {duration(Math.abs(seconds))} {seconds < 0 ? "before" : "after"} take-off
    </>
  );
}

type ChartProps = Measure & {
  stretches: TrackPoint[][];
  x: (ts: number) => number;
  width: number;
  takeoff: number;
  end: number;
  point?: TrackPoint;
};

function Chart({ title, value, step, tick, stretches, x, width, takeoff, end, point }: ChartProps) {
  const highest = Math.max(step, ...stretches.flat().map(value));
  const bottom = TOP + HEIGHT;
  const y = (v: number) => bottom - (v / highest) * HEIGHT;
  const ticks = Array.from({ length: Math.floor(highest / step) + 1 }, (_, i) => i * step);

  const hours = (end - takeoff) / 3600;
  const every = [0.25, 0.5, 1, 2, 3, 6].find((h) => (hours / h) * 60 < width - LEFT) ?? 6;
  const times = Array.from({ length: Math.floor(hours / every) + 1 }, (_, i) => i * every);

  return (
    <figure>
      <figcaption>{title}</figcaption>
      <svg width={width} height={bottom + 20} aria-hidden="true">
        {ticks.map((v) => (
          <g key={v}>
            <line className={v ? "grid" : "axis"} x1={LEFT} x2={width - RIGHT} y1={y(v)} y2={y(v)} />
            <text x={LEFT - 6} y={y(v)} dy="0.32em" textAnchor="end">
              {tick(v)}
            </text>
          </g>
        ))}
        {times.map((h) => (
          <text key={h} x={x(takeoff + h * 3600)} y={bottom + 15} textAnchor="middle">
            {every < 1 ? `${h * 60} min` : `${h} h`}
          </text>
        ))}
        {stretches.map((points) => {
          const line = points.map((p) => `${x(p[0]).toFixed(1)},${y(value(p)).toFixed(1)}`).join(" ");
          const [from, to] = [x(points[0][0]), x(points[points.length - 1][0])];
          return (
            <g key={points[0][0]}>
              <polygon className="wash" points={`${from},${bottom} ${line} ${to},${bottom}`} />
              <polyline className="line" points={line} />
            </g>
          );
        })}
        {point && (
          <>
            <line className="cursor" x1={x(point[0])} x2={x(point[0])} y1={TOP} y2={bottom} />
            <circle className="dot" cx={x(point[0])} cy={y(value(point))} r={5} />
          </>
        )}
      </svg>
    </figure>
  );
}

function nearest(track: TrackPoint[], ts: number) {
  let low = 0;
  let high = track.length - 1;
  while (high - low > 1) {
    const middle = (low + high) >> 1;
    if (track[middle][0] < ts) low = middle;
    else high = middle;
  }
  return ts - track[low][0] < track[high][0] - ts ? low : high;
}
