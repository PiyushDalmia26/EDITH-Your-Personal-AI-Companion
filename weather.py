"""Weather from OpenWeather's free plan (current weather + 5-day forecast).

Only the city name and your OpenWeather key are sent, and only when you ask about the weather
or the weather tile refreshes. Nothing from your chats is sent.
"""

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone

from . import storage


def _base():
    override = (os.environ.get("EDITH_OPENWEATHER_BASE") or "").rstrip("/")
    if override and re.match(r"^http://(127\.0\.0\.1|localhost)(:\d+)?$", override):
        return override  # tests only: never another server
    return "https://api.openweathermap.org"


class WeatherError(Exception):
    pass


_cache = {}


def _get(path, params, key):
    q = dict(params, appid=key)
    url = f"{_base()}{path}?{urllib.parse.urlencode(q)}"
    hit = _cache.get(url)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    try:
        with urllib.request.urlopen(url, timeout=12) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise WeatherError("OpenWeather rejected the key. A brand-new key can take a couple of hours to start "
                               "working, so try again later, or check the key in Brains → Weather.") from None
        if e.code == 404:
            raise WeatherError(f"I couldn't find “{params.get('q', 'that place')}”. Try the city name with its country, "
                               "like “Pune, IN”.") from None
        if e.code == 429:
            raise WeatherError("OpenWeather says we've asked too often. Try again in a minute.") from None
        raise WeatherError(f"OpenWeather had a problem ({e.code}).") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise WeatherError("I couldn't reach OpenWeather. Check your internet connection.") from None
    _cache[url] = (time.time(), data)
    return data


def _a(n):
    return "an" if str(n).startswith("8") or n in (11, 18) else "a"


def _units(settings):
    metric = settings.get("weather_units", "metric") == "metric"
    return ("metric", "°C", "km/h", 3.6) if metric else ("imperial", "°F", "mph", 1.0)


def current(city, key, settings):
    units, deg, speed, factor = _units(settings)
    d = _get("/data/2.5/weather", {"q": city, "units": units}, key)
    return {
        "city": d.get("name") or city, "country": (d.get("sys") or {}).get("country", ""),
        "temp": round(d["main"]["temp"]), "feels": round(d["main"]["feels_like"]),
        "min": round(d["main"]["temp_min"]), "max": round(d["main"]["temp_max"]),
        "humidity": d["main"].get("humidity"), "wind": round((d.get("wind") or {}).get("speed", 0) * factor),
        "desc": ((d.get("weather") or [{}])[0].get("description") or "").capitalize(),
        "main": (d.get("weather") or [{}])[0].get("main", ""), "deg": deg, "speed": speed,
    }


def day_forecast(city, key, settings, days_ahead=1):
    units, deg, _speed, _f = _units(settings)
    d = _get("/data/2.5/forecast", {"q": city, "units": units}, key)
    tz = timezone(timedelta(seconds=(d.get("city") or {}).get("timezone", 0)))
    target = (datetime.now(tz) + timedelta(days=days_ahead)).date()
    slots = [s for s in d.get("list", []) if datetime.fromtimestamp(s["dt"], tz).date() == target]
    if not slots:
        raise WeatherError("The forecast for that day isn't available yet.")
    rainy = [s for s in slots if s.get("pop", 0) >= 0.4 or (s.get("weather") or [{}])[0].get("main") in ("Rain", "Drizzle", "Thunderstorm")]
    when = ""
    if rainy:
        hours = [datetime.fromtimestamp(s["dt"], tz).hour for s in rainy]
        part = lambda h: "morning" if h < 12 else "afternoon" if h < 17 else "evening" if h < 21 else "night"
        when = " and ".join(dict.fromkeys(part(h) for h in hours))
    return {
        "city": (d.get("city") or {}).get("name") or city, "date": target,
        "min": round(min(s["main"]["temp_min"] for s in slots)), "max": round(max(s["main"]["temp_max"] for s in slots)),
        "desc": Counter((s.get("weather") or [{}])[0].get("description", "") for s in slots).most_common(1)[0][0],
        "rain_chance": round(max(s.get("pop", 0) for s in slots) * 100), "rain_when": when, "deg": deg,
    }


