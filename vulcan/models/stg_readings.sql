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
  -- Every raw column goes through CAST(.. AS TEXT) first: Nilus/dlt may store a column as text, a number or a
  -- timestamp, and TRIM / regex tests only exist for text. "NA" and real numbers both end up as DOUBLE or NULL.
  SELECT
    NULLIF(TRIM(CAST(state AS TEXT)), '') AS state,
    NULLIF(TRIM(CAST(city AS TEXT)), '') AS city,
    NULLIF(TRIM(CAST(station AS TEXT)), '') AS station,
    CASE WHEN TRIM(CAST(latitude AS TEXT)) ~ '^-?[0-9]+(\.[0-9]+)?([eE][-+]?[0-9]+)?$'
      THEN CAST(TRIM(CAST(latitude AS TEXT)) AS DOUBLE PRECISION) END AS latitude,
    CASE WHEN TRIM(CAST(longitude AS TEXT)) ~ '^-?[0-9]+(\.[0-9]+)?([eE][-+]?[0-9]+)?$'
      THEN CAST(TRIM(CAST(longitude AS TEXT)) AS DOUBLE PRECISION) END AS longitude,
    UPPER(NULLIF(TRIM(CAST(pollutant_id AS TEXT)), '')) AS pollutant,
    CASE WHEN TRIM(CAST(min_value AS TEXT)) ~ '^-?[0-9]+(\.[0-9]+)?([eE][-+]?[0-9]+)?$'
      THEN CAST(TRIM(CAST(min_value AS TEXT)) AS DOUBLE PRECISION) END AS min_value,
    CASE WHEN TRIM(CAST(max_value AS TEXT)) ~ '^-?[0-9]+(\.[0-9]+)?([eE][-+]?[0-9]+)?$'
      THEN CAST(TRIM(CAST(max_value AS TEXT)) AS DOUBLE PRECISION) END AS max_value,
    CASE WHEN TRIM(CAST(avg_value AS TEXT)) ~ '^-?[0-9]+(\.[0-9]+)?([eE][-+]?[0-9]+)?$'
      THEN CAST(TRIM(CAST(avg_value AS TEXT)) AS DOUBLE PRECISION) END AS avg_value,
    CASE
      -- the source's own text, 'DD-MM-YYYY HH:MM:SS' in IST: build a timestamp, then minus 5h30m = UTC
      WHEN TRIM(CAST(last_update AS TEXT)) ~ '^[0-9]{2}-[0-9]{2}-[0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2}$'
        THEN CAST(SUBSTRING(TRIM(CAST(last_update AS TEXT)), 7, 4) || '-' || SUBSTRING(TRIM(CAST(last_update AS TEXT)), 4, 2)
                  || '-' || SUBSTRING(TRIM(CAST(last_update AS TEXT)), 1, 2) || ' '
                  || SUBSTRING(TRIM(CAST(last_update AS TEXT)), 12, 8) AS TIMESTAMP) - INTERVAL '330 minutes'
      -- a real timestamp (the column was typed): it already is an instant, so take its UTC wall clock
      WHEN TRIM(CAST(last_update AS TEXT)) ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}[ T][0-9]{2}:[0-9]{2}:[0-9]{2}'
        THEN CAST(CAST(last_update AS TEXT) AS TIMESTAMPTZ) AT TIME ZONE 'UTC'
    END AS last_update_utc,
    -- Nilus/dlt stores ingested_at as timestamptz in Postgres (it parses the ISO text). Going through text
    -- accepts both that and plain ISO text, and AT TIME ZONE 'UTC' gives the UTC wall-clock timestamp.
    CAST(CAST(ingested_at AS TEXT) AS TIMESTAMPTZ) AT TIME ZONE 'UTC' AS ingested_at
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
