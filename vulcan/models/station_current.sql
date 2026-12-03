MODEL (
  name aqi.station_current,
  kind FULL,
  grains [station_key],
  owner 'akshaychametmdcio',
  tags ('fact', 'current', 'aqi'),
  description 'One row per station: its latest hour with a valid AQI, if that hour is within 6 hours of the newest hour in the data (older stations are treated as offline and left out). Carries place, coordinates, category and main pollutant. This is what "current AQI" means.',
  columns (
    station_key TEXT,
    station TEXT,
    city TEXT,
    state TEXT,
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    hour_utc TIMESTAMP,
    aqi INTEGER,
    category TEXT,
    main_pollutant TEXT,
    is_provisional INTEGER,
    is_poor_or_worse INTEGER,
    pm25 DOUBLE PRECISION,
    pm10 DOUBLE PRECISION,
    no2 DOUBLE PRECISION,
    so2 DOUBLE PRECISION,
    co DOUBLE PRECISION,
    ozone DOUBLE PRECISION,
    nh3 DOUBLE PRECISION,
    last_update_utc TIMESTAMP
  ),
  assertions (
    not_null(columns := (station_key, hour_utc, aqi)),
    unique_values(columns := (station_key))
  )
);

WITH latest AS (
  SELECT
    *,
    ROW_NUMBER() OVER (PARTITION BY station_key ORDER BY hour_utc DESC) AS rn,
    MAX(hour_utc) OVER () AS newest_hour
  FROM aqi.station_aqi
  WHERE aqi IS NOT NULL
)
SELECT
  l.station_key, l.station, l.city, l.state, s.latitude, s.longitude,
  l.hour_utc, l.aqi, l.category, l.main_pollutant, l.is_provisional, l.is_poor_or_worse,
  l.pm25, l.pm10, l.no2, l.so2, l.co, l.ozone, l.nh3, l.last_update_utc
FROM latest AS l
LEFT JOIN aqi.stations AS s ON s.station_key = l.station_key
WHERE l.rn = 1
  AND l.hour_utc >= l.newest_hour - INTERVAL '6 hours'
