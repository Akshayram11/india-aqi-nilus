"""Every name this website sends to the data product, in one place.

When the real `vulcan_semantic_schema` is known, fix the names here and nothing else.
Full names are `<semantic model>.<field>`.
"""
import os

DP_NAME = os.environ.get("AQI_DP_NAME", "india-aqi")   # last segment of arn:<tenant>/<name>
MCP_TOOL = "dataproduct-mcp"                           # gateway tool: $DAPP_TOOLS_URL/dataproduct-mcp

# Semantic models
CUR = "station_current"
HIST = "station_aqi"
READ = "readings"


def _n(model: str, field: str) -> str:
    return f"{model}.{field}"


# Measures
M_CURRENT_AQI = _n(CUR, "current_aqi")
M_WORST_AQI = _n(CUR, "worst_aqi")
M_AVG_PM25 = _n(CUR, "avg_pm25")
M_AVG_PM10 = _n(CUR, "avg_pm10")
M_STATION_COUNT = _n(CUR, "station_count")
M_POOR_STATIONS = _n(CUR, "poor_or_worse_stations")
M_HIST_AQI = _n(HIST, "avg_aqi")
M_READING = _n(READ, "avg_reading")

# Dimensions
D_STATION_KEY = _n(CUR, "station_key")
D_STATION = _n(CUR, "station")
D_CITY = _n(CUR, "city")
D_STATE = _n(CUR, "state")
D_LAT = _n(CUR, "latitude")
D_LON = _n(CUR, "longitude")
D_CATEGORY = _n(CUR, "category")
D_MAIN_POLLUTANT = _n(CUR, "main_pollutant")
D_PROVISIONAL = _n(CUR, "is_provisional")
D_HOUR = _n(CUR, "hour_utc")
D_LAST_UPDATE = _n(CUR, "last_update_utc")
H_STATION_KEY = _n(HIST, "station_key")
H_HOUR = _n(HIST, "hour_utc")
R_STATION_KEY = _n(READ, "station_key")
R_POLLUTANT = _n(READ, "pollutant")
R_HOUR = _n(READ, "hour_utc")

# CPCB categories: (name, upper bound of AQI, colour)
CATEGORIES = [
    ("Good", 50, "#00b050"),
    ("Satisfactory", 100, "#92d050"),
    ("Moderate", 200, "#e6c200"),
    ("Poor", 300, "#ff9900"),
    ("Very Poor", 400, "#ff0000"),
    ("Severe", 500, "#990000"),
]
CATEGORY_COLOURS = {name: colour for name, _, colour in CATEGORIES}

POLLUTANTS = ["PM2.5", "PM10", "NO2", "SO2", "CO", "OZONE", "NH3"]
POLLUTANT_UNITS = {"CO": "mg/m3"}   # everything else ug/m3

SOURCE_CREDIT = "CPCB via data.gov.in, Government Open Data License - India"
