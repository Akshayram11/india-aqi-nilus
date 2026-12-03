MODEL (
  name aqi.station_aqi,
  kind FULL,
  grains [station_key, hour_utc],
  owner 'akshaychametmdcio',
  tags ('fact', 'aqi'),
  description 'One row per station x UTC hour: CPCB AQI = highest pollutant sub-index, its category and main pollutant. Needs at least 3 pollutants with a sub-index including PM2.5 or PM10, otherwise the AQI is null. Also holds that hour''s concentration per pollutant.',
  columns (
    station_key TEXT,
    state TEXT,
    city TEXT,
    station TEXT,
    hour_utc TIMESTAMP,
    aqi INTEGER,
    category TEXT,
    main_pollutant TEXT,
    pollutants_used INTEGER,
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
  column_descriptions (
    aqi = 'CPCB AQI 0-500; null when fewer than 3 pollutants or neither PM2.5 nor PM10 is available',
    category = 'Good (0-50), Satisfactory (51-100), Moderate (101-200), Poor (201-300), Very Poor (301-400), Severe (401-500)',
    main_pollutant = 'Pollutant with the highest sub-index (the one that sets the AQI)',
    pollutants_used = 'Number of pollutants with a sub-index in this hour',
    is_provisional = '1 if any pollutant window had fewer hours than CPCB asks for (16 of 24 h, 6 of 8 h)',
    is_poor_or_worse = '1 if aqi > 200 (Poor, Very Poor or Severe)',
    pm25 = 'Hourly average PM2.5 (ug/m3)',
    pm10 = 'Hourly average PM10 (ug/m3)',
    last_update_utc = 'Latest source timestamp inside the hour (UTC)'
  ),
  assertions (
    not_null(columns := (station_key, hour_utc)),
    unique_combination_of_columns(columns := (station_key, hour_utc))
  )
);

WITH ranked AS (
  SELECT
    *,
    ROW_NUMBER() OVER (PARTITION BY station_key, hour_utc ORDER BY sub_index DESC NULLS LAST, pollutant) AS rn
  FROM aqi.pollutant_window
), agg AS (
  SELECT
    station_key,
    MAX(state) AS state,
    MAX(city) AS city,
    MAX(station) AS station,
    hour_utc,
    COUNT(sub_index) AS pollutants_used,
    COUNT(CASE WHEN pollutant IN ('PM2.5', 'PM10') AND sub_index IS NOT NULL THEN 1 END) AS pm_used,
    MAX(sub_index) AS max_sub_index,
    MAX(CASE WHEN rn = 1 AND sub_index IS NOT NULL THEN pollutant END) AS main_pollutant,
    MAX(CASE WHEN sub_index IS NOT NULL AND window_complete = 0 THEN 1 ELSE 0 END) AS is_provisional,
    MAX(CASE WHEN pollutant = 'PM2.5' THEN avg_value END) AS pm25,
    MAX(CASE WHEN pollutant = 'PM10' THEN avg_value END) AS pm10,
    MAX(CASE WHEN pollutant = 'NO2' THEN avg_value END) AS no2,
    MAX(CASE WHEN pollutant = 'SO2' THEN avg_value END) AS so2,
    MAX(CASE WHEN pollutant = 'CO' THEN avg_value END) AS co,
    MAX(CASE WHEN pollutant = 'OZONE' THEN avg_value END) AS ozone,
    MAX(CASE WHEN pollutant = 'NH3' THEN avg_value END) AS nh3,
    MAX(last_update_utc) AS last_update_utc
  FROM ranked
  GROUP BY station_key, hour_utc
), scored AS (
  SELECT
    *,
    CASE WHEN pollutants_used >= 3 AND pm_used >= 1 THEN CAST(ROUND(max_sub_index) AS INTEGER) END AS aqi
  FROM agg
)
SELECT
  station_key, state, city, station, hour_utc,
  aqi,
  CASE
    WHEN aqi IS NULL THEN NULL
    WHEN aqi <= 50 THEN 'Good'
    WHEN aqi <= 100 THEN 'Satisfactory'
    WHEN aqi <= 200 THEN 'Moderate'
    WHEN aqi <= 300 THEN 'Poor'
    WHEN aqi <= 400 THEN 'Very Poor'
    ELSE 'Severe'
  END AS category,
  CASE WHEN aqi IS NULL THEN NULL ELSE main_pollutant END AS main_pollutant,
  CAST(pollutants_used AS INTEGER) AS pollutants_used,
  CAST(is_provisional AS INTEGER) AS is_provisional,
  CASE WHEN aqi > 200 THEN 1 ELSE 0 END AS is_poor_or_worse,
  pm25, pm10, no2, so2, co, ozone, nh3,
  last_update_utc
FROM scored
