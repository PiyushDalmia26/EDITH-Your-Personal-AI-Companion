"""Memory and learning as real conversations through the server."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import json, re, sys, urllib.request
B = _URL
T = re.search(r'edith-token" content="([^"]+)"', urllib.request.urlopen(B + "/").read().decode()).group(1)
fails, count = [], 0
def check(name, cond, detail=""):
    global count; count += 1
    if not cond: print(f"FAIL {name} -> {detail}"); fails.append(name)
def call(path, body=None, method=None):
    req = urllib.request.Request(B + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method or ("POST" if body is not None else "GET"),
                                 headers={"X-Edith-Token": T, "Content-Type": "application/json"})
    t = urllib.request.urlopen(req, timeout=90).read().decode()
    return [json.loads(l) for l in t.splitlines() if l.strip()] if t.startswith('{"type"') else json.loads(t or "{}")
chat = []
def say(text, spoken=False):
    chat.append({"role": "user", "content": text, "images": []})
    ev = call("/api/chat", {"provider": "auto", "model": "llama3.2:3b", "messages": chat, "spoken": spoken})
    reply = "".join(e.get("text", "") for e in ev if e["type"] == "text")
    route = next((e for e in ev if e["type"] == "route"), {})
    chat.append({"role": "assistant", "content": reply, "images": []})
    return reply, route
call("/api/settings", {"about_me": "", "pc_control": True}, "PUT")

# chatting, then "remember this"
r, route = say("my signals lab is on thursday at 2 pm")
check("a statement goes to the AI as normal chat", route.get("provider") != "edith", route)
r, route = say("remember this")
check("'remember this' saves what I just said", route.get("provider") == "edith" and "saved" in r.lower() or "won't forget" in r.lower(), r)
about = call("/api/settings")["about_me"]
check("it's in memory", "My signals lab is on thursday at 2 pm." in about, about)
r, route = say("yaad rakh lo")
check("saying it again doesn't store it twice", r == "I already remember that." and call("/api/settings")["about_me"].count("signals lab") == 1, r)
r, _ = say("what do you remember about me?")
check("shows the exact list", "1. My signals lab is on thursday at 2 pm." in r, r)
r, _ = say("forget that")
check("'forget that' right after undoes it... (last saved was the lab, so it goes)", r.startswith("Done, I've forgotten") and "signals lab" not in call("/api/settings")["about_me"], r)
chat.clear()
r, _ = say("remember this")
check("'remember this' with nothing said asks what", r.startswith("What should I remember?"), r)

# a question first: her short answer is saved
chat.clear()
chat += [{"role": "user", "content": "what is my lab room?", "images": []}, {"role": "assistant", "content": "Your lab room is C-301.", "images": []}]
r, _ = say("remember this")
check("after a question, her short answer is saved", "Your lab room is C-301." in call("/api/settings")["about_me"], call("/api/settings")["about_me"])

# memory reaches the AI, and only what matters once it's long
open((_TMP + "/mock_last_ollama.json"), "w").close() if False else None
chat.clear()
r, _ = say("remember that my roll number is 2023CS0042")
for i in range(60):
    call("/api/settings", {"about_me": call("/api/settings")["about_me"] + f"\n- Fact {i} about topic{i} with some extra words in it."}, "PUT")
say("what's my roll number?")
sent = json.load(open((_TMP + "/mock_last_ollama.json")))["messages"][0]["content"]
check("the related memory reaches the AI", "2023CS0042" in sent)
check("but not all 60 other facts (keeps small models quick)", sent.count("Fact ") < 30, sent.count("Fact "))
call("/api/settings", {"about_me": ""}, "PUT")

# learning from a misunderstanding, as a conversation
chat.clear()
r, route = say("gaana chup karao")
check("she doesn't know this phrase yet: goes to the AI", route.get("provider") != "edith", route)
r, route = say("pause music")
check("said another way, it works, and she offers to remember", route.get("provider") == "edith" and "did you mean this" in r and "gaana chup karao" in r, r)
r, route = say("haan")
check("'haan' teaches her", r.startswith("Learned!"), r)
chat.clear()
r, route = say("gaana chup karao")
check("next time the phrase works straight away", route.get("provider") == "edith" and route.get("model") == "media", (route, r))
r, _ = say("show learned phrases")
check("listed", "gaana chup karao" in r and "pause music" in r, r)

# the offer only waits for the very next message
chat.clear()
say("music ko shant karo"); r, _ = say("pause music")
check("offer made", "did you mean this" in r)
r, route = say("open youtube")
r2, route2 = say("yes")
check("another message in between cancels the offer: 'yes' is just chat", route2.get("provider") != "edith", route2)

# teaching directly, and voice
chat.clear()
r, _ = say("jab main bolu 'padhai shuru' to study session start karna")
check("teach in Hinglish", r.startswith("Learned!"), r)
r, route = say("padhai shuru")
check("taught phrase runs the command", route.get("provider") == "edith" and route.get("model") == "study", (route, r))
say("stop study session")
r, _ = say("forget padhai shuru")
check("forget a phrase", r.startswith("Forgotten"), r)
print(f"\n{count} checks"); print("All passed" if not fails else f"{len(fails)} FAILED")
