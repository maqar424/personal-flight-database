-- Berlin Tegel closed in 2020 and is not in the seed list this database was filled from, but old flights went there.

-- Only if the list is already there. In a new database it is loaded after the migrations, with Tegel in it,
-- and only into an empty table.
INSERT INTO airport (iata, name, city, country, lat, lon, timezone)
SELECT 'TXL', 'Berlin Tegel Airport (closed)', 'Berlin', 'DE', 52.5597, 13.2877, 'Europe/Berlin'
WHERE EXISTS (SELECT FROM airport)
ON CONFLICT DO NOTHING;
