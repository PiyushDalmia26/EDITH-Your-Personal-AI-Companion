"""Messages from real testing that went wrong: weather asked inside chat, a recipe read as "open notepad",
"don't" parts with a question, and advice questions. Run against EDITH with the test brains."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import json, re, urllib.request
B = _URL
T = re.search(r'edith-token" content="([^"]+)"', urllib.request.urlopen(B + "/").read().decode()).group(1)
FAILED = 0
def check(name, cond, detail=""):
    global FAILED
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" -> {detail}"))
    FAILED += 0 if cond else 1
def call(path, body=None, method=None):
    req = urllib.request.Request(B + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method or ("POST" if body is not None else "GET"),
                                 headers={"Content-Type": "application/json", "X-Edith-Token": T})
    t = urllib.request.urlopen(req, timeout=120).read().decode()
    return [json.loads(l) for l in t.splitlines() if l.strip()] if t.startswith('{"type"') else json.loads(t or "{}")
def chat(text):
    open((_TMP + "/mock_ollama_calls.jsonl"), "w").close()
    ev = call("/api/chat", dict(provider="auto", model="auto", messages=[{"role": "user", "content": text, "images": []}]))
    routes = [e for e in ev if e["type"] == "route"]
    acts = [e for e in ev if e["type"] in ("action", "confirm", "task")]
    text = "".join(e.get("text", "") for e in ev if e["type"] == "text")
    sent = "\n".join(m["content"] for l in open((_TMP + "/mock_ollama_calls.jsonl")) if l.strip()
                     for m in json.loads(l).get("messages", []) if m.get("role") == "system")
    return routes, acts, text, sent
call("/api/settings", {"provider": "auto", "models": {"ollama": "auto"}, "ai_commands": True}, "PUT")

# weather inside a chat message: no key yet -> she must say she can't check, never make it up
r, a, t, sent = chat("Abhi bahar ka weather kaisa hai, aur ek chhoti si joke bhi suna do.")
check("weather + joke goes to the brain (it's chat)", r and r[-1]["provider"] == "ollama", r)
check("no weather set up: the brain is told it has no live weather and must not guess", "You don't have live weather data" in sent)
call("/api/keys", {"provider": "openweather", "key": "FAKEweatherKEYforTESTSonly"})
call("/api/settings", {"weather_city": "Mumbai, IN"}, "PUT")
r, a, t, sent = chat("Abhi bahar ka weather kaisa hai, aur ek chhoti si joke bhi suna do.\"")
check("weather set up: the brain gets the live weather facts", "Live weather right now" in sent and "°C" in sent, sent[-400:])
r, a, t, sent = chat("ek joke sunao")
check("a message without weather words doesn't get weather facts", "Live weather" not in sent and "live weather data" not in sent)

# a recipe is never "open notepad"
for msg in ("mere liye ek perfect morning chai ki recipe batao", "\"mere liye ek perfect morning chai ki recipe batao\""):
    r, a, t, sent = chat(msg)
    check(f"recipe: nothing runs ({msg[:20]}...)", not a and r and r[-1]["provider"] == "ollama"
          and "Opening" not in t, (r, a, t[:80]))

# "don't" parts + a question: nothing runs; a conversion is answered instantly
r, a, t, sent = chat("\"YouTube mat kholna aur timer bhi mat lagana, bas itna batao ki 45 minute ke study session mein kitne seconds hote hain?\"")
check("YouTube/timer 'mat' + seconds question: nothing runs, 2,700 seconds", not a and "2,700 seconds" in t, (a, t))
r, a, t, sent = chat("\"Spotify mat kholna, bas ye batao ki 15 minute ka focus timer lagana chahiye ya 25?\"")
check("Spotify 'mat' + which timer is better: nothing runs, the brain answers", not a and r[-1]["provider"] == "ollama", (r, a))
call("/api/keys/openweather", None, "DELETE")
print("All passed" if not FAILED else f"{FAILED} FAILED")
