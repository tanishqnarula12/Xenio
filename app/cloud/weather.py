"""The weather, from open-meteo.com: free, without an account or a key. It is told a place no more exact than about ten kilometres, and nothing about you."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import date

from app.integrations.nabh import _ssl_context

PLACES = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
DAYS = 5
_SKY = {0: "clear", 1: "mostly clear", 2: "some clouds", 3: "cloudy", 45: "fog", 48: "freezing fog", 51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
        61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers", 81: "showers",
        82: "heavy showers", 85: "snow showers", 86: "heavy snow showers", 95: "thunderstorms", 96: "thunderstorms with hail", 99: "thunderstorms with hail"}


class WeatherError(Exception):
    """In words fit to say."""


def _get(url: str, **asked) -> dict:
    request = urllib.request.Request(f"{url}?{urllib.parse.urlencode(asked)}", headers={"User-Agent": "XENIO personal assistant"})
    try:
        with urllib.request.urlopen(request, timeout=10, context=_ssl_context()) as answer:
            said = json.loads(answer.read(200_000))
    except (urllib.error.URLError, OSError, ValueError):
        raise WeatherError("the weather service did not answer") from None
    return said if isinstance(said, dict) else {}


def forecast(place: str = "", here: dict | None = None, get: Callable[..., dict] = _get) -> str:
    """Now and the next days in a few lines, for a town, or for where you are (``here``: {"label", "lat", "lon"})."""
    place, here = " ".join(str(place or "").split())[:80], here or {}
    name, lat, lon = here.get("label") or "where you are", here.get("lat"), here.get("lon")
    if place or lat is None:
        place = place or here.get("label") or ""
        if not place:
            raise WeatherError("I do not know where you are: name a town")
        found = (get(PLACES, name=place.split(",")[0], count=5, language="en").get("results") or [])
        if not found:
            raise WeatherError(f"I found no town called {place}")
        wanted = place.lower()  # "Jaipur, India": the one of the five whose country or state you named too, else the biggest
        spot = max(found, key=lambda f: ("," in wanted and any(str(f.get(k) or "").lower() in wanted.split(",", 1)[1] for k in ("country", "admin1") if f.get(k)), f.get("population") or 0))
        name, lat, lon = ", ".join(x for x in (spot.get("name"), spot.get("country")) if x), spot["latitude"], spot["longitude"]
    got = get(FORECAST, latitude=round(lat, 1), longitude=round(lon, 1), timezone="auto", forecast_days=DAYS, current="temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
              daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max")
    try:
        now, days = got["current"], got["daily"]
        lines = [f"{name}, now: {now['temperature_2m']:.0f}°C, feels like {now['apparent_temperature']:.0f}°C, {_SKY.get(now['weather_code'], 'mixed')}, wind {now['wind_speed_10m']:.0f} km/h."]
        for n, day in enumerate(days["time"]):
            rain = days["precipitation_probability_max"][n]
            lines.append(f"{('Today', 'Tomorrow')[n] if n < 2 else f'{date.fromisoformat(day):%A}'}: {days['temperature_2m_min'][n]:.0f} to {days['temperature_2m_max'][n]:.0f}°C, "
                         f"{_SKY.get(days['weather_code'][n], 'mixed')}" + (f", chance of rain {rain:.0f}%" if rain is not None else "") + ".")
    except (KeyError, IndexError, TypeError, ValueError):
        raise WeatherError("the weather service sent something I could not read") from None
    return "\n".join(lines)
