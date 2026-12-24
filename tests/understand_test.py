"""Your own wording for commands: a small local brain turns a request EDITH didn't recognise into one of her commands.
Chat and questions never go to it; hard-to-undo commands ask first; it can never pick a command EDITH doesn't have."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import json, re, sys, urllib.request, urllib.error
sys.path.insert(0, _ROOT)
from edith_core import understand as U  # noqa: E402
fails, count = [], 0
def check(name, cond, detail=""):
    global count; count += 1
    if not cond: print(f"FAIL {name} -> {detail}"); fails.append(name)

# ---- the model's reply, cleaned (no AI needed)
for reply, want in [("volume down", "volume down"), ("Command: volume down.", "volume down"), ("`open youtube`", "open youtube"),
                    ("-> brightness up", "brightness up"), ("NONE", None), ("Command: `NONE`", None), ("none of these", None),
                    ("open <app>", None), ("", None), ("x" * 200, None), ("\n\nvolume up\nextra words", "volume up")]:
    check(f"clean {reply[:20]!r}", U.clean(reply) == want, U.clean(reply))

B = _URL
T = re.search(r'edith-token" content="([^"]+)"', urllib.request.urlopen(B + "/").read().decode()).group(1)
def call(path, body=None, method=None):
    req = urllib.request.Request(B + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method or ("POST" if body is not None else "GET"),
                                 headers={"Content-Type": "application/json", "X-Edith-Token": T})
    with urllib.request.urlopen(req, timeout=60) as r:
        t = r.read().decode()
    return [json.loads(l) for l in t.splitlines() if l.strip()] if t.startswith('{"type"') else json.loads(t or "{}")
def say(text, provider="ollama"):
    open((_TMP + "/mock_ollama_calls.jsonl"), "w").close()
    ev = call("/api/chat", dict(provider=provider, model="auto", messages=[{"role": "user", "content": text, "images": []}]))
    routes = [e for e in ev if e["type"] == "route"]
    reply = "".join(e["text"] for e in ev if e["type"] == "text")
    asked = [json.loads(l) for l in open((_TMP + "/mock_ollama_calls.jsonl")) if U.MARK in l]
    return (routes[-1] if routes else {}), reply, asked
call("/api/settings", {"provider": "ollama", "models": {"ollama": "auto"}, "ai_commands": True, "pc_control": True,
                       "local_roles": {"chat": "llama3.2:3b"}}, "PUT")

# ---- requests she didn't recognise, understood and done straight away
r, text, asked = say("can you make the sound a bit lower")
check("sound a bit lower -> volume down", r.get("model") == "volume" and "understood that as “volume down”" in text, (r, text))
check("asked the small chat brain, quickly", asked and asked[0]["model"] == "llama3.2:3b" and asked[0]["options"]["num_predict"] <= 40
      and asked[0]["options"]["temperature"] == 0, asked and (asked[0]["model"], asked[0]["options"]))
check("the AI step sends only your words, no chat history", asked and len(asked[0]["messages"]) == 2, asked and len(asked[0]["messages"]))
check("offers to remember the wording", "Say “yes” and I'll remember those words" in text, text)
r, text, _ = say("yes")
check("yes: she learns it", r.get("model") == "learn", (r, text))
r, text, asked = say("can you make the sound a bit lower")
check("next time it's instant, no AI", r.get("model") == "volume" and not asked and "understood" not in text, (r, text, len(asked)))
r, text, _ = say("can you put something on for me to watch")
check("something to watch -> open youtube", r.get("model") == "url" and "open youtube" in text, (r, text))
r, text, _ = say("put on some arijit for me")
check("put on some arijit -> youtube search", r.get("model") == "url" and "arijit" in text.lower(), (r, text))
r, text, _ = say("ping me in 10 mins about the laundry")
check("ping me about the laundry -> a 10-minute reminder", r.get("model") == "timer", (r, text))

# ---- chat stays chat: asks for EDITH herself, and rewrites that invent things
r, text, asked = say("Wah, kya mast kaam kiya hai maine... subah se ek line code nahi likha. Kuch motivate kar do yaar, thoda roaster style mein.")
check("motivate / roast me: chat, no command step", r.get("provider") == "ollama" and not asked and "study session" not in text.lower(),
      (r, text[:80], len(asked)))
r, text, asked = say("ek joke sunao")
check("joke sunao: chat", r.get("provider") == "ollama" and not asked, (r, len(asked)))
r, text, asked = say("can you start something for me")
check("a rewrite that invents a study session and '10 minutes' is not used", r.get("provider") == "ollama" and len(asked) == 1
      and "study session started" not in text.lower(), (r, text[:80], len(asked)))
r, text, asked = say("gaana sunao")
check("gaana sunao is still a request", r.get("provider") == "edith" or len(asked) == 1, (r, text[:80], len(asked)))

# ---- hard to undo: asks first
r, text, _ = say("could you shut the laptop for a bit")
check("shut the laptop -> asks before locking", r.get("model") == "understand" and "Did you mean “lock my laptop”?" in text, (r, text))
r, text, _ = say("haan")
check("haan -> locks", r.get("model") == "lock", (r, text))
r, text, _ = say("please open that weird site")
check("an unknown website asks first", "Did you mean “open weird-site.example”?" in text, text)
r, text, _ = say("no")
check("no -> nothing happens", "won't" in text and r.get("model") == "edith", (r, text))
say("could you shut the laptop for a bit")
r, text, _ = say("what is a black hole")
check("moving on forgets the question", r.get("provider") == "ollama", r)
r, text, _ = say("yes")
check("a later yes doesn't lock", r.get("model") != "lock", r)

# ---- never through the AI
r, text, _ = say("please teach yourself this")
check("teaching isn't allowed through it: normal answer", r.get("provider") == "ollama" and r.get("model") != "learn", r)
r, text, _ = say("please do my homework in chrome")
check("Chrome jobs aren't allowed through it", r.get("provider") == "ollama", r)
r, text, _ = say("please do the blank thing")
check("an unfilled template is ignored", r.get("provider") == "ollama", r)

# ---- chat and questions go to EDITH herself, never to this step
for chat in ["i love listening to music", "what is a black hole", "write a python timer program", "how do i set an alarm on my phone",
             "music makes me happy", "tell me a joke about alarms"]:
    r, text, asked = say(chat)
    check(f"chat stays with EDITH: {chat!r}", not asked and r.get("provider") == "ollama", (r, len(asked)))

# ---- commands she already knows don't use it either
r, text, asked = say("volume up")
check("a known command never asks the AI", r.get("model") == "volume" and not asked, (r, len(asked)))

# ---- works in Auto: local first too
r, text, _ = say("please make it a little quieter", provider="auto")
check("Auto: local first understands too", r.get("model") == "volume" and "understood" in text, (r, text))

# ---- follow-ups use the earlier chat
def say_in(history, text):
    open((_TMP + "/mock_ollama_calls.jsonl"), "w").close()
    msgs = [{"role": r, "content": c, "images": []} for r, c in history] + [{"role": "user", "content": text, "images": []}]
    ev = call("/api/chat", dict(provider="ollama", model="auto", messages=msgs))
    routes = [e for e in ev if e["type"] == "route"]
    asked = [json.loads(l) for l in open((_TMP + "/mock_ollama_calls.jsonl")) if U.MARK in l]
    return (routes[-1] if routes else {}), "".join(e["text"] for e in ev if e["type"] == "text"), asked
vol = [("user", "volume up"), ("assistant", "Volume up.")]
r, text, asked = say_in(vol, "thoda aur karo")
check("after volume up, 'thoda aur karo' -> volume up again", r.get("model") == "volume" and "understood that as “volume up”" in text, (r, text))
check("the AI saw the earlier chat", asked and "Earlier in this chat:" in asked[0]["messages"][-1]["content"]
      and "You: volume up" in asked[0]["messages"][-1]["content"], asked and asked[0]["messages"][-1]["content"])
check("a follow-up like that isn't offered for learning (it depends on the chat)", "remember those words" not in text, text)
r, text, _ = say_in(vol, "same for brightness")
check("'same for brightness' -> brightness up", r.get("model") == "brightness", (r, text))
r, text, _ = say_in([("user", "play kesariya on youtube"), ("assistant", "Opening YouTube results for “kesariya”.")], "play that one again")
check("'play that one again' -> kesariya again", r.get("model") == "url" and "kesariya" in text.lower(), (r, text))
r, text, asked = say_in(vol, "what is that")
check("a question after a command still goes to EDITH", not asked and r.get("provider") == "ollama", (r, len(asked)))
r, text, asked = say_in([("user", "tell me about black holes"), ("assistant", "Black holes are...")], "tell me more")
check("'tell me more' after a chat stays with EDITH", not asked and r.get("provider") == "ollama", (r, len(asked)))
long_chat = [("user", "x" * 5000), ("assistant", "y" * 5000)] * 5 + vol
r, text, asked = say_in(long_chat, "thoda aur karo")
check("only a short slice of the chat goes to it", asked and len(asked[0]["messages"][-1]["content"]) < 1400,
      asked and len(asked[0]["messages"][-1]["content"]))
r, text, asked = say_in([("user", 'solve this\n\n<picture_text read_by="q">\nSECRET QUESTION\n</picture_text>'), ("assistant", "Done.")] + vol,
                        "thoda aur karo")
check("picture text never goes to it", asked and "SECRET" not in asked[0]["messages"][-1]["content"], asked and asked[0]["messages"][-1]["content"])

# ---- the switch
call("/api/settings", {"ai_commands": False}, "PUT")
r, text, asked = say("can you put something on for me to watch")
check("switched off: no AI, a normal answer", not asked and r.get("provider") == "ollama", (r, len(asked)))
call("/api/settings", {"ai_commands": True}, "PUT")
check("switch saved", call("/api/settings")["ai_commands"] is True)
acts = call("/api/dashboard")["activity"]
check("it's in the activity log", any("understood" in (a.get("text") or "") for a in acts), acts[:3])
call("/api/learned/forget", {"say": "can you make the sound a bit lower"})
call("/api/settings", {"provider": "auto", "local_roles": {"chat": ""}}, "PUT")
print(f"{count} checks")
print("All passed" if not fails else f"{len(fails)} FAILED")
