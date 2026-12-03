"""India AQI website: map, ranking, station page. Data comes from the india-aqi data product via the dapp gateway."""
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.templating import Jinja2Templates

import charts
import data
import names as N

api = FastAPI(root_path=os.environ.get("ROOT_PATH", ""), docs_url=None, redoc_url=None, openapi_url=None)
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

def user_of(request: Request) -> str:
    return request.headers.get("x-dapp-user", "anonymous")


def page(request: Request, template: str, title: str, active: str, **ctx):
    user = user_of(request)
    notes = [n for n in ctx.pop("stale", []) if n]
    refreshed = None
    error = ctx.pop("error", None)
    try:
        refreshed, st = data.refreshed_at(user)
        if st:
            notes.append(st)
    except data.DataUnavailable as e:
        error = error or str(e)
    stale_hours = None
    if refreshed:
        from datetime import datetime, timezone
        stale_hours = (datetime.now(timezone.utc) - refreshed).total_seconds() / 3600
    return templates.TemplateResponse(request, template, {
        "title": title, "active": active, "error": error, "notes": notes,
        "refreshed": data.fmt_time(refreshed) if refreshed else None,
        "very_old": stale_hours is not None and stale_hours > 3,
        "credit": N.SOURCE_CREDIT, "categories": N.CATEGORIES, **ctx})


@api.get("/")
def home(request: Request):
    user = user_of(request)
    ov = cats = None
    stale, error = [], None
    try:
        ov, s1 = data.overview(user)
        cats, s2 = data.category_counts(user)
        stale = [s1, s2]
    except data.DataUnavailable as e:
        error = str(e)
    return page(request, "home.html", "India air quality", "home", ov=ov, cats=cats, stale=stale, error=error,
                M=N, colour_of=lambda v: N.CATEGORY_COLOURS.get(data.category_of(v), "#999"),
                category_of=data.category_of)


@api.get("/map")
def map_page(request: Request):
    return page(request, "map.html", "Map", "map", legend=N.CATEGORIES)


@api.get("/api/stations")
def api_stations(request: Request):
    try:
        rows, stale = data.stations(user_of(request))
    except data.DataUnavailable as e:
        return JSONResponse({"error": str(e)}, status_code=503)
    return {"stations": [r for r in rows if r["lat"] is not None and r["lon"] is not None and r["aqi"] is not None],
            "without_position": sum(1 for r in rows if r["lat"] is None or r["lon"] is None),
            "colours": N.CATEGORY_COLOURS, "note": stale}


@api.get("/ranking")
def ranking(request: Request):
    user = user_of(request)
    states = cities = None
    stale, error = [], None
    try:
        states, s1 = data.ranking("state", 100, user)
        cities, s2 = data.ranking("city", 100, user)
        stale = [s1, s2]
    except data.DataUnavailable as e:
        error = str(e)
    return page(request, "ranking.html", "Ranking", "ranking", states=states, cities=cities, stale=stale, error=error,
                colours=N.CATEGORY_COLOURS)


@api.get("/station")
def station(request: Request, key: str = ""):
    user = user_of(request)
    stale, error = [], None
    options, current, aqi_chart, pol_charts = [], None, "", []
    try:
        options, s0 = data.stations(user)
        stale.append(s0)
        key = key.strip()[:200]
        current = next((s for s in options if s["key"] == key), None)
        if key:
            aqi, pols, s1 = data.station_history(key, user)
            stale.append(s1)
            aqi_chart = charts.line_chart([(t, v) for t, v in aqi if v is not None], "AQI", "AQI", bands=True,
                                          colour="#333")
            for p in N.POLLUTANTS:
                if p in pols:
                    unit = N.POLLUTANT_UNITS.get(p, "ug/m3")
                    pol_charts.append({"name": p, "unit": unit, "svg": charts.line_chart(pols[p], p, unit)})
            if not aqi and not pols:
                error = "This station has no readings in the data product yet."
    except data.DataUnavailable as e:
        error = str(e)
    options = sorted(options, key=lambda s: (s["state"] or "", s["city"] or "", s["station"] or ""))
    return page(request, "station.html", "Station", "station", key=key, options=options, current=current,
                aqi_chart=aqi_chart, pol_charts=pol_charts, stale=stale, error=error, colours=N.CATEGORY_COLOURS)


app = api
try:  # CPU/memory metrics for DataOS (metrics: true); optional
    import dapp_metrics
    dapp_metrics.start()
    app = dapp_metrics.instrument(api)
except Exception:
    app = api
