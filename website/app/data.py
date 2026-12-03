"""Queries against the india-aqi data product (vulcan_query_submit / vulcan_query_result only), cached 5 minutes."""
import json
import threading
import time
from datetime import datetime, timedelta, timezone

import names as N
from mcp_client import McpClient, McpError

TTL = 300
POLL_WAIT = [1, 2] + [3] * 18        # seconds between polls: at most 20 polls
PAGE = 20                            # vulcan_query_result returns 20 rows per call
MAX_ROWS = 2000

_client: McpClient | None = None
_cache: dict[str, tuple[float, list]] = {}
_locks: dict[str, threading.Lock] = {}
_guard = threading.Lock()


class DataUnavailable(Exception):
    """Carries a message that is safe to show to a visitor."""


def client() -> McpClient:
    global _client
    if _client is None:
        try:
            _client = McpClient(tool=N.MCP_TOOL)
        except McpError as e:
            raise DataUnavailable(str(e))
    return _client


def _friendly(msg: str) -> str:
    low = msg.lower()
    if any(w in low for w in ("not found", "does not exist", "no such", "relation", "404", "unavailable", "not ready")):
        return ("The air quality data product is refreshing or has not finished its first load yet. "
                "Please try again in a few minutes.")
    return f"The air quality query failed: {msg[:300]}"


def _query(user: str, measures: list, dimensions: list, order: dict | None, filters: list | None, limit: int):
    c = client()
    args = {"dp_name": N.DP_NAME, "tenant": c.tenant, "measures": measures, "dimensions": dimensions, "limit": limit}
    if order:
        args["order"] = order
    if filters:
        args["filters"] = filters
    sub = c.call("vulcan_query_submit", args, user)
    sid = sub.get("statement_id") if isinstance(sub, dict) else None
    if not sid:
        raise DataUnavailable(_friendly(str(sub)[:300]))
    base = {"statement_id": sid, "dp_name": N.DP_NAME, "tenant": c.tenant}
    rows: list = []
    offset = 0
    for wait in [0] + POLL_WAIT:
        time.sleep(wait)
        res = c.call("vulcan_query_result", {**base, "offset": 0}, user)
        status = str(res.get("status", "")).upper() if isinstance(res, dict) else ""
        if status == "SUCCESS":
            break
        if status in ("FAILED", "CANCELLED"):
            raise DataUnavailable(_friendly(str(res.get("message") or res.get("error") or status)))
    else:
        raise DataUnavailable("The air quality query is taking too long. Please try again in a minute.")
    rows.extend(res.get("results") or [])
    offset = len(rows)
    while res.get("has_more") and offset < MAX_ROWS:
        res = c.call("vulcan_query_result", {**base, "offset": offset}, user)
        got = res.get("results") or []
        if not got:
            break
        rows.extend(got)
        offset += len(got)
    return rows


def query(measures: list, dimensions: list | None = None, order: dict | None = None,
          filters: list | None = None, limit: int = 1000, user: str = "anonymous"):
    """Cached query. Returns (rows, fetched_at_epoch, stale_message_or_None)."""
    key = json.dumps([measures, dimensions, order, filters, limit], sort_keys=True)
    with _guard:
        lock = _locks.setdefault(key, threading.Lock())
    with lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < TTL:
            return hit[1], hit[0], None
        try:
            rows = _query(user, measures, dimensions or [], order, filters, limit)
        except (McpError, DataUnavailable) as e:
            msg = e.args[0] if isinstance(e, DataUnavailable) else _friendly(str(e))
            if hit:   # keep showing the last good answer, say it is old
                return hit[1], hit[0], msg
            raise DataUnavailable(msg)
        except Exception as e:  # network, parsing: never show a stack trace
            if hit:
                return hit[1], hit[0], "Showing older data: the last refresh failed."
            raise DataUnavailable(f"The air quality data could not be read ({e.__class__.__name__}).")
        _cache[key] = (time.time(), rows)
        return rows, time.time(), None


def num(v):
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def parse_ts(v):
    if not v:
        return None
    s = str(v).replace("Z", "+00:00").replace(" ", "T")
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


IST = timezone(timedelta(hours=5, minutes=30))


def fmt_time(d: datetime | None) -> str:
    if not d:
        return "unknown"
    return f"{d.astimezone(IST):%d %b %Y %H:%M} IST ({d.astimezone(timezone.utc):%H:%M} UTC)"


def category_of(aqi):
    if aqi is None:
        return None
    for name, upper, _ in N.CATEGORIES:
        if aqi <= upper:
            return name
    return N.CATEGORIES[-1][0]


# ---- the questions the pages ask --------------------------------------------------------------

def refreshed_at(user="anonymous"):
    rows, fetched, stale = query([], [N.D_LAST_UPDATE], order={N.D_LAST_UPDATE: "desc"}, limit=1, user=user)
    return (parse_ts(rows[0].get(N.D_LAST_UPDATE)) if rows else None), stale


