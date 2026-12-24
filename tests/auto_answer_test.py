"""Maths overthinking: wider answer spotting, she answers by herself at the thinking limit, and the write-up is
pointed at the answer her thinking reached most often."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import json, os, re, sys, threading, time, urllib.request
sys.path.insert(0, _ROOT)
os.environ.setdefault("EDITH_DATA_DIR", (_TMP + "/auto_answer_unit"))
from edith_core.assistant import settled_answer, best_answer  # noqa: E402

FAILED = 0
def check(name, cond, detail=""):
    global FAILED
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" -> {detail}"))
    FAILED += 0 if cond else 1

t = ("So the answer is approximately 5000 oscillations. Wait, re-check b = 10^{-5}. So the answer is approximately 5000. "
     "Once more. The answer is about 5000 oscillations.")
check("'answer is approximately 5000' is spotted and settles", settled_answer(t) == "5000", settled_answer(t))
t = "**Answer:** 10,000 s. Hmm. **Answer:** 10000 seconds. Again, the final answer is 10,000."
check("'**Answer:** 10,000 s' counts the same as 10000", settled_answer(t) == "10000", settled_answer(t))
t = "b = 10^{-5}. t = 2m/b = 10,000 s. So the time is 10,000 s. N = t/T = 5000."
check("working values are not taken as answers", settled_answer(t) is None and best_answer(t) is None, best_answer(t))
t = ("The answer is 129/182. Check... the answer is 129/182. Hmm, maybe the answer is 1/2? No. "
     "The probability is 129/182. Actually, let me reconsider, the answer is 1/2.")
check("drifting at the end: the most-reached answer wins", best_answer(t) == "129/182" and settled_answer(t) is None, best_answer(t))
check("one mention is not enough to point at", best_answer("The answer is 42. Let me look again.") is None)
t = "So the answer is (B). That corresponds to option B. Maybe (A)? No, the answer is (B)."
check("option letters still settle", settled_answer(t) == "(B)", settled_answer(t))

B = _URL
T = re.search(r'edith-token" content="([^"]+)"', urllib.request.urlopen(B + "/").read().decode()).group(1)
def call(path, body=None, method=None, timeout=60):
    req = urllib.request.Request(B + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method or ("POST" if body is not None else "GET"),
                                 headers={"Content-Type": "application/json", "X-Edith-Token": T})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode()
def ask(model, text, stop_after=None, press_at=None):
    """Events of one answer. stop_after: give up reading after so many seconds. press_at: press Answer now then."""
    open((_TMP + "/mock_ollama_calls.jsonl"), "w").close()
    events, started = [], time.time()
    req = urllib.request.Request(B + "/api/chat", data=json.dumps(dict(provider="ollama", model=model,
                                 messages=[{"role": "user", "content": text, "images": []}])).encode(),
                                 headers={"Content-Type": "application/json", "X-Edith-Token": T})
    if press_at:
        threading.Timer(press_at, lambda: call("/api/answer_now", {})).start()
    with urllib.request.urlopen(req, timeout=90) as r:
        for line in r:
            if line.strip():
                events.append(json.loads(line))
            if stop_after and time.time() - started > stop_after:
                break
    raw = [json.loads(l) for l in open((_TMP + "/mock_ollama_calls.jsonl")) if "raw_generate" in l]
    return events, raw, time.time() - started
for m in ("qwen3:slowthink", "qwen3:drift"):
    call("/api/ollama/pull", {"model": m})
call("/api/settings", {"provider": "ollama", "auto_answer": True, "think_limit": 180, "ai_commands": False}, "PUT")

# never settles, no answers in its thinking: at the limit she writes her answer by herself
ev, raw, took = ask("qwen3:slowthink", "Find the number of oscillations before the amplitude drops to 1/e.")
settled = [e for e in ev if e["type"] == "settled"]
check("thinking limit reached: she answers by herself", settled and settled[0]["by"] == "time" and took < 15, (settled, round(took, 1)))
check("her answer is written from the thinking", raw and "I've thought about this long enough" in raw[0]["prompt_end"],
      raw and raw[0]["prompt_end"][-200:])
check("an answer arrives", "".join(e.get("text", "") for e in ev if e["type"] == "text").strip(), ev[-3:])

# drifts at the end: the write-up is pointed at the answer reached most often
ev, raw, took = ask("qwen3:drift", "Probability question from the picture.")
settled = [e for e in ev if e["type"] == "settled"]
check("drift: stopped (going in circles, or the cap) with 129/182", settled and settled[0]["by"] in ("time", "loop") and settled[0]["answer"] == "129/182", settled)
check("drift: the write-up must end on 129/182", raw and "The answer I kept getting is 129/182" in raw[0]["prompt_end"]
      and "finish with 129/182" in raw[0]["prompt_end"], raw and raw[0]["prompt_end"][-220:])

# you press Answer now: also pointed at the most-reached answer
ev, raw, took = ask("qwen3:drift", "Probability question again.", press_at=1.2)
settled = [e for e in ev if e["type"] == "settled"]
check("Answer now: by you, with 129/182", settled and settled[0]["by"] == "you" and settled[0]["answer"] == "129/182", settled)
check("Answer now: write-up pointed at 129/182", raw and "129/182" in raw[0]["prompt_end"], raw and raw[0]["prompt_end"][-200:])

# code: once the code is written and she only re-checks it, she writes the answer
from edith_core.assistant import code_written  # noqa: E402
call("/api/ollama/pull", {"model": "qwen3:codewriter"})
check("a written function counts as written code", code_written("def f(x):\n    y = x\n    return y\n" + "Wait, check again. " * 100))
check("no code yet: not written", not code_written("I think I should use two pointers. " * 100))
check("code just written: not yet", not code_written("Hmm.\ndef f(x):\n    y = x\n    return y\n" + "Check. " * 20))
ev, raw, took = ask("qwen3:codewriter", "Write a Python function to reverse a linked list and explain its time complexity")
settled = [e for e in ev if e["type"] == "settled"]
check("code written and re-checked: she writes it up by herself", settled and settled[0]["by"] == "code" and took < 10,
      (settled, round(took, 1)))
check("her answer is written from her thinking", raw and "double-check the edge case" in raw[0]["prompt_end"]
      and "I've thought about this long enough" in raw[0]["prompt_end"], raw and raw[0]["prompt_end"][-200:])

# "don't do it"
for said, reply in [("chrome mat kholo", "Theek hai, nahi karti."), ("don't open youtube", "Okay, I won't.")]:
    t = call("/api/chat", dict(provider="ollama", model="llama3.2:3b", messages=[{"role": "user", "content": said, "images": []}]))
    text = "".join(json.loads(l).get("text", "") for l in t.splitlines() if l.strip() and json.loads(l)["type"] == "text")
    check(f"{said!r}: nothing is opened", text.strip() == reply, text)

# turned off: she keeps thinking past the limit (you're asked instead)
call("/api/settings", {"auto_answer": False}, "PUT")
ev, raw, took = ask("qwen3:slowthink", "Same question, no auto answer.", stop_after=6)
check("auto answer off: no stop at the limit", not [e for e in ev if e["type"] == "settled"] and not raw, [e["type"] for e in ev][-5:])
call("/api/settings", {"auto_answer": True}, "PUT")
s = json.loads(call("/api/settings"))
check("setting is saved", s.get("auto_answer") is True, s.get("auto_answer"))

call("/api/settings", {"models": {"ollama": "llama3.2:3b"}, "provider": "auto"}, "PUT")
print("All passed" if not FAILED else f"{FAILED} FAILED")
