"""If the chosen cloud brain fails (e.g. Claude out of credit), EDITH moves on to the next connected one,
in chat and in Chrome tasks. A task that starts on the local brain never moves to the cloud."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import json, re, time, urllib.request

BASE = _URL
MOCK = _MOCK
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


def mock(on):
    urllib.request.urlopen(urllib.request.Request(f"{MOCK}/__mock/anthropic_broke/{'on' if on else 'off'}", data=b"{}", method="POST"))


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {str(detail)[:600]}"))
    if not cond:
        fails.append(name)


def chat(text, provider="auto", **kw):
    ev = call("/api/chat", dict(provider=provider, model="llama3.2:3b", messages=[{"role": "user", "content": text}], **kw))
    return ev, [e["provider"] for e in ev if e["type"] == "route"], "".join(e.get("text", "") for e in ev if e["type"] == "text"), \
        [e["message"] for e in ev if e["type"] == "error"]


def wait_task(task_id, statuses, timeout=60):
    end, t = time.time() + timeout, None
    while time.time() < end:
        t = next((t for t in call("/api/tasks")["tasks"] if t["id"] == task_id), None)
        if t and t["status"] in statuses:
            return t
        time.sleep(0.4)
    return t


# Only Claude connected, and it's out of credit: a clear error, no crash.
call("/api/keys", {"provider": "anthropic", "key": "FAKE-claude-key-for-tests"})
call("/api/settings", {"backup_provider": "anthropic"}, "PUT")
mock(True)
ev, routes, text, errs = chat("Explain quantum tunnelling in depth", force="cloud")
check("only Claude, out of credit: friendly error", routes == ["anthropic"] and errs and "credit" in errs[0].lower(), ev)

# Claude + Gemini, Claude out of credit: Gemini answers instead.
call("/api/keys", {"provider": "gemini", "key": "FAKE-gemini-key-for-tests"})
ev, routes, text, errs = chat("Explain quantum tunnelling in depth", force="cloud")
check("Claude fails -> Gemini answers", routes == ["anthropic", "gemini"] and text and not errs, ev)
check("handoff reason mentions Claude", any("Claude didn't answer" in (e.get("reason") or "") for e in ev if e["type"] == "route"), ev)
acts = [a["text"] for a in call("/api/dashboard")["activity"]][:4]
check("activity feed notes the switch", any("Claude didn't answer" in a for a in acts), acts)

# Claude working again: Claude answers, no Gemini.
mock(False)
ev, routes, text, errs = chat("Explain quantum tunnelling in depth", force="cloud")
check("Claude healthy -> only Claude", routes == ["anthropic"] and text and not errs, ev)

# Image question (local can't see) with Claude broken -> Gemini.
mock(True)
img = {"mime": "image/png", "data": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="}
ev = call("/api/chat", dict(provider="auto", model="llama3.2:3b", messages=[{"role": "user", "content": "what is this?", "images": [img]}]))
routes = [e["provider"] for e in ev if e["type"] == "route"]
check("image escalation falls through to Gemini", routes == ["anthropic", "gemini"] and not [e for e in ev if e["type"] == "error"], ev)

# Chrome task driven by Claude, Claude out of credit -> switches to Gemini and finishes.
ev, routes, text, errs = chat("open the chapter 5 slides from google classroom")
tid = next((e["task_id"] for e in ev if e["type"] == "task"), None)
t = wait_task(tid, ("done", "failed"), 90) if tid else None
steps = [s["text"] for s in (t or {}).get("steps", [])]
check("Chrome task: Claude fails -> switches to Gemini", t and any("Switching to Gemini" in s for s in steps), steps)

# A task on the local brain never moves to the cloud.
call("/api/settings", {"agent_brain": "local"}, "PUT")
from importlib import import_module  # noqa: E402
import sys  # noqa: E402
sys.path.insert(0, _ROOT)
agent = import_module("edith_core.agent")
check("local task never falls back to cloud", agent.next_brain({"models": {}}, {"ollama"}) is None)
call("/api/settings", {"agent_brain": "auto"}, "PUT")
mock(False)

print("\n" + ("All passed" if not fails else f"{len(fails)} FAILED: {fails}"))
