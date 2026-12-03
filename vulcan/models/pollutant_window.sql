MODEL (
  name aqi.pollutant_window,
  kind FULL,
  grains [station_key, pollutant, hour_utc],
  owner 'akshaychametmdcio',
  tags ('intermediate', 'aqi'),
  description 'Per station x pollutant x hour: CPCB averaging window (trailing 24 h for PM2.5, PM10, NO2, SO2, NH3; trailing 8 h for CO and OZONE) over the hourly snapshots collected so far, and the CPCB sub-index of that average (0-500, linear between CPCB breakpoints).',
  columns (
    station_key TEXT,
    state TEXT,
    city TEXT,
    station TEXT,
    pollutant TEXT,
    hour_utc TIMESTAMP,
    avg_value DOUBLE PRECISION,
    window_avg DOUBLE PRECISION,
    window_hours INTEGER,
    window_complete INTEGER,
    sub_index DOUBLE PRECISION,
    last_update_utc TIMESTAMP
  ),
  column_descriptions (
    avg_value = 'Hourly average of this hour',
    window_avg = 'Average of the hourly values inside the trailing window (24 h or 8 h) that exist in the data',
    window_hours = 'Number of hourly values that went into window_avg',
    window_complete = '1 if the window holds the CPCB minimum (16 of 24 h, 6 of 8 h), else 0 (provisional)',
    sub_index = 'CPCB sub-index of window_avg (0-500), null when the pollutant has no CPCB breakpoints or the value is negative, and always null for CO (excluded from the AQI until the feed''s CO unit is confirmed)'
  ),
  assertions (
    not_null(columns := (station_key, pollutant, hour_utc)),
    unique_combination_of_columns(columns := (station_key, pollutant, hour_utc))
  )
);

WITH win AS (
  SELECT
    station_key, state, city, station, pollutant, hour_utc, avg_value, last_update_utc,
    CASE WHEN pollutant IN ('CO', 'OZONE') THEN 8 ELSE 24 END AS window_size,
    AVG(avg_value) OVER w24 AS avg24,
    COUNT(avg_value) OVER w24 AS n24,
    AVG(avg_value) OVER w8 AS avg8,
    COUNT(avg_value) OVER w8 AS n8
  FROM aqi.readings
  WINDOW
    w24 AS (PARTITION BY station_key, pollutant ORDER BY hour_utc RANGE BETWEEN INTERVAL '23 hours' PRECEDING AND CURRENT ROW),
    w8 AS (PARTITION BY station_key, pollutant ORDER BY hour_utc RANGE BETWEEN INTERVAL '7 hours' PRECEDING AND CURRENT ROW)
), picked AS (
  SELECT
    station_key, state, city, station, pollutant, hour_utc, avg_value, last_update_utc,
    CASE WHEN window_size = 8 THEN avg8 ELSE avg24 END AS window_avg,
    CASE WHEN window_size = 8 THEN n8 ELSE n24 END AS window_hours,
    CASE WHEN window_size = 8 THEN (CASE WHEN n8 >= 6 THEN 1 ELSE 0 END) ELSE (CASE WHEN n24 >= 16 THEN 1 ELSE 0 END) END AS window_complete
  FROM win
), bands AS (
  -- CPCB NAQI breakpoints: concentration bounds (bp_lo, bp_hi) mapped to index bounds (i_lo, i_hi).
  -- The last band ends where the index reaches 500: its width repeats the band before it.
  SELECT * FROM (VALUES
    ('PM2.5',  0.0,   30.0,   0,  50), ('PM2.5',  30.0,   60.0,  50, 100), ('PM2.5',  60.0,   90.0, 100, 200),
    ('PM2.5', 90.0,  120.0, 200, 300), ('PM2.5', 120.0,  250.0, 300, 400), ('PM2.5', 250.0,  380.0, 400, 500),
    ('PM10',   0.0,   50.0,   0,  50), ('PM10',   50.0,  100.0,  50, 100), ('PM10',  100.0,  250.0, 100, 200),
    ('PM10', 250.0,  350.0, 200, 300), ('PM10',  350.0,  430.0, 300, 400), ('PM10',  430.0,  510.0, 400, 500),
    ('NO2',    0.0,   40.0,   0,  50), ('NO2',    40.0,   80.0,  50, 100), ('NO2',    80.0,  180.0, 100, 200),
    ('NO2',  180.0,  280.0, 200, 300), ('NO2',   280.0,  400.0, 300, 400), ('NO2',   400.0,  520.0, 400, 500),
    ('SO2',    0.0,   40.0,   0,  50), ('SO2',    40.0,   80.0,  50, 100), ('SO2',    80.0,  380.0, 100, 200),
    ('SO2',  380.0,  800.0, 200, 300), ('SO2',   800.0, 1600.0, 300, 400), ('SO2',  1600.0, 2400.0, 400, 500),
    ('NH3',    0.0,  200.0,   0,  50), ('NH3',   200.0,  400.0,  50, 100), ('NH3',   400.0,  800.0, 100, 200),
    ('NH3',  800.0, 1200.0, 200, 300), ('NH3',  1200.0, 1800.0, 300, 400), ('NH3',  1800.0, 2400.0, 400, 500),
    ('CO',     0.0,    1.0,   0,  50), ('CO',      1.0,    2.0,  50, 100), ('CO',      2.0,   10.0, 100, 200),
    ('CO',    10.0,   17.0, 200, 300), ('CO',     17.0,   34.0, 300, 400), ('CO',     34.0,   51.0, 400, 500),
    ('OZONE',  0.0,   50.0,   0,  50), ('OZONE',  50.0,  100.0,  50, 100), ('OZONE', 100.0,  168.0, 100, 200),
    ('OZONE',168.0,  208.0, 200, 300), ('OZONE', 208.0,  748.0, 300, 400), ('OZONE', 748.0, 1288.0, 400, 500)
  ) AS t(b_pollutant, bp_lo, bp_hi, i_lo, i_hi)
)
SELECT
  p.station_key, p.state, p.city, p.station, p.pollutant, p.hour_utc, p.avg_value,
  p.window_avg,
  CAST(p.window_hours AS INTEGER) AS window_hours,
  CAST(p.window_complete AS INTEGER) AS window_complete,
  -- CO is left out of the AQI on purpose (owner's decision 2026-12-03): the feed's CO values (avg ~50, max ~181) do not
  -- fit CPCB's mg/m3 breakpoints, so a sub-index would be 500 almost everywhere. Its concentration stays in the data.
  -- Remove the first WHEN once the feed's CO unit is confirmed.
  CASE WHEN p.pollutant = 'CO' THEN NULL
       WHEN b.b_pollutant IS NULL THEN NULL
       ELSE LEAST(500.0, b.i_lo + (b.i_hi - b.i_lo) * (p.window_avg - b.bp_lo) / (b.bp_hi - b.bp_lo)) END AS sub_index,
  p.last_update_utc
FROM picked AS p
LEFT JOIN bands AS b
  ON b.b_pollutant = p.pollutant
 AND p.window_avg >= b.bp_lo
 AND (p.window_avg < b.bp_hi OR (b.i_hi = 500 AND p.window_avg >= b.bp_hi))
