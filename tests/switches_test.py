"""PC control and Chrome tasks switches: clear replies when off, memory still works, no Chrome task when off."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import json, re, urllib.request

BASE = _URL
TOKEN = re.search(r'edith-token" content="([^"]+)"', urllib.request.urlopen(BASE + "/").read().decode()).group(1)
fails = []


def call(path, body=None, method=None, timeout=60):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method or ("POST" if body is not None else "GET"),
                                 headers={"X-Edith-Token": TOKEN, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            t = r.read().decode()
            return [json.loads(l) for l in t.splitlines() if l.strip()] if "ndjson" in r.headers["Content-Type"] else json.loads(t)
    except urllib.error.HTTPError as e:
        return json.loads(e.read())


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {str(detail)[:500]}"))
    if not cond:
        fails.append(name)


def chat(text):
    ev = call("/api/chat", dict(provider="auto", model="llama3.2:3b", messages=[{"role": "user", "content": text}]))
    return ([e for e in ev if e["type"] == "route"], "".join(e.get("text", "") for e in ev if e["type"] == "text"),
            [e for e in ev if e["type"] == "task"])


check("Chrome tasks on by default", call("/api/settings").get("chrome_tasks") is True)
call("/api/settings", {"pc_control": False}, "PUT")
routes, text, _ = chat("open notepad")
check("commands off: clear notice", routes[0]["provider"] == "edith" and "switched off" in text, (routes, text))
routes, text, _ = chat("remember that I like masala chai")
check("commands off: memory still works", "masala chai" in call("/api/settings")["about_me"], text)
routes, text, _ = chat("What is a black hole?")
check("commands off: normal questions still answered", routes[0]["provider"] == "ollama", routes)
call("/api/settings", {"pc_control": True, "chrome_tasks": False}, "PUT")
before = len(call("/api/tasks")["tasks"])
routes, text, tasks = chat("open my physics class in google classroom")
check("Chrome off: opens the site instead", "Chrome tasks are switched off" in text and "Google Classroom" in text, text)
check("Chrome off: no Chrome task started", not tasks and len(call("/api/tasks")["tasks"]) == before, tasks)
routes, text, tasks = chat("in chrome, find the cheapest flight to goa")
check("Chrome off: no site named -> how to turn it on", "Chrome tasks are switched off" in text and not tasks, text)
routes, text, _ = chat("open notepad")
check("Chrome off: apps still open", routes[0]["provider"] == "edith" and "otepad" in text, text)
check("settings reject a non-yes/no value", call("/api/settings", {"chrome_tasks": "maybe"}, "PUT").get("chrome_tasks") is False)
call("/api/settings", {"chrome_tasks": True}, "PUT")
chat("Tell me a fun fact")
body = json.load(open((_TMP + "/mock_last_ollama.json")))
system = json.dumps(body)
check("AI is told never to pretend it did things", "Never say you opened" in system)
print("\n" + ("All passed" if not fails else f"{len(fails)} FAILED: {fails}"))