def answer(city, when, settings=None):
    """A short, friendly sentence or two about the weather. Raises WeatherError with a helpful message."""
    settings = settings or storage.load_settings()
    key = storage.get_key("openweather")
    if not key:
        raise WeatherError("To check the weather I need a free OpenWeather key. Get one at openweathermap.org "
                           "(sign up, then open “API keys”) and add it in Brains → Weather.")
    city = (city or settings.get("weather_city") or "").strip()
    if not city:
        raise WeatherError("Which city? Say something like “weather in Pune”, or set your home city in Brains → Weather.")
    if when == "now":
        c = current(city, key, settings)
        text = (f"Right now in {c['city']} it's {c['temp']}{c['deg']} (feels like {c['feels']}{c['deg']}), "
                f"{c['desc'].lower() or 'clear'}. Humidity {c['humidity']}%, wind {c['wind']} {c['speed']}.")
        if c["main"] in ("Rain", "Drizzle", "Thunderstorm"):
            text += " Grab an umbrella."
        elif c["temp"] >= (35 if c["deg"] == "°C" else 95):
            text += " It's a hot one, so drink some water."
        return text
    f = day_forecast(city, key, settings, 1)
    day = "Tomorrow"
    if when == "rain":
        if f["rain_chance"] >= 40:
            return (f"Yes, looks like rain in {f['city']} tomorrow{(' ' + f['rain_when']) if f['rain_when'] else ''}, "
                    f"up to {_a(f['rain_chance'])} {f['rain_chance']}% chance. Take an umbrella.")
        return f"Probably not. Tomorrow in {f['city']} the chance of rain is only about {f['rain_chance']}%."
    return (f"{day} in {f['city']}: {f['desc']}, between {f['min']}{f['deg']} and {f['max']}{f['deg']}"
            + (f", with up to {_a(f['rain_chance'])} {f['rain_chance']}% chance of rain" if f["rain_chance"] >= 30 else "") + ".")


def tile(settings=None):
    """Small summary for the bottom bar: None when weather isn't set up."""
    settings = settings or storage.load_settings()
    key, city = storage.get_key("openweather"), settings.get("weather_city")
    if not key or not city:
        return None
    try:
        c = current(city, key, settings)
        return {"city": c["city"], "temp": f"{c['temp']}{c['deg']}", "desc": c["desc"]}
    except WeatherError as e:
        return {"error": str(e)}


_facts = {"at": 0.0, "for": None, "text": None}


def facts(settings=None):
    """The live weather as plain facts for a brain's instructions ("Sri Ganganagar: 14°C, clear sky..."), so a weather
    question asked inside chat ("weather kaisa hai, aur ek joke bhi sunao") gets the real numbers. None if weather
    isn't set up or can't be fetched. Kept for 10 minutes, like the tile."""
    settings = settings or storage.load_settings()
    key, city = storage.get_key("openweather"), (settings.get("weather_city") or "").strip()
    if not key or not city:
        return None
    if _facts["for"] == city and time.time() - _facts["at"] < 600:
        return _facts["text"]
    try:
        c = current(city, key, settings)
    except (WeatherError, KeyError, ValueError):
        return None
    text = (f"{c['city']}: {c['temp']}{c['deg']} (feels like {c['feels']}{c['deg']}), {c['desc'].lower() or 'clear'}, "
            f"humidity {c['humidity']}%, wind {c['wind']} {c['speed']}. Today's range so far {c['min']}{c['deg']} to "
            f"{c['max']}{c['deg']}.")
    _facts.update(at=time.time(), text=text)
    _facts["for"] = city
    return text


def check_key(key):
    """Prove a key works before saving it."""
    if not re.match(r"^[A-Za-z0-9]{16,64}$", key):
        raise WeatherError("That doesn't look like an OpenWeather key. It's a 32-character code from the “API keys” page.")
    current("London", key, {"weather_units": "metric"})
