MODEL (
  name aqi.stations,
  kind FULL,
  grains [station_key],
  owner 'akshaychametmdcio',
  tags ('dimension', 'stations', 'aqi'),
  description 'One row per CPCB monitoring station with its place and coordinates (latest non-null coordinates seen).',
  columns (
    station_key TEXT,
    station TEXT,
    city TEXT,
    state TEXT,
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION
  ),
  assertions (
    not_null(columns := (station_key)),
    unique_values(columns := (station_key))
  )
);

WITH ranked AS (
  SELECT
    station_key, station, city, state, latitude, longitude,
    ROW_NUMBER() OVER (
      PARTITION BY station_key
      ORDER BY (CASE WHEN latitude IS NOT NULL AND longitude IS NOT NULL THEN 0 ELSE 1 END), last_update_utc DESC
    ) AS rn
  FROM aqi.stg_readings
)
SELECT station_key, station, city, state, latitude, longitude
FROM ranked
WHERE rn = 1
