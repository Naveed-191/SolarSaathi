import asyncio
import os
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

allowed_host = os.environ.get("SOLAR_ALLOWED_HOST", "")
hosts = ["localhost:*", "127.0.0.1:*", "localhost", "127.0.0.1"]
if allowed_host:
    hosts.extend([allowed_host, allowed_host + ":443"])
mcp = FastMCP(
    "solar_data", stateless_http=True, json_response=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True, allowed_hosts=hosts,
        allowed_origins=["http://localhost:*", "http://127.0.0.1:*"]
        + (["https://" + allowed_host] if allowed_host else []),
    ),
)


async def fetch(client: httpx.AsyncClient, url: str, *, params: dict) -> httpx.Response:
    for attempt in range(3):
        try:
            response = await client.get(url, params=params)
            if response.status_code not in (429, 500, 502, 503, 504):
                return response
            problem = f"HTTP {response.status_code}"
        except httpx.RequestError as exc:
            problem = type(exc).__name__
        if attempt < 2:
            await asyncio.sleep(0.4 * (2 ** attempt))
    service = "geocoding" if "geocoding-api" in url else "forecast"
    raise RuntimeError(f"Open-Meteo {service} temporarily unavailable ({problem}) after 3 attempts.")


async def locate(client: httpx.AsyncClient, city: str) -> dict:
    response = await fetch(client,
        "https://geocoding-api.open-meteo.com/v1/search",
        params={"name": city, "count": 1, "language": "en"},
    )
    response.raise_for_status()
    results = response.json().get("results", [])
    if not results:
        raise ValueError("City not found. Provide a more specific city name.")
    return results[0]


@mcp.tool()
async def get_sun_hours(city: str) -> dict:
    """Estimate average daily peak sun hours from recent solar radiation for a city."""
    async with httpx.AsyncClient(timeout=7) as client:
        place = await locate(client, city)
        response = await fetch(client,
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": place["latitude"],
                "longitude": place["longitude"],
                "daily": "shortwave_radiation_sum",
                "past_days": 30,
                "forecast_days": 1,
                "timezone": "auto",
            },
        )
        response.raise_for_status()
        daily = response.json()["daily"]
        values = [v for v in daily["shortwave_radiation_sum"][:-1] if v is not None]
        if not values:
            raise ValueError("Solar radiation data is unavailable.")
        return {
            "city": place["name"],
            "country": place.get("country"),
            "days_used": len(values),
            "estimated_peak_sun_hours_per_day": round(sum(values) / len(values) / 3.6, 2),
            "method": "Mean daily horizontal shortwave radiation (MJ/m²) divided by 3.6",
            "source": "Open-Meteo",
            "note": "Recent estimate, not annual site-specific yield or daylight duration.",
        }


@mcp.tool()
async def get_weather(city: str, survey_date: str) -> dict:
    """Get a city forecast. Pass survey_date as 'today', 'tomorrow', or YYYY-MM-DD."""
    async with httpx.AsyncClient(timeout=7) as client:
        place = await locate(client, city)
        try:
            city_zone = ZoneInfo(place.get("timezone") or "UTC")
        except ZoneInfoNotFoundError:
            city_zone = timezone.utc
        today = datetime.now(city_zone).date()
        relative = survey_date.strip().lower()
        if relative == "today":
            requested = today
        elif relative == "tomorrow":
            requested = today + timedelta(days=1)
        else:
            requested = date.fromisoformat(survey_date)
        if requested < today:
            raise ValueError("Survey date must be today or later.")
        response = await fetch(client,
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": place["latitude"],
                "longitude": place["longitude"],
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                "start_date": requested.isoformat(),
                "end_date": requested.isoformat(),
                "timezone": "auto",
            },
        )
        if response.status_code == 400:
            raise ValueError("Date may be outside the forecast range. Choose a nearer date.")
        response.raise_for_status()
        daily = response.json()["daily"]
        return {
            "city": place["name"],
            "country": place.get("country"),
            "date": requested.isoformat(),
            "weather_code": daily["weather_code"][0],
            "temperature_max_c": daily["temperature_2m_max"][0],
            "temperature_min_c": daily["temperature_2m_min"][0],
            "precipitation_probability_max_percent": daily["precipitation_probability_max"][0],
            "source": "Open-Meteo",
            "note": "Forecasts can change. Confirm conditions before a site survey.",
        }


mcp_app = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="SolarSaathi solar_data", lifespan=lifespan)


@app.middleware("http")
async def protect_mcp(request: Request, call_next):
    key = os.environ.get("SOLAR_MCP_KEY")
    if request.url.path.startswith("/mcp"):
        import hmac
        if not key:
            return JSONResponse({"error": "MCP key is not configured"}, status_code=503)
        if not hmac.compare_digest(request.headers.get("x-solar-key", ""), key):
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
    return await call_next(request)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "solar_data"}


app.mount("/", mcp_app)
