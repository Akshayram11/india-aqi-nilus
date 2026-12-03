"""Fake Data Product MCP (Streamable HTTP) for local runs of the website. Not shipped (outside app/).

  python3 dev/stub_mcp.py 8791        # serves /mcp/ai/dataproduct-mcp
  DAPP_TOOLS_URL=http://127.0.0.1:8791/mcp/ai DAPP_LLM_KEY=dummy uvicorn app:app --app-dir app --port 8790
Set STUB_FAIL=1 to make every query fail like a missing table.
"""
import json
import os
import random
import sys
import uuid
from datetime import datetime, timedelta, timezone

import uvicorn
from fastapi import FastAPI, Request, Response

random.seed(7)
NOW = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
CITIES = [("Delhi", "Delhi", 28.6, 77.2, 280), ("Maharashtra", "Mumbai", 19.07, 72.87, 90), ("Maharashtra", "Pune", 18.5, 73.85, 110),
          ("Karnataka", "Bengaluru", 12.97, 77.59, 70), ("Tamil Nadu", "Chennai", 13.08, 80.27, 80), ("West Bengal", "Kolkata", 22.57, 88.36, 170),
          ("Uttar Pradesh", "Lucknow", 26.85, 80.95, 230), ("Bihar", "Patna", 25.6, 85.1, 210), ("Kerala", "Kochi", 9.93, 76.27, 35),
          ("Gujarat", "Ahmedabad", 23.02, 72.57, 140), ("Rajasthan", "Jaipur", 26.9, 75.8, 160), ("Assam", "Guwahati", 26.14, 91.74, 120)]
CATS = [(50, "Good"), (100, "Satisfactory"), (200, "Moderate"), (300, "Poor"), (400, "Very Poor"), (500, "Severe")]
POLS = {"PM2.5": 1, "PM10": 1.7, "NO2": .4, "SO2": .15, "CO": .02, "OZONE": .3, "NH3": .2}
cat = lambda a: next(n for u, n in CATS if a <= u)
STATIONS = []
for st, city, la, lo, base in CITIES:
    for i in range(1, 6):
        STATIONS.append(dict(station_key=f"{st} | {city} | Site {i}", station=f"Site {i}", city=city, state=st,
                             latitude=None if (city == "Patna" and i == 5) else la + random.uniform(-.2, .2),
                             longitude=lo + random.uniform(-.2, .2), base=base * random.uniform(.6, 1.3)))
HIST = {}
for s in STATIONS:
    for h in range(0, 30):
        t = NOW - timedelta(hours=h)
        f = 1 + .25 * random.uniform(-1, 1)
        HIST[(s["station_key"], t)] = {p: round(s["base"] * k * f * random.uniform(.9, 1.1), 1) for p, k in POLS.items()}
for s in STATIONS:
    cur = HIST[(s["station_key"], NOW)]
    s["aqi"] = min(500, round(s["base"] * 1.9 * (1 + (cur["PM2.5"] / max(s["base"], 1) - 1) * .2)))
    s["category"] = cat(s["aqi"])
    s["main_pollutant"] = "PM2.5" if s["aqi"] < 250 else "PM10"
    s["pm25"], s["pm10"] = cur["PM2.5"], cur["PM10"]
    s["is_provisional"] = 1
    s["poor"] = 1 if s["aqi"] > 200 else 0
LAST_UPDATE = NOW + timedelta(minutes=0)
STATEMENTS = {}
app = FastAPI()


def iso(t):
    return t.strftime("%Y-%m-%d %H:%M:%S")


def agg(rows, dims, measures):
    groups = {}
    for r in rows:
        groups.setdefault(tuple(r[d] for d in dims), []).append(r)
    out = []
    for k, rs in groups.items():
        row = dict(zip(dims, k))
        for m in measures:
            f = m.split(".")[1]
            if f == "current_aqi": row[m] = sum(r["aqi"] for r in rs) / len(rs)
            elif f == "worst_aqi": row[m] = max(r["aqi"] for r in rs)
            elif f == "avg_pm25": row[m] = sum(r["pm25"] for r in rs) / len(rs)
            elif f == "avg_pm10": row[m] = sum(r["pm10"] for r in rs) / len(rs)
            elif f == "station_count": row[m] = len(rs)
            elif f == "poor_or_worse_stations": row[m] = sum(r["poor"] for r in rs)
        out.append(row)
    return out


