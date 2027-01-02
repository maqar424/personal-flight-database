-- Access for a separate program that adds photos and videos to flights. It reads the flights, and keeps
-- its own tables in the schema (a named area of the database) "media". It cannot change anything else.

-- Users belong to the whole server, so this one is still there when an older backup is restored.
-- Without a password it cannot log in from outside. The owner sets one by hand, see README.md.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'flight_media') THEN
        CREATE ROLE flight_media LOGIN;
    END IF;
END
$$;

CREATE SCHEMA media AUTHORIZATION flight_media;

GRANT SELECT ON flight, airport, aircraft, track_point TO flight_media;
GRANT REFERENCES ON flight TO flight_media;  -- lets its tables link to a flight
