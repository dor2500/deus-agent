"""The weather, from the free Open-Meteo service. Only the name of the city is sent."""

import requests

from tools.registry import tool

_CODES = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy", 45: "fog", 48: "fog"}


def _describe(code: int) -> str:
    for limit, words in ((57, "drizzle"), (67, "rain"), (77, "snow"), (82, "showers"), (86, "snow showers")):
        if code in _CODES:
            return _CODES[code]
        if code <= limit:
            return words
    return "thunderstorm"


@tool("get_weather", "The weather now and for the next three days. city is its name in English. If the user named no city "
      "and memory does not tell where they live, ask instead of guessing.",
      {"city": {"type": "string"}}, action=True, reads=True)
def get_weather(city: str) -> dict:
    try:
        found = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                             params={"name": city.strip()[:80], "count": 1}, timeout=8)
        found.raise_for_status()
        places = found.json().get("results")
        if not places:
            return {"error": "no such city"}
        answer = requests.get("https://api.open-meteo.com/v1/forecast", timeout=8, params={
            "latitude": places[0]["latitude"], "longitude": places[0]["longitude"], "timezone": "auto", "forecast_days": 3,
            "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"})
        answer.raise_for_status()
        data = answer.json()
    except requests.RequestException:
        return {"error": "the weather service did not answer"}
    now, daily = data["current"], data["daily"]
    return {
        "place": f"{places[0]['name']}, {places[0].get('country', '')}",
        "now": {"celsius": now["temperature_2m"], "feels_like": now["apparent_temperature"],
                "sky": _describe(now["weather_code"]), "wind_kmh": now["wind_speed_10m"]},
        "days": [{"date": day, "sky": _describe(code), "max": high, "min": low, "rain_percent": rain}
                 for day, code, high, low, rain in zip(
                     daily["time"], daily["weather_code"], daily["temperature_2m_max"],
                     daily["temperature_2m_min"], daily["precipitation_probability_max"])]}
