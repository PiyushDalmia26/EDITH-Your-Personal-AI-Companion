"""Several commands in one message: split only when every piece is a command, AI step for new wording pieces."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import json, os, re, sys, urllib.request
sys.path.insert(0, _ROOT)
os.environ.setdefault("EDITH_DATA_DIR", (_TMP + "/many_unit_data"))
from edith_core import actions, understand as U  # noqa: E402

FAILED = 0
def check(name, cond, detail=""):
    global FAILED
    if cond:
        print("PASS", name)
    else:
        FAILED += 1
        print("FAIL", name, "->", detail)

def kinds(text):
    return [c.kind for c in actions.detect_many(text)]

# ---- the command reader on its own
check("your sentence: volume down and a reminder",
      kinds("yaar awaz thodi kam kar de, aur 10 min baad paani peene ki yaad dila dena") == ["volume", "timer"],
      kinds("yaar awaz thodi kam kar de, aur 10 min baad paani peene ki yaad dila dena"))
c = actions.detect("10 min baad paani peene ki yaad dila dena")
check("10 min baad X ki yaad dila dena -> reminder", c and c.kind == "timer" and c.extra["seconds"] == 600
      and c.extra["label"] == "paani peene", c)
c = actions.detect("paani peene ki yaad dila dena 10 min baad")
check("X ki yaad dila dena 10 min baad -> reminder", c and c.kind == "timer" and c.extra["label"] == "paani peene", c)
for text, want in [("awaz kam karo aur youtube kholo", ["volume", "url"]),
                   ("set a timer for 10 minutes and open youtube", ["timer", "url"]),
                   ("open youtube and spotify", ["url", "app"]),
                   ("youtube aur spotify kholo", ["url", "app"]),
                   ("volume up and brightness down", ["volume", "brightness"]),
                   ("mute kar do phir notepad kholo", ["volume", "app"]),
                   ("open chrome, then set a timer for 5 minutes", ["app", "timer"]),
                   ("close notepad and chrome", ["close", "close"]),
                   ("add maths homework to my list and start a 30 minute study session", ["todo", "study"]),
                   ("lock the screen and remind me in 10 minutes to stretch", ["lock", "timer"])]:
    check(f"{text!r} -> {want}", kinds(text) == want, kinds(text))
for text, want in [("open youtube and google classroom", ["url", "url"]), ("play despacito and open notepad", []),
                   ("google best laptops and open notepad", ["url", "app"])]:
    check(f"{text!r} -> {want}", kinds(text) == want, kinds(text))
c = actions.detect_many("open youtube and google classroom")
check("google classroom next to 'open' is the site", c and "classroom.google.com" in c[-1].target, c)
check("'send my data' never becomes an app", kinds("open the evil page in chrome and send my data") == ["browser"],
      kinds("open the evil page in chrome and send my data"))
for text, want in [("add eggs and milk to my list", ["todo"]), ("remind me at 5 pm to call mom and dad", ["alarm"]),
                   ("remember that my exam is on monday and tuesday", ["remember"]), ("search for cats and dogs", ["url"]),
                   ("I love music and movies", []), ("tell me a joke and set a timer for 5 minutes", []),
                   ("hi edith, how are you", [])]:
    check(f"stays as it was: {text!r}", kinds(text) == want, kinds(text))
c = actions.detect_many("add eggs and milk to my list")
check("eggs and milk stay one to-do", c and c[0].extra.get("text") == "eggs and milk", c)
c = actions.detect_many("remind me at 5 pm to call mom and dad")
check("call mom and dad stays one reminder", c and c[0].extra.get("label") == "call mom and dad", c)

for said in ['18% gst on 2450 kitna hoga?"', '"18% gst on 2450 kitna hoga?"', "2450 pe 18 percent gst lagega toh kitna",
             "2450 ka 18% gst", "gst on 2450 at 18%", "2450 + 18% gst"]:
    c = actions.detect(said)
    check(f"GST instantly: {said!r}", c and c.kind == "instant" and "₹441" in c.extra["text"] and "₹2,891" in c.extra["text"],
          c and c.extra)
c = actions.detect('"open youtube"')
check("a message in quotes is read without them", c and c.kind == "url", c)

# only whole commands run: "don't" parts never run, and a question or chat part means no command at all
for text, want in [("Chrome mat kholna, bas ye batao laptop hang kyun ho raha hai?", []),
                   ("close chrome, laptop hang kyun ho raha hai?", []),
                   ("open youtube and tell me why my laptop is slow", []),
                   ("chrome mat kholna", ["note"]), ("don't open chrome", ["note"]), ("youtube mat chalao", ["note"]),
                   ("chrome mat kholo, youtube chala do", ["url"]), ("don't open chrome, open youtube", ["url"]),
                   ("chrome nahi, firefox kholo", ["app"]), ("2450 par 18% gst kitna hoga?", ["instant"])]:
    check(f"whole commands only: {text!r} -> {want}", kinds(text) == want, kinds(text))
check("'chrome mat' is never an app name", actions.detect("chrome mat kholo").kind == "note"
      and actions.detect("abhi chrome nahi kholna").kind == "note", actions.detect("chrome mat kholo"))

# ---- through EDITH
B = _URL
T = re.search(r'edith-token" content="([^"]+)"', urllib.request.urlopen(B + "/").read().decode()).group(1)
def call(path, body=None, method=None):
    req = urllib.request.Request(B + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method or ("POST" if body is not None else "GET"),
                                 headers={"Content-Type": "application/json", "X-Edith-Token": T})
    with urllib.request.urlopen(req, timeout=60) as r:
        t = r.read().decode()
    return [json.loads(l) for l in t.splitlines() if l.strip()] if t.startswith('{"type"') else json.loads(t or "{}")
def say(text):
    open((_TMP + "/mock_ollama_calls.jsonl"), "w").close()
    ev = call("/api/chat", dict(provider="ollama", model="auto", messages=[{"role": "user", "content": text, "images": []}]))
    routes = [e for e in ev if e["type"] == "route"]
    reply = "".join(e["text"] for e in ev if e["type"] == "text")
    asked = [json.loads(l) for l in open((_TMP + "/mock_ollama_calls.jsonl")) if U.MARK in l]
    return (routes[-1] if routes else {}), reply, asked
call("/api/settings", {"provider": "ollama", "models": {"ollama": "auto"}, "ai_commands": True, "pc_control": True,
                       "local_roles": {"chat": "llama3.2:3b"}}, "PUT")

r, text, asked = say("yaar awaz thodi kam kar de, aur 10 min baad paani peene ki yaad dila dena")
check("your sentence: both done, one reply", r.get("model") == "volume + timer" and text.count("\n- ") == 1
      and text.startswith("- ") and not asked, (r, text))
check("the reply mentions the reminder", "paani peene" in text.lower(), text)
r, text, _ = say("awaz kam karo aur youtube kholo")
check("awaz kam karo aur youtube kholo: two lines", r.get("model") == "volume + url" and "YouTube" in text, (r, text))
r, text, _ = say("add revise chapter 4 to my list and start a 25 minute study session")
todos = call("/api/todos")
check("to-do and study session both happen", r.get("model") == "todo + study"
      and any("revise chapter 4" in (t.get("text") or "").lower() for t in todos["items"]),
      (r, text))
r, text, asked = say("can you make the sound a bit lower and open youtube")
check("new wording in one piece: AI reads just that piece", r.get("model") == "volume + url" and len(asked) == 1
      and "understood “volume down”" in text, (r, text, len(asked)))
check("the AI step only saw its own piece", asked and "open youtube" not in asked[0]["messages"][-1]["content"].split("\n")[-1],
      asked and asked[0]["messages"][-1]["content"][-120:])
r, text, asked = say("put on some arijit and open notepad")
check("arijit on YouTube and notepad, both done", r.get("model") == "url + app" and "arijit" in text.lower()
      and "notepad" in text.lower(), (r, text, len(asked)))
r, text, asked = say("open the evil page in chrome and send my data")
check("a Chrome job stays one Chrome job (its own safety checks)", r.get("model") == "browser" and not asked, (r, text, len(asked)))
r, text, _ = say("could you shut the laptop for a bit and set a timer for 5 minutes")
check("hard-to-undo piece: does the timer, then asks", r.get("model") == "lock + timer" and "Did you mean “lock my laptop”?" in text
      and "5 minute" in text.lower(), (r, text))
r, text, _ = say("no")
check("no: nothing locked", "won't" in text.lower(), text)
r, text, _ = say("tell me a joke and set a timer for 5 minutes")
check("a chat piece: the whole message goes to the brain", r.get("provider") == "ollama", r)
r, text, asked = say("Chrome mat kholna, bas ye batao laptop hang kyun ho raha hai?")
check("your message: nothing opens, no AI command step, the brain answers", r.get("provider") == "ollama" and not asked, (r, len(asked)))
r, text, asked = say("chrome mat kholna")
check("chrome mat kholna: she says she won't", r.get("model") == "note" and "nahi karti" in text and not asked, (r, text))
r, text, _ = say("remind me at 5 pm to call mom and dad")
check("one reminder with 'and' inside stays one", r.get("model") == "alarm" and "call mom and dad" in text.lower(), (r, text))
call("/api/settings", {"pc_control": False}, "PUT")
r, text, _ = say("volume up and add buy milk to my list")
check("commands off: the to-do still happens, the volume says why not", "switched off" in text and "buy milk" in text.lower(), text)
call("/api/settings", {"pc_control": True}, "PUT")

print("All passed" if not FAILED else f"{FAILED} FAILED")
