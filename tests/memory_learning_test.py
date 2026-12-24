"""Memory and learning: remember (English, Hinglish, Devanagari, "remember this" after chatting), no duplicates,
updates, forget, show the exact list; teach phrases; learn from a misunderstanding (with yes/no); light memory."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import os, sys, tempfile
os.environ["EDITH_DATA_DIR"] = tempfile.mkdtemp()
os.environ["EDITH_DRY_ACTIONS"] = "1"
sys.path.insert(0, _ROOT)
from edith_core import actions, learning, storage  # noqa: E402

fails, count = [], 0
def check(name, cond, detail=""):
    global count; count += 1
    if not cond: print(f"FAIL {name} -> {detail}"); fails.append(name)
def kind(t):
    c = actions.detect(t); return (c.kind, c.target) if c else None
def run(t):
    c = actions.detect(t); return actions.execute(c).text if c else None

# ---- remember: phrasings
for t, want in [("remember that my signals lab is on thursday", "my signals lab is on thursday"),
                ("Remember: my roll number is 2023A3PS0001", "my roll number is 2023A3PS0001"),
                ("yaad rakhna ki mera lab thursday ko hai", "mera lab thursday ko hai"),
                ("yaad rakh lo ki mujhe chai pasand hai", "mujhe chai pasand hai"),
                ("note kar lo ki DSA exam 15 jan ko hai", "DSA exam 15 jan ko hai"),
                ("mera birthday 5 march ko hai, yaad rakhna", "mera birthday 5 march ko hai"),
                ("don't forget that I hate mornings", "I hate mornings"),
                ("याद रखना कि मेरा लैब गुरुवार को है", None)]:
    c = actions.detect(t)
    ok = c and c.kind == "remember" and (want is None or c.target.lower() == want.lower())
    check(f"remember: {t!r}", ok and c.target, (c.kind, c.target) if c else None)
for t in ["remember this", "remember that", "yaad rakh lo", "isko yaad rakhna", "ye yaad rakhna", "note kar lo", "save this to memory",
          "please remember this", "remember it", "याद रख लो"]:
    c = actions.detect(t)
    check(f"remember-from-chat: {t!r}", c and c.kind == "remember" and c.extra.get("from_chat"), (c.kind, c.extra) if c else None)
for t in ["remember when we went to goa", "do you remember me", "i forgot my password", "yaad hai kal kya hua tha",
          "what is memory in computers", "remember the time"]:
    c = actions.detect(t)
    check(f"not memory: {t!r}", c is None or c.kind not in ("remember", "forget", "memory", "learn"), (c.kind, c.target) if c else None)

# ---- remember: saving
check("saved", run("remember that my signals lab is on thursday") in ("Noted. I won't forget that.", "Got it, saved to my memory."))
check("not saved twice", run("remember that my signals lab is on Thursday.") == "I already remember that.")
run("remember that my roll number is 2023A3PS0001")
check("a changed fact replaces the old one", run("remember that my roll number is 2023A3PS0002").startswith("Updated"))
facts = storage.memory_facts()
check("only the new roll number is kept", sum("roll number" in f for f in facts) == 1 and "0002" in " ".join(facts), facts)

# ---- show the exact list
for t in ["what do you remember", "what do you remember about me?", "what do you know about me", "tumhe kya yaad hai",
          "meri memory dikhao", "show my memory", "tumhe mere baare mein kya yaad hai"]:
    check(f"show memory: {t!r}", kind(t) == ("memory", "list"), kind(t))
out = run("what do you remember")
check("list shows the exact saved facts, numbered", "1. My signals lab is on thursday." in out and "2. My roll number is 2023A3PS0002." in out, out)

# ---- forget
for t, want in [("forget my signals lab", "my signals lab"), ("forget that my roll number is 123", "my roll number is 123"),
                ("bhool jao ki mera lab thursday ko hai", "mera lab thursday ko hai"), ("mera lab bhool jao", "mera lab"),
                ("delete my roll number from memory", "my roll number"), ("forget that", "that"), ("bhool jao", "that")]:
    check(f"forget: {t!r}", kind(t) == ("forget", want), kind(t))
check("'forget it' alone does nothing risky", kind("forget it") is None or kind("forget it")[0] != "forget")
check("'forget everything' refuses to wipe", kind("forget everything")[0] == "note")
check("forgets the right fact", run("forget my signals lab").startswith("Done, I've forgotten: My signals lab"))
check("asks for nothing that isn't there", "don't have anything like that" in run("forget my bike number"))
run("remember that I like Python")
check("'forget that' undoes the last thing remembered", run("forget that") == "Done, I've forgotten: I like Python.")
run("remember that my physics lab is on monday"); run("remember that my chemistry lab is on friday")
out = run("forget my lab")
check("several match: asks which", "Which one" in out and "physics" in out and "chemistry" in out, out)

# ---- teach phrases
for t, say, means in [("when I say 'gaana rok de', pause music", "gaana rok de", "pause music"),
                      ("when i say lab mode, open google classroom", "lab mode", "open google classroom"),
                      ('when I say "chill" then play music', "chill", "play music"),
                      ("jab main bolu 'andhera karo' to brightness 20 karna", "andhera karo", "brightness 20"),
                      ("jab mai bolu awaaz badha to volume up karna", "awaaz badha", "volume up"),
                      ("learn that yt means open youtube", "yt", "open youtube")]:
    c = actions.detect(t)
    check(f"teach: {t!r}", c and c.kind == "learn" and c.extra.get("say", "").lower() == say and c.extra.get("means", "").lower() == means,
          (c.kind, c.extra) if c else None)
out = run("when I say 'gaana rok de', pause music")
check("taught", out.startswith("Learned! Now “gaana rok de” means “pause music”"), out)
c = actions.detect("gaana rok de")
check("a taught phrase now works", c and c.kind == "media" and c.extra.get("learned"), (c.kind, c.target) if c else None)
c = actions.detect("Gaana rok de yaar!")
check("works with fillers and punctuation", c and c.kind == "media", c and c.kind)
run("jab main bolu 'andhera karo' to brightness 20 karna")
c = actions.detect("andhera karo")
check("Hinglish teaching works", c and c.kind == "brightness", c and (c.kind, c.target))
check("can't tie a phrase to a changing command", "changes each time" in run("when I say 'quick timer', set a timer for 5 minutes"))
out = run("when I say 'jhakaas', I mean awesome")
check("a word meaning goes to memory instead", "jhakaas" in out and any("jhakaas" in f for f in storage.memory_facts()), out)
check("list learned phrases", "gaana rok de" in run("show learned phrases") and kind("tumne kya seekha") == ("memory", "phrases"))
check("forget a phrase", run("forget gaana rok de").startswith("Forgotten") and actions.detect("gaana rok de") is None)
check("teaching can't override built-ins wrongly: normal commands still work", actions.detect("open youtube").kind in ("url", "app"))

# ---- learning from a misunderstanding
class C:  # a stand-in for the command just carried out
    def __init__(s, kind, extra=None): s.kind, s.extra = kind, extra or {}
q = learning.maybe_offer("music band kar yaar", "pause music", C("media"))
check("offer after a misunderstanding", "did you mean this" in q and learning.pending(), q)
check("'haan' answers the offer", kind("haan") == ("learn", "yes"))
check("accepting learns it", run("haan").startswith("Learned!") and actions.detect("music band kar").kind == "media")
q = learning.maybe_offer("bhai kuch karo na", "volume up", C("volume"))
check("'nahi' declines", q and run("nahi").startswith("Okay, I won't"))
check("a declined phrase isn't offered again", learning.maybe_offer("bhai kuch karo na", "volume up", C("volume")) == "")
for prev, cur, k in [("what is the weather like?", "weather", "weather"), ("thanks", "open youtube", "url"),
                     ("tell me a joke", "open youtube", "url"), ("explain recursion to me please now", "pause music", "media"),
                     ("chrome kholo", "open chrome", "app")]:
    learning.clear_offer()
    check(f"no silly offer: {prev!r} → {cur!r}", learning.maybe_offer(prev, cur, C(k)) == "" or prev == "chrome kholo", prev)
check("no offer for commands with details", learning.maybe_offer("timer laga", "set a timer for 5 minutes", C("timer")) == "")
learning.clear_offer()
check("'yes' without an offer is just a normal message", actions.detect("yes") is None or actions.detect("yes").kind != "learn")

# ---- light memory
for i in range(80):
    storage.remember(f"fact number {i} about topic{i} with a few more words to make the list long")
storage.remember("my DSA exam is on 15 January")
m = storage.relevant_memory(storage.load_settings(), "when is my DSA exam?")
check("long memory: only what matters is sent", len(m) <= 1500 and "DSA exam" in m and m.count("\n") + 1 < len(storage.memory_facts()) // 2,
      (len(m), m.count("\n") + 1))
check("short memory: all of it is sent", storage.relevant_memory({"about_me": "- My name is Aarav."}, "hi") == "- My name is Aarav.")
check("learned phrases cost the AI nothing", "gaana" not in m and "andhera" not in m)
print(f"\n{count} checks"); print("All passed" if not fails else f"{len(fails)} FAILED")