def overview(user="anonymous"):
    rows, _, stale = query([N.M_CURRENT_AQI, N.M_WORST_AQI, N.M_STATION_COUNT, N.M_POOR_STATIONS,
                            N.M_AVG_PM25, N.M_AVG_PM10], [], limit=1, user=user)
    r = rows[0] if rows else {}
    return {k: num(r.get(k)) for k in (N.M_CURRENT_AQI, N.M_WORST_AQI, N.M_STATION_COUNT, N.M_POOR_STATIONS,
                                       N.M_AVG_PM25, N.M_AVG_PM10)}, stale


def category_counts(user="anonymous"):
    rows, _, stale = query([N.M_STATION_COUNT], [N.D_CATEGORY], limit=20, user=user)
    counts = {r.get(N.D_CATEGORY): int(num(r.get(N.M_STATION_COUNT)) or 0) for r in rows}
    return [(name, counts.get(name, 0), colour) for name, _, colour in N.CATEGORIES], stale


def stations(user="anonymous"):
    """One dict per station (current AQI), for the map and the station picker."""
    rows, _, stale = query(
        [N.M_CURRENT_AQI, N.M_AVG_PM25, N.M_AVG_PM10],
        [N.D_STATION_KEY, N.D_STATION, N.D_CITY, N.D_STATE, N.D_LAT, N.D_LON, N.D_CATEGORY, N.D_MAIN_POLLUTANT,
         N.D_PROVISIONAL],
        order={N.M_CURRENT_AQI: "desc"}, limit=0, user=user)
    out = []
    for r in rows:
        aqi = num(r.get(N.M_CURRENT_AQI))
        out.append({
            "key": r.get(N.D_STATION_KEY), "station": r.get(N.D_STATION), "city": r.get(N.D_CITY),
            "state": r.get(N.D_STATE), "lat": num(r.get(N.D_LAT)), "lon": num(r.get(N.D_LON)),
            "aqi": None if aqi is None else round(aqi), "category": r.get(N.D_CATEGORY) or category_of(aqi),
            "main": r.get(N.D_MAIN_POLLUTANT), "pm25": num(r.get(N.M_AVG_PM25)), "pm10": num(r.get(N.M_AVG_PM10)),
            "provisional": str(r.get(N.D_PROVISIONAL)) in ("1", "1.0", "True", "true"),
        })
    return out, stale


def ranking(level: str, limit: int, user="anonymous"):
    dims = [N.D_STATE] if level == "state" else [N.D_CITY, N.D_STATE]
    rows, _, stale = query(
        [N.M_CURRENT_AQI, N.M_STATION_COUNT, N.M_POOR_STATIONS, N.M_WORST_AQI], dims,
        order={N.M_CURRENT_AQI: "desc"}, limit=limit, user=user)
    out = []
    for r in rows:
        aqi = num(r.get(N.M_CURRENT_AQI))
        if aqi is None:
            continue
        out.append({"state": r.get(N.D_STATE), "city": r.get(N.D_CITY) if level == "city" else None,
                    "aqi": round(aqi), "category": category_of(aqi),
                    "stations": int(num(r.get(N.M_STATION_COUNT)) or 0),
                    "poor": int(num(r.get(N.M_POOR_STATIONS)) or 0), "worst": round(num(r.get(N.M_WORST_AQI)) or 0)})
    out.sort(key=lambda x: -x["aqi"])
    return out, stale


def station_history(key: str, user="anonymous"):
    """Last 24 hourly AQI values and the last 24 h of every pollutant for one station (oldest first)."""
    aqi_rows, _, stale1 = query([N.M_HIST_AQI], [N.H_HOUR], order={N.H_HOUR: "desc"}, limit=24,
                                filters=[{"member": N.H_STATION_KEY, "operator": "equals", "values": [key]}], user=user)
    pol_rows, _, stale2 = query([N.M_READING], [N.R_POLLUTANT, N.R_HOUR], order={N.R_HOUR: "desc"},
                                limit=24 * len(N.POLLUTANTS),
                                filters=[{"member": N.R_STATION_KEY, "operator": "equals", "values": [key]}], user=user)
    aqi = sorted(((parse_ts(r.get(N.H_HOUR)), num(r.get(N.M_HIST_AQI))) for r in aqi_rows), key=lambda x: x[0] or 0)
    aqi = [(t, v) for t, v in aqi if t]
    newest = aqi[-1][0] if aqi else None
    pols: dict[str, list] = {}
    for r in pol_rows:
        t, v = parse_ts(r.get(N.R_HOUR)), num(r.get(N.M_READING))
        if t and v is not None and (newest is None or t > newest - timedelta(hours=24)):
            pols.setdefault(r.get(N.R_POLLUTANT), []).append((t, v))
    for k in pols:
        pols[k].sort()
    return aqi, pols, stale1 or stale2