def run(a):
    if os.environ.get("STUB_FAIL"):
        return "FAILED", 'relation "india_aqi.aqi_raw" does not exist'
    ms, ds = a.get("measures") or [], a.get("dimensions") or []
    model = (ms or ds)[0].split(".")[0]
    if model == "station_current":
        rows = [{"station_current." + k: v for k, v in s.items()} | {"station_current.last_update_utc": iso(LAST_UPDATE),
                "station_current.is_provisional": 1} for s in STATIONS]
        flat = [{k.split(".")[1]: v for k, v in r.items()} for r in rows]
        flat = [{**r, "aqi": s["aqi"], "pm25": s["pm25"], "pm10": s["pm10"], "poor": s["poor"]} for r, s in zip(flat, STATIONS)]
        fl = {}
        for d in ds:
            fl[d] = d
        out = agg([{**r, **{d: r[d.split(".")[1]] for d in ds}} for r in flat], ds, ms)
    elif model == "station_aqi":
        key = a["filters"][0]["values"][0]
        out = [{"station_aqi.hour_utc": iso(t), "station_aqi.avg_aqi": 100 + 5 * (h % 7) + h}
               for (k, t), v in HIST.items() if k == key for h in [int((NOW - t).total_seconds() // 3600)]]
    else:
        key = a["filters"][0]["values"][0]
        out = [{"readings.pollutant": p, "readings.hour_utc": iso(t), "readings.avg_reading": val}
               for (k, t), v in HIST.items() if k == key for p, val in v.items()]
    if a.get("order"):
        f, d = next(iter(a["order"].items()))
        out.sort(key=lambda r: (r.get(f) is None, r.get(f)), reverse=(d == "desc"))
    lim = a.get("limit") or 100000
    return "OK", out[:lim]


def tool(name, a):
    if name == "vulcan_query_submit":
        sid = str(uuid.uuid4())
        STATEMENTS[sid] = {"args": a, "polls": 0}
        return {"statement_id": sid, "status": "ACCEPTED"}
    st = STATEMENTS.get(a["statement_id"])
    st["polls"] += 1
    if st["polls"] == 1 and a.get("offset", 0) == 0 and not st.get("done") and a["statement_id"][0] < "8":
        return {"status": "IN_PROGRESS"}
    st["done"] = True
    if "res" not in st:
        st["res"] = run(st["args"])
    status, payload = st["res"]
    if status == "FAILED":
        return {"status": "FAILED", "message": payload}
    off = a.get("offset", 0)
    return {"status": "SUCCESS", "results": payload[off:off + 20], "row_count": len(payload[off:off + 20]),
            "total_row_count": len(payload), "has_more": off + 20 < len(payload)}


@app.post("/mcp/ai/dataproduct-mcp")
async def mcp(request: Request):
    assert request.headers.get("authorization", "").startswith("Bearer ")
    body = await request.json()
    m = body.get("method")
    if m == "initialize":
        r = {"jsonrpc": "2.0", "id": body["id"], "result": {"protocolVersion": "2025-03-26", "capabilities": {}, "serverInfo": {"name": "stub"}}}
        return Response(json.dumps(r), media_type="application/json", headers={"mcp-session-id": "s1"})
    if m == "notifications/initialized":
        return Response(status_code=202)
    if request.headers.get("mcp-session-id") != "s1":
        return Response(status_code=404)
    if m == "tools/call":
        res = tool(body["params"]["name"], body["params"]["arguments"])
        r = {"jsonrpc": "2.0", "id": body["id"], "result": {"content": [{"type": "text", "text": json.dumps(res)}]}}
        if body["id"] % 2:   # alternate JSON and SSE answers
            return Response(f"event: message\ndata: {json.dumps(r)}\n\n", media_type="text/event-stream")
        return Response(json.dumps(r), media_type="application/json")
    return Response(status_code=400)


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8791, log_level="warning")
