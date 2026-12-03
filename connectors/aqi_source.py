"""Rows of India's real-time AQI snapshot (CPCB, via data.gov.in) for Nilus.

One row per station x pollutant with the latest values. Every pull is appended;
`ingested_at` (UTC, ISO 8601) is the same for all rows of one run.
Values stay strings as the API sends them ("NA" included): parsing is the data product's job.
"""
import os
import time
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

import nilus
import requests

API_URL = "https://api.data.gov.in/resource/3b01bcb8-0b14-4abf-b6f2-c1bfd384ba69"
PAGE_SIZE = 500
TRIES = 3
TIMEOUT = 20  # seconds per request
# data.gov.in may stall clients that look like scripts: send a browser-like User-Agent.
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/124.0.0.0 Safari/537.36"),
    "Accept": "application/json",
}
FIELDS = ["country", "state", "city", "station", "last_update", "latitude", "longitude",
          "pollutant_id", "min_value", "max_value", "avg_value"]


def log(msg):
    # stdout is what `dapp pipeline logs` shows. Never log the URL or the key.
    print(f"[aqi_source] {msg}", flush=True)


def get_page(session, api_key, offset, limit, api_url=API_URL, sleep=time.sleep, clock=time.monotonic):
    """One page as a dict; 3 tries with back-off, raises if all fail (never returns half a page)."""
    last = None
    for attempt in range(TRIES):
        started = clock()
        try:
            r = session.get(api_url, params={"api-key": api_key, "format": "json",
                                             "offset": offset, "limit": limit},
                            headers=HEADERS, timeout=TIMEOUT)
            log(f"offset={offset} try={attempt + 1}/{TRIES} HTTP {r.status_code} in {clock() - started:.2f}s")
            if r.status_code == 200:
                body = r.json()
                if isinstance(body, dict) and isinstance(body.get("records"), list):
                    return body
                last = "unexpected response shape"
            else:
                last = f"HTTP {r.status_code}"  # never include r.url: it holds the key
        except (requests.RequestException, ValueError) as e:
            last = type(e).__name__
            log(f"offset={offset} try={attempt + 1}/{TRIES} {last} after {clock() - started:.2f}s")
        if attempt < TRIES - 1:
            sleep(2 ** (attempt + 1))
    raise RuntimeError(f"data.gov.in AQI page at offset {offset} failed after {TRIES} tries: {last}")


def iter_rows(api_key, session=None, api_url=API_URL, page_size=PAGE_SIZE, sleep=time.sleep, now=None):
    session = session or requests.Session()
    ingested_at = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    offset, total, seen = 0, None, 0
    while total is None or offset < total:
        body = get_page(session, api_key, offset, page_size, api_url, sleep)
        total = int(body.get("total") or 0)
        records = body["records"]
        if not records:
            break
        for rec in records:
            row = {f: rec.get(f) for f in FIELDS}
            row["ingested_at"] = ingested_at
            seen += 1
            yield row
        offset += len(records)
    if total is not None and seen < total:
        raise RuntimeError(f"data.gov.in AQI returned {seen} of {total} rows")


def resolve_key(uri):
    qs = parse_qs(urlparse(uri).query)
    key = (qs.get("api_key") or [""])[0] or os.environ.get("DATAGOV_API_KEY", "")
    if not key or key.startswith("{"):
        key = os.environ.get("DATAGOV_API_KEY", "")
    if not key:
        raise RuntimeError("DATAGOV_API_KEY is not set (project it from the Secret with spec.use.projection)")
    return key


@nilus.resource(name="aqi_raw", write_disposition="append")
def aqi_raw(api_key):
    yield from iter_rows(api_key)


@nilus.source
def aqi_source(uri, table, **kwargs):
    return aqi_raw(resolve_key(uri))
