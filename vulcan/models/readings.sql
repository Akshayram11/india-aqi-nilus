MODEL (
  name aqi.readings,
  kind FULL,
  grains [station_key, pollutant, hour_utc],
  owner 'akshaychametmdcio',
  tags ('fact', 'readings', 'aqi'),
  description 'One row per station x pollutant x UTC hour with min, max and average concentration (ug/m3; CO in mg/m3). Rows without an average are left out.',
  columns (
    station_key TEXT,
    state TEXT,
    city TEXT,
    station TEXT,
    pollutant TEXT,
    hour_utc TIMESTAMP,
    min_value DOUBLE PRECISION,
    max_value DOUBLE PRECISION,
    avg_value DOUBLE PRECISION,
    last_update_utc TIMESTAMP
  ),
  column_descriptions (
    hour_utc = 'UTC hour of the measurement',
    avg_value = 'Average concentration reported by CPCB for that hour',
    last_update_utc = 'Latest source timestamp inside the hour (UTC)'
  ),
  assertions (
    not_null(columns := (station_key, pollutant, hour_utc)),
    unique_combination_of_columns(columns := (station_key, pollutant, hour_utc))
  )
);

SELECT
  station_key,
  MAX(state) AS state,
  MAX(city) AS city,
  MAX(station) AS station,
  pollutant,
  DATE_TRUNC('hour', last_update_utc) AS hour_utc,
  MIN(min_value) AS min_value,
  MAX(max_value) AS max_value,
  AVG(avg_value) AS avg_value,
  MAX(last_update_utc) AS last_update_utc
FROM aqi.stg_readings
WHERE avg_value IS NOT NULL
GROUP BY station_key, pollutant, DATE_TRUNC('hour', last_update_utc)
