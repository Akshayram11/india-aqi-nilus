MODEL (
  name aqi.stg_readings,
  kind FULL,
  grains [station_key, pollutant, last_update_utc],
  owner 'akshaychametmdcio',
  tags ('staging', 'aqi'),
  description 'Typed, de-duplicated station x pollutant readings from india_aqi.aqi_raw. "NA" becomes null, last_update (IST) becomes UTC, duplicates keep the first ingested row.',
  columns (
    station_key TEXT,
    state TEXT,
    city TEXT,
    station TEXT,
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    pollutant TEXT,
    min_value DOUBLE PRECISION,
    max_value DOUBLE PRECISION,
    avg_value DOUBLE PRECISION,
    last_update_utc TIMESTAMP,
    ingested_at TIMESTAMP
  ),
  column_descriptions (
    station_key = 'Station identity: state | city | station',
    last_update_utc = 'Measurement time in UTC (source time is IST = UTC+5:30)',
    ingested_at = 'When the pipeline first stored this reading (UTC)'
  ),
  assertions (
    not_null(columns := (station_key, pollutant, last_update_utc)),
    unique_combination_of_columns(columns := (station_key, pollutant, last_update_utc))
  )
);

WITH typed AS (
  SELECT
    NULLIF(TRIM(state), '') AS state,
    NULLIF(TRIM(city), '') AS city,
    NULLIF(TRIM(station), '') AS station,
    CASE WHEN TRIM(latitude) ~ '^-?[0-9]+(\.[0-9]+)?$' THEN CAST(TRIM(latitude) AS DOUBLE PRECISION) END AS latitude,
    CASE WHEN TRIM(longitude) ~ '^-?[0-9]+(\.[0-9]+)?$' THEN CAST(TRIM(longitude) AS DOUBLE PRECISION) END AS longitude,
    UPPER(NULLIF(TRIM(pollutant_id), '')) AS pollutant,
    CASE WHEN TRIM(min_value) ~ '^-?[0-9]+(\.[0-9]+)?$' THEN CAST(TRIM(min_value) AS DOUBLE PRECISION) END AS min_value,
    CASE WHEN TRIM(max_value) ~ '^-?[0-9]+(\.[0-9]+)?$' THEN CAST(TRIM(max_value) AS DOUBLE PRECISION) END AS max_value,
    CASE WHEN TRIM(avg_value) ~ '^-?[0-9]+(\.[0-9]+)?$' THEN CAST(TRIM(avg_value) AS DOUBLE PRECISION) END AS avg_value,
    -- 'DD-MM-YYYY HH:MM:SS' (IST) -> timestamp, then minus 5h30m = UTC
    CASE WHEN TRIM(last_update) ~ '^[0-9]{2}-[0-9]{2}-[0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2}$'
      THEN CAST(SUBSTRING(TRIM(last_update), 7, 4) || '-' || SUBSTRING(TRIM(last_update), 4, 2) || '-' || SUBSTRING(TRIM(last_update), 1, 2) || ' ' || SUBSTRING(TRIM(last_update), 12, 8) AS TIMESTAMP) - INTERVAL '330 minutes'
    END AS last_update_utc,
    CASE WHEN TRIM(ingested_at) ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}'
      THEN CAST(REPLACE(SUBSTRING(TRIM(ingested_at), 1, 19), 'T', ' ') AS TIMESTAMP)
    END AS ingested_at
  FROM india_aqi.aqi_raw
), keyed AS (
  SELECT
    COALESCE(state, '?') || ' | ' || COALESCE(city, '?') || ' | ' || station AS station_key,
    *
  FROM typed
  WHERE station IS NOT NULL AND pollutant IS NOT NULL AND last_update_utc IS NOT NULL
), ranked AS (
  SELECT
    *,
    ROW_NUMBER() OVER (
      PARTITION BY station_key, pollutant, last_update_utc
      ORDER BY ingested_at ASC NULLS LAST
    ) AS rn
  FROM keyed
)
SELECT
  station_key, state, city, station, latitude, longitude, pollutant,
  min_value, max_value, avg_value, last_update_utc, ingested_at
FROM ranked
WHERE rn = 1
