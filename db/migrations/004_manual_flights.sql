-- Flights that were added by hand, without a log, and whether the Rimowa suitcase was there.

ALTER TABLE flight
    ADD COLUMN date    date,  -- the local date at the origin; until now it was worked out from the take-off
    ADD COLUMN rimowa  boolean NOT NULL DEFAULT false;

UPDATE flight SET date = (takeoff AT TIME ZONE coalesce(
    (SELECT timezone FROM airport WHERE iata = origin), 'UTC'))::date;

-- Everything that only a log can tell may now be missing.
ALTER TABLE flight
    ALTER COLUMN date SET NOT NULL,
    ALTER COLUMN callsign DROP NOT NULL,
    ALTER COLUMN first_seen DROP NOT NULL,
    ALTER COLUMN takeoff DROP NOT NULL,
    ALTER COLUMN landing DROP NOT NULL,
    ALTER COLUMN takeoff_source DROP NOT NULL,
    ALTER COLUMN landing_source DROP NOT NULL,
    ALTER COLUMN flown_km DROP NOT NULL,
    ALTER COLUMN max_altitude_ft DROP NOT NULL,
    ALTER COLUMN log_source DROP NOT NULL,

    -- The database works this out by itself, so it always fits the rest of the row.
    ADD COLUMN real_data boolean GENERATED ALWAYS AS (first_seen IS NOT NULL) STORED,

    -- A flight has either everything that every log contains, or nothing from a log. Nothing in between.
    ADD CONSTRAINT flight_log_complete_or_absent CHECK (
        CASE WHEN first_seen IS NOT NULL
        THEN num_nulls(callsign, takeoff, landing, takeoff_source, landing_source,
                       flown_km, max_altitude_ft, log_source) = 0
        ELSE num_nonnulls(callsign, takeoff, landing, takeoff_source, landing_source,
                          flown_km, max_altitude_ft, log_source, registration, off_block, on_block,
                          scheduled_departure, actual_departure, scheduled_arrival, actual_arrival) = 0
             AND num_nulls(origin, destination) = 0
        END
    );

COMMENT ON COLUMN flight.path IS
    'Line for maps: [[lon, lat], ...]. The simplified track, or the shortest route if real_data is false.';
