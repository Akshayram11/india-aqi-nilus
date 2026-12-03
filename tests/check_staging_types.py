"""Run models/stg_readings.sql on text, typed and mixed versions of aqi_raw (duckdb) and compare.

  /opt/vulcan/bin/python tests/check_staging_types.py [path/to/older/stg_readings.sql]

Why: Nilus/dlt decides the Postgres column types (it made ingested_at a timestamptz), and a model that only
works on all-text columns fails in production. Every variant must give the same staging rows. An optional
older model file must FAIL on the typed variant (a guard that this test can catch the bug).
"""
import re
import sys
from datetime import datetime, timedelta, timezone

import duckdb
import sqlglot

MODEL = sys.argv[0].rsplit("/tests/", 1)[0] + "/vulcan/models/stg_readings.sql" if "/tests/" in sys.argv[0] else "vulcan/models/stg_readings.sql"
IST = timezone(timedelta(hours=5, minutes=30))


def body(path):
    sql = open(path).read()
    return sql[sql.index(");", sql.index("MODEL (")) + 2:]


def to_duck(pg_sql):
    return sqlglot.transpile(pg_sql, read="postgres", write="duckdb")[0]


def raw_rows():
    """(state, city, station, lat, lon, pollutant, min, max, avg, last_update_ist, ingested_at_utc) as the API gives them."""
    t0 = datetime(2026, 12, 3, 10, 0, 0)          # IST wall clock
    ing = datetime(2026, 12, 3, 5, 15, 0, tzinfo=timezone.utc)
    rows = []
    for i, (state, city, lat, lon) in enumerate([("Delhi", "Delhi", "28.6", "77.2"), ("Bihar", "Patna", "25.6", "85.1"),
                                                 ("Kerala", "Kochi", "NA", "NA"), ("Assam", "Guwahati", "26.14", "91.74")]):
        for pol, avg in [("PM2.5", "61.5"), ("PM10", "NA"), ("NO2", "12"), ("CO", "0.7")]:
            for h in range(3):
                lu = (t0 - timedelta(hours=h)).strftime("%d-%m-%Y %H:%M:%S")
                rows.append((state, city, f"Stn{i}", lat, lon, pol, "NA" if avg == "NA" else "5", "90", avg, lu, ing + timedelta(hours=h)))
                if h == 0:   # the same reading pulled again an hour later: the first ingested_at must win
                    rows.append((state, city, f"Stn{i}", lat, lon, pol, "NA" if avg == "NA" else "5", "90", avg, lu, ing + timedelta(hours=1)))
    rows.append(("Delhi", "Delhi", "  ", "28.6", "77.2", "PM2.5", "1", "2", "3", t0.strftime("%d-%m-%Y %H:%M:%S"), ing))      # blank station: dropped
    rows.append(("Delhi", "Delhi", "StnBad", "28.6", "77.2", "PM2.5", "1", "2", "3", "not a date", ing))                       # bad date: dropped
    return rows


def na(v):
    return None if v == "NA" else float(v)


def build(con, variant):
    con.sql("drop schema if exists india_aqi cascade")
    con.sql("create schema india_aqi")
    rows = raw_rows()
    if variant == "text":
        con.sql("""create table india_aqi.aqi_raw (state varchar, city varchar, station varchar, latitude varchar, longitude varchar,
                   pollutant_id varchar, min_value varchar, max_value varchar, avg_value varchar, last_update varchar, ingested_at varchar)""")
        data = [r[:10] + (r[10].strftime("%Y-%m-%dT%H:%M:%SZ"),) for r in rows]
    elif variant == "typed":
        con.sql("""create table india_aqi.aqi_raw (state varchar, city varchar, station varchar, latitude double, longitude double,
                   pollutant_id varchar, min_value double, max_value double, avg_value double, last_update timestamptz, ingested_at timestamptz)""")
        data = []
        for r in rows:
            try:
                lu = datetime.strptime(r[9], "%d-%m-%Y %H:%M:%S").replace(tzinfo=IST).astimezone(timezone.utc)   # the instant
            except ValueError:
                lu = None   # a typed column cannot hold "not a date": it would be NULL
            data.append((r[0], r[1], r[2], na(r[3]), na(r[4]), r[5], na(r[6]), na(r[7]), na(r[8]), lu, r[10]))
    else:  # mixed: text columns except ingested_at timestamptz and numbers as double
        con.sql("""create table india_aqi.aqi_raw (state varchar, city varchar, station varchar, latitude varchar, longitude varchar,
                   pollutant_id varchar, min_value double, max_value double, avg_value double, last_update varchar, ingested_at timestamptz)""")
        data = [r[:6] + (na(r[6]), na(r[7]), na(r[8]), r[9], r[10]) for r in rows]
    con.executemany(f"insert into india_aqi.aqi_raw values ({','.join('?' * 11)})", data)


def run(sql_path, variant):
    con = duckdb.connect()
    con.sql("set timezone = 'Asia/Kolkata'")   # a non-UTC session must not change the result
    build(con, variant)
    return con.sql(to_duck(body(sql_path)) + " ORDER BY station_key, pollutant, last_update_utc").fetchall()


ok = True
results = {v: run(MODEL, v) for v in ("text", "typed", "mixed")}
base = results["text"]
print(f"text variant: {len(base)} staging rows")
for v in ("typed", "mixed"):
    same = results[v] == base
    ok &= same
    print(f"{v} variant: {len(results[v])} rows, identical to text: {same}")

# spot checks on the text variant
first = next(r for r in base if r[3] == "Stn0" and r[6] == "PM2.5" and r[10] == datetime(2026, 12, 3, 4, 30))
checks = {
    "IST 10:00 becomes 04:30 UTC": first[10] == datetime(2026, 12, 3, 4, 30),
    "duplicate keeps the first ingested_at (05:15)": first[11] == datetime(2026, 12, 3, 5, 15),
    "NA becomes null": next(r for r in base if r[3] == "Stn0" and r[6] == "PM10")[9] is None,
    "NA coordinates become null": next(r for r in base if r[3] == "Stn2")[4] is None,
    "no duplicate keys": len({(r[0], r[6], r[10]) for r in base}) == len(base),
    "blank station and bad date dropped": not any(r[3] in ("", "  ", "StnBad") for r in base),
    "expected row count (4 stations x 4 pollutants x 3 hours)": len(base) == 48,
}
for name, good in checks.items():
    ok &= good
    print(("ok   " if good else "FAIL ") + name)

if len(sys.argv) > 1:   # guard: an older model must fail on the typed table
    try:
        run(sys.argv[1], "typed")
        print("FAIL guard: the older model also works on the typed table, so this test would not catch the bug")
        ok = False
    except Exception as e:
        print("ok   guard: the older model fails on the typed table:", str(e).splitlines()[0][:110])
sys.exit(0 if ok else 1)
