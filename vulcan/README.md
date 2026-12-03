# india-aqi (Vulcan data product)

Hourly CPCB air quality index (AQI) per station, built on `india_aqi.aqi_raw` (written by the Nilus pipeline in
`../deploy/nilus-aqi.yaml`) in the Postgres Depot `demodb`. Engine: postgres. Refresh: workflow at minute 35 UTC every
hour (the pipeline pulls at minute 15). Source: CPCB via data.gov.in, Government Open Data License - India.

## Models (schema `aqi`)

| Model | Kind | What it is |
| --- | --- | --- |
| `stg_readings` | FULL | Typed rows: "NA" becomes null, `last_update` IST minus 5:30 becomes UTC, lat/lon become double. Deduplicated on station x pollutant x last_update, keeping the first `ingested_at`. |
| `readings` | FULL, fact | One row per station x pollutant x UTC hour: min, max, average. Rows without an average are left out. |
| `pollutant_window` | FULL, intermediate | Trailing 24 h (PM2.5, PM10, NO2, SO2, NH3) or 8 h (CO, OZONE) average and the CPCB sub-index. |
| `station_aqi` | FULL, fact | One row per station x hour: AQI, category, main pollutant, hourly value per pollutant. |
| `stations` | FULL, dimension | One row per station with coordinates. |
| `station_current` | FULL, fact | Latest valid AQI per station (what "current" means). |

Semantic models (`models/semantics/`): `station_current`, `station_aqi`, `readings`. The exact names the website uses
are listed in `../website/app/names.py`.

## Assumptions (read before trusting a number)

- **Station identity** is `state | city | station` (`station_key`). The deduplication key is therefore station_key x
  pollutant x last_update, a little finer than "station x pollutant x last_update", because station names can repeat across cities.
- **Not a true 24 h average yet.** CPCB uses 24 h averages (PM2.5, PM10, NO2, SO2, NH3) and 8 h maximum running averages
  (CO, OZONE, here simplified to the trailing 8 h average). The feed is a snapshot of hourly values, so the product averages the
  hourly values it has collected inside the trailing window. CPCB asks for at least 16 of 24 (6 of 8) hours; when fewer exist
  the value is still used (so the site shows something from the first hour) and `is_provisional = 1`. During the first day after
  the pipeline starts, every AQI is provisional and close to the current hourly value.
- **Sub-index** is linear between CPCB breakpoints (PM2.5 30/60/90/120/250, PM10 50/100/250/350/430, NO2 40/80/180/280/400,
  SO2 40/80/380/800/1600, NH3 200/400/800/1200/1800, CO 1/2/10/17/34, OZONE 50/100/168/208/748, index 50/100/200/300/400/500).
  The "Severe" band has no upper bound in the CPCB table; here it ends where the index reaches 500 (its width equals the
  band before it) and is capped at 500. Concentration bands are treated as continuous (no gap between 30 and 31).
- **AQI** is the highest sub-index, rounded; it is null unless at least 3 pollutants have a sub-index and one is PM2.5 or PM10.
  Pb is not in the feed. Categories: Good 0-50, Satisfactory 51-100, Moderate 101-200, Poor 201-300, Very Poor 301-400, Severe 401-500.
- **Hours are UTC.** Several snapshots of one station inside one hour are merged (average of averages, min of min, max of max).
- **Current** = a station's latest hour with a valid AQI, if within 6 h of the newest hour in the data; others are treated as offline.
- Units: ug/m3, CO as published.
- **CO is not part of the AQI (decision 2026-12-03).** The feed's CO values average ~50 and reach ~181, which does not fit CPCB's mg/m3
  breakpoints (a sub-index would be 500 almost everywhere, e.g. PM2.5 117 but AQI 500). CO concentrations stay in `readings` and
  the station models; `pollutant_window.sub_index` is null for CO. Re-add it once the feed's CO unit is confirmed.
- Quality checks (`dq/`): station and pollutant not null; min/avg/max between 0 and 1000; station coordinates inside
  India's bounding box (lat 6-37.5, lon 68-97.5); newest `last_update` less than 3 h old.
- The source table must exist before the first run. Empty is fine; missing makes `vulcan plan` fail until the Nilus pipeline has written it.

## Semantic layer

Measures: `station_current.current_aqi`, `worst_aqi`, `avg_pm25`, `avg_pm10`, `station_count`, `poor_or_worse_stations`;
`station_aqi.avg_aqi`, `max_aqi`, `station_hours`; `readings.avg_reading`, `max_reading`, `min_reading`.
Dimensions: state, city, station, station_key, category, main_pollutant, hour_utc (granularities hour, day), pollutant (readings).

## Deploy (not done yet)

1. Push this repo (public) to GitHub; `config.yaml` `deployment.repo.base_dir` is `india-aqi-nilus/vulcan`.
2. `india-aqi-deploy.yaml` was produced offline by `vulcan create_deploy_yaml` (it is ignored by Vulcan itself).
3. `dapp apply -f vulcan/india-aqi-deploy.yaml --dry-run`, then without `--dry-run`; watch `dapp logs india-aqi --kind vulcan --since 1h`.

## Local check

Use a copy of this folder with a duckdb gateway instead of the depot (dialect stays postgres), load a small fake `india_aqi.aqi_raw`,
then `vulcan plan --auto-apply`, `vulcan audit`, `vulcan lint`.
