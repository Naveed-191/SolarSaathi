"""
SolarSaathi AI - MCP server "solar_data" (mounted inside the FastAPI app)
URL (added in agent.py with MCPTool):  https://<ngrok-url>/solar-mcp/mcp

Tools:
  - get_sun_hours(city)            peak sun hours used for system sizing
  - get_weather(city, survey_date) weather forecast for the site-survey day
Live data: Open-Meteo (free, no API key). Falls back to data/sun_hours.json.
"""

import json
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

SUN_FILE = Path(__file__).parent.parent / "data" / "sun_hours.json"
SUN_DATA = {k: v for k, v in json.loads(SUN_FILE.read_text()).items() if not k.startswith("_")}

WEATHER_CODES = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Fog", 51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain", 71: "Light snow", 73: "Snow",
    80: "Rain showers", 81: "Rain showers", 82: "Heavy rain showers",
    95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Thunderstorm with hail",
}

# Allow calls that come through ngrok (otherwise the Host-header check blocks them)
_NO_HOST_CHECK = TransportSecuritySettings(enable_dns_rebinding_protection=False)


# =====================================================================
# MCP server: solar_data
# =====================================================================

solar_mcp = FastMCP(
    "SolarSaathi Solar & Weather",
    instructions="Peak sun hours and weather forecast for Pakistani cities.",
    stateless_http=True,
    json_response=True,
    streamable_http_path="/mcp",
    transport_security=_NO_HOST_CHECK,
)


def _city(city: str):
    key = city.strip().lower()
    return key, SUN_DATA.get(key)


@solar_mcp.tool()
async def get_sun_hours(city: str) -> dict:
    """Get the average peak sun hours per day for a Pakistani city.
    Use the 'sun_hours' value in calculate_solar_system.
    Supported cities: Rahim Yar Khan, Bahawalpur, Multan, Karachi, Lahore, Islamabad, Peshawar, Quetta."""

    key, info = _city(city)
    if not info:
        return {
            "status": "not_found",
            "message": f"No data for '{city}'. Use the nearest supported city.",
            "supported_cities": [c.title() for c in SUN_DATA],
        }

    result = {
        "status": "ok",
        "city": key.title(),
        "sun_hours": info["sun_hours"],
        "source": "Company yearly average (used for sizing)",
    }
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            r = await client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": info["lat"], "longitude": info["lon"],
                    "daily": "shortwave_radiation_sum", "past_days": 30,
                    "forecast_days": 1, "timezone": "Asia/Karachi",
                },
            )
            values = [v for v in r.json()["daily"]["shortwave_radiation_sum"] if v is not None]
            if values:
                # MJ/m2 per day -> kWh/m2 per day (= peak sun hours)
                result["last_30_days_sun_hours"] = round(sum(values) / len(values) / 3.6, 2)
                result["live_source"] = "Open-Meteo (last 30 days, seasonal)"
    except Exception:
        result["live_source"] = "unavailable"
    return result


@solar_mcp.tool()
async def get_weather(city: str, survey_date: str) -> dict:
    """Get the weather forecast for a city on a date (YYYY-MM-DD), within the next 14 days.
    Use it before booking a site survey: rain or storm means the roof survey should be moved."""

    key, info = _city(city)
    if not info:
        return {"status": "not_found", "supported_cities": [c.title() for c in SUN_DATA]}
    try:
        day = datetime.strptime(survey_date, "%Y-%m-%d").date()
    except ValueError:
        return {"status": "error", "message": "survey_date must be YYYY-MM-DD"}
    if not (date.today() <= day <= date.today() + timedelta(days=14)):
        return {"status": "error", "message": "Forecast is only available for the next 14 days."}

    try:
        async with httpx.AsyncClient(timeout=8) as client:
            r = await client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": info["lat"], "longitude": info["lon"],
                    "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                    "start_date": survey_date, "end_date": survey_date, "timezone": "Asia/Karachi",
                },
            )
            d = r.json()["daily"]
    except Exception:
        return {"status": "unavailable", "message": "Weather service is not reachable right now."}

    code = d["weather_code"][0]
    rain = d["precipitation_probability_max"][0] or 0
    bad = code >= 61 or rain >= 50
    return {
        "status": "ok",
        "city": key.title(),
        "date": survey_date,
        "weather": WEATHER_CODES.get(code, f"code {code}"),
        "max_temp_c": d["temperature_2m_max"][0],
        "min_temp_c": d["temperature_2m_min"][0],
        "rain_chance_percent": rain,
        "good_for_roof_survey": not bad,
        "advice": "Choose another date (rain/storm expected)." if bad else "Good day for a roof survey.",
    }
