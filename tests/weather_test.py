import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import json, re, sys, urllib.request
BASE = _URL
TOKEN = re.search(r'edith-token" content="([^"]+)"', urllib.request.urlopen(BASE + "/").read().decode()).group(1)
fails = []
def call(path, body=None, method=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, method=method or ("POST" if body is not None else "GET"),
                                 headers={"X-Edith-Token": TOKEN, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            t = r.read().decode(); return [json.loads(l) for l in t.splitlines() if l.strip()] if "ndjson" in r.headers["Content-Type"] else json.loads(t)
    except urllib.error.HTTPError as e: return json.loads(e.read())
def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {str(detail)[:300]}")); fails.append(name) if not cond else None
def ask(text):
    ev = call("/api/chat", {"provider": call("/api/settings")["provider"], "model": "llama3.2:3b", "messages": [{"role": "user", "content": text}]})
    r = [e for e in ev if e["type"] == "route"]
    return (r[0]["provider"] if r else None), "".join(e.get("text", "") for e in ev if e["type"] == "text")
p, t = ask("what's the weather"); check("no key: explains how to get one", p == "edith" and "OpenWeather key" in t, t)
r = call("/api/keys", {"provider": "openweather", "key": "not a key!"}); check("bad key format refused", "error" in r, r)
r = call("/api/keys", {"provider": "openweather", "key": "WRONGweatherKEYforTESTS"}); check("rejected key explained", "couple of hours" in r.get("error", ""), r)
r = call("/api/keys", {"provider": "openweather", "key": "FAKEweatherKEYforTESTSonly"}); check("key saved", r.get("ok") and r["keys"]["openweather"]["saved"], r)
check("key not exposed", "FAKEweatherKEYforTESTSonly" not in json.dumps(call("/api/status")))
p, t = ask("what's the weather"); check("no city: asks which", "Which city" in t, t)
p, t = ask("Hey EDITH, what's the weather like in Pune today?"); check("weather in a city", "Right now in Pune it's 29°C" in t and "feels like 33°C" in t, t)
call("/api/settings", {"weather_city": "Mumbai, IN"}, "PUT")
p, t = ask("how's the weather outside"); check("home city used", "Mumbai" in t, t)
p, t = ask("will it rain tomorrow"); check("rain tomorrow", t.startswith("Yes, looks like rain in Mumbai tomorrow afternoon"), t)
p, t = ask("weather tomorrow in Delhi"); check("tomorrow forecast", t.startswith("Tomorrow in Delhi: light rain") or t.startswith("Tomorrow in Delhi:"), t)
p, t = ask("weather in Atlantis"); check("unknown city", "couldn't find" in t, t)
call("/api/settings", {"weather_units": "imperial"}, "PUT")
p, t = ask("temperature in Jaipur"); check("units switch", "°F" in t and "mph" in t, t)
call("/api/settings", {"weather_units": "metric"}, "PUT")
tile = call("/api/weather")["tile"]; check("bottom-bar tile", tile and tile["temp"] == "29°C" and tile["city"] == "Mumbai", tile)
p, t = ask("write a weather app in python"); check("coding questions aren't weather commands", p != "edith", p)
sysinfo = call("/api/system"); check("monitor reports Windows-drive free space", "disk_free_gb" in sysinfo, sysinfo)
print("\nAll passed" if not fails else f"\n{len(fails)} FAILED: {fails}"); sys.exit(1 if fails else 0)
