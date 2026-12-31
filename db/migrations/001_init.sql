-- Base schema. Applied once by the app at startup; never edit it after the first release, add 002_*.sql instead.
-- All times are UTC instants. Local times are worked out for display from airport.timezone.

CREATE TABLE airport (
    iata      text PRIMARY KEY CHECK (iata ~ '^[A-Z0-9]{3}$'),
    name      text NOT NULL,
    city      text,
    country   text,              -- ISO 3166-1 alpha-2
    lat       double precision,  -- null if the airport came from a log and is not in the seed list
    lon       double precision,
    timezone  text               -- IANA name, e.g. Europe/Berlin
);

CREATE TABLE aircraft (
    registration  text PRIMARY KEY,
    type_code     text,          -- ICAO type, e.g. A20N
    model         text
);

CREATE TABLE flight (
    id                   integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    callsign             text NOT NULL,
    flight_number        text,   -- missing in some logs
    airline              text,
    registration         text REFERENCES aircraft,
    origin               text REFERENCES airport,
    destination          text REFERENCES airport,

    -- From the KML header. Missing in most logs before mid-2024.
    scheduled_departure  timestamptz,
    actual_departure     timestamptz,
    scheduled_arrival    timestamptz,
    actual_arrival       timestamptz,

    -- Worked out from the track. The *_source columns say how good the time is.
    first_seen           timestamptz NOT NULL,
    takeoff              timestamptz NOT NULL,
    landing              timestamptz NOT NULL,
    takeoff_source       text NOT NULL CHECK (takeoff_source IN ('track', 'header', 'first_point')),
    landing_source       text NOT NULL CHECK (landing_source IN ('track', 'header', 'last_point')),
    off_block            timestamptz,
    on_block             timestamptz,
    air_time             interval GENERATED ALWAYS AS (landing - takeoff) STORED,
    block_time           interval GENERATED ALWAYS AS (on_block - off_block) STORED,
    flown_km             real NOT NULL,
    direct_km            real,   -- great circle, null if an airport has no position
    max_altitude_ft      integer NOT NULL,
    path                 jsonb NOT NULL,  -- simplified track for maps: [[lon, lat], ...]

    -- Typed in by the user.
    seat                 text,
    notes                text,

    log_source           text NOT NULL,
    created_at           timestamptz NOT NULL DEFAULT now(),

    CHECK (landing > takeoff),
    UNIQUE (callsign, first_seen)  -- the same flight cannot be stored twice, even if the file bytes differ
);

CREATE INDEX flight_takeoff_idx ON flight (takeoff);

-- The uploaded files, byte for byte, but under a name that says which flight it is. With these, one
-- pg_dump is a complete backup and every derived column can be recalculated after a parser change.
CREATE TABLE flight_file (
    flight_id  integer NOT NULL REFERENCES flight ON DELETE CASCADE,
    kind       text NOT NULL CHECK (kind IN ('csv', 'kml')),
    name       text NOT NULL,  -- from parser.file_name, e.g. 2030-05-01_XX123_DUS-MUC.kml
    sha256     bytea NOT NULL UNIQUE,
    content    bytea NOT NULL,
    PRIMARY KEY (flight_id, kind)
);

CREATE TABLE track_point (
    flight_id    integer NOT NULL REFERENCES flight ON DELETE CASCADE,
    ts           timestamptz NOT NULL,
    lat          double precision NOT NULL,
    lon          double precision NOT NULL,
    altitude_ft  integer NOT NULL,  -- 0 on the ground
    speed_kt     smallint NOT NULL,
    heading      smallint NOT NULL,
    PRIMARY KEY (flight_id, ts)
);
