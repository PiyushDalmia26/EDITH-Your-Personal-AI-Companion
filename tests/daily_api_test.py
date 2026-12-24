"""EDITH 2.4 through the running engine: to-do/study/briefing APIs, and screen, clipboard and file questions
handed to a brain (with the picture kept on the laptop when a local model can see).
Run it with tests/run_tests.py."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import json, re, sys, threading, time, urllib.request, urllib.error

BASE = _URL
TOKEN = re.search(r'edith-token" content="([^"]+)"', urllib.request.urlopen(BASE + "/").read().decode()).group(1)
fails, count = [], 0


def call(path, body=None, method=None, timeout=60):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method or ("POST" if body is not None else "GET"),
                                 headers={"X-Edith-Token": TOKEN, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            t = r.read().decode()
            return [json.loads(l) for l in t.splitlines() if l.strip()] if "ndjson" in r.headers["Content-Type"] else json.loads(t)
    except urllib.error.HTTPError as e:
        return dict(json.loads(e.read()), status=e.code)


def check(name, cond, detail=""):
    global count
    count += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {str(detail)[:500]}"))
    if not cond:
        fails.append(name)


def chat(text, history=None, **kw):
    msgs = (history or []) + [{"role": "user", "content": text}]
    ev = call("/api/chat", dict(provider="auto", model="llama3.2:3b", messages=msgs, **kw))
    routes = [e for e in ev if e["type"] == "route"]
    return ev, routes, "".join(e.get("text", "") for e in ev if e["type"] == "text")


events = []
def listen():
    req = urllib.request.Request(BASE + "/api/events", headers={"X-Edith-Token": TOKEN})
    with urllib.request.urlopen(req, timeout=600) as r:
        for line in r:
            if line.strip():
                events.append(json.loads(line))
threading.Thread(target=listen, daemon=True).start()
time.sleep(0.5)

# ---- to-dos
check("to-do list starts empty", call("/api/todos")["items"] == [])
a = call("/api/todos", {"text": "  finish   DSA assignment "})
check("add trims and capitalises", a["ok"] and a["item"]["text"] == "Finish DSA assignment", a)
b = call("/api/todos", {"text": "Buy milk"})["item"]
check("empty to-do refused", call("/api/todos", {"text": "   "}).get("status") == 400)
check("tick via API", call(f"/api/todos/{b['id']}", {"done": True}, "PUT")["item"]["done"] is True)
check("clear finished via API", call("/api/todos/clear-done", {})["removed"] == 1 and len(call("/api/todos")["items"]) == 1)
check("unknown id", call("/api/todos/nope123", {"done": True}, "PUT").get("status") == 404)
time.sleep(0.3)
check("'todos' events reach the window", any(e["type"] == "todos" for e in events), [e["type"] for e in events])
ev, routes, text = chat("add revise signals to my list")
check("chat: to-do added by EDITH herself", routes[0]["provider"] == "edith" and "Revise signals" in text, text)
check("chat: list", "Revise signals" in chat("meri list dikhao")[2])

# ---- study
s = call("/api/study/start", {"minutes": 25, "topic": "Physics"})
check("study start via API", s["ok"] and s["current"]["minutes"] == 25 and s["current"]["topic"] == "Physics", s)
g = call("/api/study")
check("study status has the session and a 7-day chart", g["current"]["phase"] == "focus" and len(g["stats"]["days"]) == 7 and g["now"], g)
check("bad length refused", call("/api/study/start", {"minutes": 999}).get("status") == 400)
check("break via API", call("/api/study/break", {})["ok"] and call("/api/study")["current"]["phase"] == "break")
check("stop via API", call("/api/study/stop", {})["ok"] and call("/api/study")["current"] is None)
ev, routes, text = chat("padhai mode on")
check("chat: Hinglish study start", routes[0]["provider"] == "edith" and "shuru" in text, text)
chat("stop study session")

# ---- briefing
call("/api/settings", {"about_me": "My name is Aarav. I study ECE at Sunrise College."}, "PUT")
brief = call("/api/briefing")["text"]
check("briefing via API", "Aarav" in brief and "Revise signals" in brief, brief)
first = call("/api/briefing/auto", {})["text"]
second = call("/api/briefing/auto", {})["text"]
check("auto briefing once per start", first and second == "", (first, second))
check("briefing choice saved", call("/api/settings", {"briefing_when": "day"}, "PUT")["briefing_when"] == "day"
      and call("/api/settings", {"briefing_when": "sometimes"}, "PUT")["briefing_when"] == "day")
call("/api/settings", {"briefing_when": "start"}, "PUT")
ev, routes, text = chat("good morning")
check("chat: good morning is the briefing", routes[0]["provider"] == "edith" and "Aarav" in text and "Battery" in text, text)
if time.localtime().tm_hour >= 12:
    check("good morning in the afternoon gets teased", "sleepyhead" in text, text)

# ---- settings
st = call("/api/settings", {"daily_greeting": False, "battery_alerts": False, "focus_minutes": 50}, "PUT")
check("new settings saved", st["daily_greeting"] is False and st["battery_alerts"] is False and st["focus_minutes"] == 50, st)
st = call("/api/settings", {"focus_minutes": 7, "daily_greeting": "yes"}, "PUT")
check("bad values ignored", st["focus_minutes"] == 50 and st["daily_greeting"] is False, st)
call("/api/settings", {"daily_greeting": True, "battery_alerts": True, "focus_minutes": 25}, "PUT")

# ---- instant answers and the laptop through chat
for q, want in [("what's 18% gst on 1500", "₹1,770"), ("5 km kitne miles", "3.107"), ("battery kitni hai", "18%"),
                ("status report", "CPU"), ("how many days until christmas", "Christmas")]:
    ev, routes, text = chat(q)
    check(f"chat: {q!r}", routes and routes[0]["provider"] == "edith" and want in text, (routes, text))

# ---- the screen: no local model can see -> Gemini gets the picture
call("/api/keys", {"provider": "gemini", "key": "FAKE-gemini-key-for-tests"})
ev, routes, text = chat("explain my screen")
att = [e for e in ev if e["type"] == "attach"]
check("screen: attach event with a JPEG", att and att[0]["images"] and att[0]["images"][0]["mime"] == "image/jpeg"
      and att[0]["attachments"][0]["name"] == "Your screen", [e["type"] for e in ev])
check("screen: handed to Gemini because the local model can't see", routes and routes[-1]["provider"] == "gemini"
      and "image" in (routes[-1]["reason"] or ""), routes)
last = json.load(open((_TMP + "/mock_last_gemini.json")))
sent = json.dumps(last)
check("Gemini received the screenshot and the question", "inline_data" in sent or "inlineData" in sent, sent[:300])
check("and the note that it's a screenshot", "screenshot of the user's screen" in sent)
# a local model that can see -> the picture stays on the laptop
call("/api/ollama/pull", {"model": "gemma3:4b"}, timeout=60)
ev, routes, text = chat("screen pe kya hai")
check("screen: a local model that can see keeps it local", routes and routes[-1]["provider"] == "ollama" and routes[-1]["model"] == "gemma3:4b", routes)
# follow-up on the same picture: the window keeps it with the question, so it's sent again
hist = [{"role": "user", "content": att[0]["content"], "images": att[0]["images"]}, {"role": "assistant", "content": "It's a TypeError."}]
ev, routes, text = chat("how do i fix it?", hist)
check("follow-up question still has the picture (no new screenshot)", not [e for e in ev if e["type"] == "attach"] and routes[-1]["model"] == "gemma3:4b", routes)

# ---- the clipboard
ev, routes, text = chat("summarize what i copied")
att = [e for e in ev if e["type"] == "attach"]
check("clipboard: attach event with the copied text", att and att[0]["content"].startswith("<clipboard>\nPhotosynthesis"), att)
last = json.load(open((_TMP + "/mock_last_ollama.json")))
check("clipboard text reached the local brain", "Photosynthesis converts light" in json.dumps(last), json.dumps(last)[:300])

# ---- files
ev, routes, text = chat("find my todo notes")
check("chat: file search", routes[0]["provider"] == "edith" and "todo notes.txt" in text, text)
ev, routes, text = chat("summarize 1")
att = [e for e in ev if e["type"] == "attach"]
check("summarize 1 reads the file for the brain", att and '<file name="todo notes.txt">' in att[0]["content"] and routes[-1]["provider"] == "ollama", (att, routes))
ev, routes, text = chat("find my physics notes")
ev, routes, text = chat("summarize 1")
check("unreadable PDF: a clear note, no crash", routes[0]["provider"] == "edith" and ("readable text" in text or "Couldn't read" in text) and not [e for e in ev if e["type"] == "error"], (routes, text))

# ---- "carry out commands" switched off
call("/api/settings", {"pc_control": False}, "PUT")
ev, routes, text = chat("add call mom to my list")
check("switch off: to-dos still work", "Call mom" in text, text)
ev, routes, text = chat("explain my screen")
check("switch off: screen isn't read", "switched off" in text and not [e for e in ev if e["type"] == "attach"], text)
ev, routes, text = chat("find my resume")
check("switch off: files aren't searched", "switched off" in text, text)
call("/api/settings", {"pc_control": True}, "PUT")

# ---- repeating reminders show up in the alarms list
chat("remind me every hour to drink water")
items = call("/api/alarms")["items"]
check("repeating reminder listed with its schedule", items and items[0]["repeat"] == 3600 and items[0]["when"].startswith("every hour"), items)

# ---- Auto mode for the local brain: the right downloaded model for each job
call("/api/keys/gemini", method="DELETE")
for m in ("qwen2.5-coder:7b",):
    call("/api/ollama/pull", {"model": m}, timeout=60)
call("/api/settings", {"models": {"ollama": "auto"}, "local_roles": {"chat": "", "code": "", "reason": "", "vision": ""}}, "PUT")
info = call("/api/localpick")
check("Brains shows what each job uses", info["auto"] and info["roles"]["code"]["model"] == "qwen2.5-coder:7b" and
      info["roles"]["vision"]["model"] == "gemma3:4b" and info["roles"]["reason"]["model"] == "qwen3:4b", info)
def auto_chat(text, images=None, provider="auto", history=None):
    msgs = (history or []) + [{"role": "user", "content": text, "images": images or []}]
    ev = call("/api/chat", dict(provider=provider, model="auto", messages=msgs))
    r = [e for e in ev if e["type"] == "route"]
    return (r[-1]["model"], r[-1].get("job")) if r else (None, None), ev
for text, model, job in [("kya haal hai", "gemma3:4b", "chat"), ("how are you doing today", "llama3.2:3b", "chat"), ("write a python program to reverse a linked list", "qwen2.5-coder:7b", "code"),
                         ("solve x^2 - 5x + 6 = 0", "qwen3:4b", "reason")]:
    got, ev = auto_chat(text)
    check(f"auto: {text!r} -> {model}", got == (model, job), (got, [e for e in ev if e["type"] == "error"]))
img = {"mime": "image/png", "data": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="}
got, ev = auto_chat("what is in this picture?", [img])
check("auto: a picture -> the model that can see", got == ("gemma3:4b", "vision"), got)
got, ev = auto_chat("explain my screen")
check("auto: explain my screen -> the model that can see", got == ("gemma3:4b", "vision"), got)
got, ev = auto_chat("kya haal hai", provider="ollama")
check("auto works in Local-only mode too (Hinglish chat: the stronger Hindi model)", got == ("gemma3:4b", "chat"), got)
call("/api/settings", {"local_roles": {"code": "qwen3:4b"}}, "PUT")
got, ev = auto_chat("why is my code not working")
check("your own choice for a job is used", got == ("qwen3:4b", "code"), got)
call("/api/settings", {"models": {"ollama": "llama3.2:3b"}}, "PUT")
got, ev = auto_chat("why is my code not working")
ev = call("/api/chat", dict(provider="auto", model="llama3.2:3b", messages=[{"role": "user", "content": "why is my code not working"}]))
r = [e for e in ev if e["type"] == "route"][-1]
check("Auto off: your chosen model answers everything", r["model"] == "llama3.2:3b" and not r.get("job"), r)
st = call("/api/settings", {"models": {"ollama": "auto"}}, "PUT")
check("status report mentions Auto", "Auto picks the model" in chat("status report")[2], chat("status report")[2])
call("/api/settings", {"models": {"ollama": "llama3.2:3b"}}, "PUT")

# ---- Local edition: a picture with no seeing model gives a Local-edition tip (no cloud keys mentioned)
sys.path.insert(0, _ROOT)
from edith_core import assistant, providers, storage  # noqa: E402
old = storage.EDITION, storage.CLOUD_PROVIDERS
storage.EDITION, storage.CLOUD_PROVIDERS = "local", ()
try:
    assistant.Turn(lambda e: None, settings=dict(storage.load_settings(), confirm_cloud=False))._escalate(
        None, [], "it needs to look at an image, and the local model can't see", False, False)
    check("Local edition explains", False)
except providers.ProviderError as e:
    check("Local edition: suggests gemma3:4b, not cloud keys", "gemma3:4b" in str(e) and "Gemini" not in str(e), e)
storage.EDITION, storage.CLOUD_PROVIDERS = old

print(f"\n{count} checks")
print("All passed" if not fails else f"{len(fails)} FAILED: {fails}")
