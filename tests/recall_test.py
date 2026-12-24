"""Memory across chats: a new chat finds what matters in other chats, and nothing unrelated."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import json, os, sys, tempfile, time
os.environ["EDITH_DATA_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, _ROOT)
from edith_core import recall, storage  # noqa: E402

fails, count = [], 0
def check(name, cond, detail=""):
    global count; count += 1
    if not cond: print(f"FAIL {name} -> {detail}"); fails.append(name)
day = 24 * 3600 * 1000
now = int(time.time() * 1000)
def chat(cid, title, pairs, when):
    msgs = []
    for i, (u, a, prov) in enumerate(pairs):
        msgs.append({"role": "user", "content": u, "ts": when + i})
        msgs.append({"role": "assistant", "content": a, "provider": prov})
    storage.ensure_dirs()
    (storage.CHATS_DIR / f"{cid}.json").write_text(json.dumps({"id": cid, "title": title, "messages": msgs, "updated": when}))
chat("c1", "Roll number", [("my roll number is 2023CS0042 and my hostel is Ganga", "Got it, Aarav! Ganga hostel, nice.", "ollama")], now - 3 * day)
chat("c2", "RLE code", [("write code for run length encoding", "Here's the code:\n```python\ndef rle(s): ...\n```\nIt counts runs of characters.", "ollama"),
                        ("explain step 2", "Step 2 compares each character with the previous one.", "ollama")], now - day)
chat("c3", "Signals lab", [("my signals lab is on thursday at 2 pm in room C-301", "Noted! Thursday 2 pm, C-301.", "ollama")], now - 2 * day)
chat("c4", "Music", [("open youtube", "Opening YouTube.", "edith"), ("tell me a joke", "Why did the capacitor break up? It couldn't handle the charge!", "ollama")], now - 5 * day)
chat("c5", "Physics doubt", [("what is the moment of inertia of a ring?", "For a thin ring about its axis, I = MR².", "ollama")], now - 4 * day)

r = recall.search("what's my roll number?")
check("finds a fact from another chat", "2023CS0042" in r and "Ganga" in r, r)
r = recall.search("which hostel am i in")
check("finds it from a different word in the same message", "Ganga" in r, r)
r = recall.search("where is my signals lab?")
check("finds the lab room", "C-301" in r, r)
r = recall.search("can you explain the run length encoding code again?")
check("finds the earlier code chat (without pasting the code)", "run length encoding" in r and "def rle" not in r, r)
r = recall.search("what did we talk about yesterday?")
check("'yesterday' lists recent chats", "Your recent chats" in r and "RLE code" in r, r)
r = recall.search("kal humne kya baat ki thi")
check("Hinglish 'kal' works too", "Your recent chats" in r, r)
for q in ["tell me a joke about cats", "what is the capital of france", "hi", "how are you", "open chrome", "explain recursion",
          "what is the moment of force"]:
    r = recall.search(q)
    check(f"nothing unrelated for {q!r}", r == "" or (q == "tell me a joke about cats" and "joke" in r), r)
r = recall.search("moment of inertia of a ring")
check("a physics answer from another chat", "MR²" in r, r)
r = recall.search("open youtube please")
check("command replies aren't recalled", "Opening YouTube" not in r, r)
cur = [{"role": "user", "content": "my roll number is 2023CS0042 and my hostel is Ganga"}]
r = recall.search("what's my roll number?", current=cur)
check("doesn't repeat this conversation's own messages", "2023CS0042" not in r, r)
check("short: a few pieces at most", len(recall.search("roll number hostel signals lab thursday encoding")) <= recall.BUDGET + 200)
# the index updates when chats change, and forgets deleted ones
chat("c6", "Exam", [("my DSA exam is on 15 january", "All the best! 15 January.", "ollama")], now)
check("a new chat is searchable at once", "15 january" in recall.search("when is my DSA exam").lower())
(storage.CHATS_DIR / "c6.json").unlink()
check("a deleted chat is gone from memory", recall.search("when is my DSA exam") == "")
# who may see it
check("default: local brains only", recall.allowed({}, "ollama") and not recall.allowed({}, "anthropic"))
check("'all' lets cloud brains use it", recall.allowed({"chat_recall": "all"}, "gemini"))
check("'off' turns it off", not recall.allowed({"chat_recall": "off"}, "ollama"))
# speed with many chats
for i in range(300):
    chat(f"x{i}", f"Chat {i}", [(f"question {i} about topic{i} and things", f"answer {i} with some words about topic{i}", "ollama")] * 5, now - i * 1000)
t0 = time.time(); recall.search("roll number"); first = time.time() - t0
t0 = time.time(); recall.search("signals lab room"); again = time.time() - t0
print(f"   300 chats: first search {first*1000:.0f} ms (builds the index), next {again*1000:.0f} ms")
check("fast enough with 300 chats", again < 0.5, again)
print(f"\n{count} checks"); print("All passed" if not fails else f"{len(fails)} FAILED")
