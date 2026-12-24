"""Brains handing over to each other: a thinking picture reader still copies the question out for the maths brain,
only one local brain stays in RAM, and a brain that keeps re-checking the same answer is stopped and writes it up
(by itself, or when you press "Answer now")."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import base64, json, re, sys, threading, time, urllib.request, urllib.error
sys.path.insert(0, _ROOT)
from edith_core.assistant import settled_answer as S  # noqa: E402

fails, count = [], 0
def check(name, cond, detail=""):
    global count; count += 1
    if not cond: print(f"FAIL {name} -> {detail}"); fails.append(name)

# ---- when is an answer "settled"? (no AI needed)
for name, text, want in [
    ("a real loop", "Setup... " + "So the answer is (B). Wait, let me double-check the minimum. " * 3, "(B)"),
    ("checking options isn't settling", "Check option (A): no. Is the answer (B)? Option (C) is wrong. Option (D) is wrong.", None),
    ("changing her mind isn't settling", "the answer is (B). the answer is (B). Wait, no, the answer is (C). Hmm, the answer is (C).", None),
    ("changed, then settled on the new one", "the answer is (B). the answer is (B). Actually the answer is (C). So (C). Yes, the correct option is C.", "(C)"),
    ("part of an expression isn't a number answer", "the answer is 3(e-1)/e. the answer is 3 \\cdot e. answer is 3 * 2", None),
    ("integer answers", "So the answer is 4. Let me verify. The answer is 4. Double-check: final answer is 4.", "4"),
    ("decimals", "answer is 2.5. answer is 2.5, answer is 2.5", "2.5"),
    ("boxed letters", "\\boxed{B} wait... \\boxed{(B)} hmm \\boxed{ B }", "(B)"),
    ("boxed expressions", "\\boxed{3\\left(\\frac{e-1}{e}\\right)} x \\boxed{3\\left( \\frac{e-1}{e} \\right)} y \\boxed{3(\\frac{e-1}{e})}", "3((e-1)/(e))"),
    ("questions aren't answers", "Is the answer (B)? Could the answer be (B)? Maybe the answer is (B)? ", None),
    ("the word 'a' isn't option A", "the answer is a function. the answer is a bit off. the answer is a", None),
    ("twice isn't enough", "the answer is (B). the answer is (B).", None),
    ("letter and boxed together", "the answer is (B). \\boxed{B}. So (B).", "(B)"),
    ("Qwen's own wording", "the minimum is 3(e-1)/e, which corresponds to option B. Let me verify... yes, that's option (B). "
                           "Double-check once more: so it's option B.", "(B)"),
    ("asking which option", "Which option is it? Does this match option B? Is it option (B)? that's option B?", None),
    ("fractions: 1290/1820, 129/182 and \\frac{129}{182} are one answer", "So the probability is 1290/1820 = 129/182. Wait, let me recheck. "
     "Yes, the probability is 129/182. Hmm, verify C(10,7) = 120... so the required probability = \\frac{129}{182}.", "129/182"),
    ("fraction plus boxed", "the answer is 129/182. \\boxed{\\frac{129}{182}} hmm. answer is \\dfrac{1290}{1820}", "129/182"),
    ("a fraction inside an expression isn't an answer", "the answer is 1/2 + x. the answer is 1/2 * 3. the answer is 1/2 (e - 1)", None),
    ("different fractions aren't settled", "the probability is 1/2. the probability is 1/3. the probability is 1/4", None),
    ("an event's probability isn't the answer", "the probability of A is 1/2. probability of B is 1/2, the probability of C is 1/2", None),
    ("a full stop ends the answer", "the answer is 4. (Let me verify.) the answer is 4. \\text{ok} the answer is 4.", "4"),
    ("Hinglish-free plain approaches", "Approach 1: trying something else.\n" * 100, None)]:
    check(f"settled: {name}", S(text) == want, S(text))

B = _URL
T = re.search(r'edith-token" content="([^"]+)"', urllib.request.urlopen(B + "/").read().decode()).group(1)
def call(path, body=None, method=None, timeout=120, token=True):
    req = urllib.request.Request(B + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method or ("POST" if body is not None else "GET"),
                                 headers={"Content-Type": "application/json", **({"X-Edith-Token": T} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            t = r.read().decode()
    except urllib.error.HTTPError as e:
        return {"status": e.code}
    return [json.loads(l) for l in t.splitlines() if l.strip()] if t.startswith('{"type"') else json.loads(t or "{}")
def log():
    return [json.loads(l) for l in open((_TMP + "/mock_ollama_calls.jsonl")) if l.strip()]
def chat(text, provider="ollama", model="auto", images=()):
    open((_TMP + "/mock_ollama_calls.jsonl"), "w").close()
    return call("/api/chat", dict(provider=provider, model=model, messages=[{"role": "user", "content": text, "images": list(images)}]))
for m in ("qwen3-vl:4b", "qwen3-loop:4b", "deepseek-r1-loop:7b", "qwen3-slowthink:4b"):
    urllib.request.urlopen(urllib.request.Request(B + "/api/ollama/pull", data=json.dumps({"model": m}).encode(), method="POST",
                           headers={"X-Edith-Token": T, "Content-Type": "application/json"}), timeout=60).read()
call("/api/settings", {"provider": "ollama", "models": {"ollama": "auto"}, "one_brain": True,
                       "local_roles": {"chat": "llama3.2:3b", "code": "", "reason": "qwen3:4b", "vision": ""}}, "PUT")

# ---- 1. a reader that always thinks (the plain qwen3-vl:4b) still copies the question out and hands it over
img = {"mime": "image/png", "data": base64.b64encode(b"\x89PNG QUESTION").decode()}
ev = chat("solve this", images=[img])
reads = [e for e in ev if e["type"] == "read"]
routes = [e for e in ev if e["type"] == "route"]
reader = [c for c in log() if "messages" in c and "You are EDITH's eyes" in c["messages"][0]["content"]]
check("the thinking reader (qwen3-vl:4b) reads the picture", reader and reader[0]["model"] == "qwen3-vl:4b", [c.get("model") for c in reader])
check("it gets room to think and still copy the question", reader and reader[0]["options"]["num_predict"] >= 5000, reader and reader[0]["options"])
check("it's told to think about reading, not solving", reader and "Think only about reading" in reader[0]["messages"][-1]["content"])
check("the question is copied out", any(r["stage"] == "done" and "incline" in r["text"] for r in reads), reads)
check("and the maths brain (qwen3:4b) solves it", routes and routes[-1]["model"] == "qwen3:4b", routes)

# ---- 2. one brain in RAM: switching brains unloads the one before
chat("hi edith, how was your day")
ev = chat("solve x^2 - 5x + 6 = 0 step by step")
calls = log()
order = [("unload", c["unload"]) if "unload" in c else ("chat", c["model"]) for c in calls if "unload" in c or "messages" in c]
check("before the maths brain starts, the chat brain is unloaded", ("unload", "llama3.2:3b") in order and
      order.index(("unload", "llama3.2:3b")) < order.index(("chat", "qwen3:4b")), order)
ev = chat("solve x^2 - 7x + 12 = 0")
check("the same brain again isn't unloaded", not [c for c in log() if "unload" in c], log())
call("/api/settings", {"one_brain": False}, "PUT")
chat("hey, tell me a fun fact")
check("with the switch off, nothing is unloaded", not [c for c in log() if "unload" in c], log())
call("/api/settings", {"one_brain": True}, "PUT")
check("the switch is saved", call("/api/settings")["one_brain"] is True)

# ---- 3. a Qwen brain that keeps re-checking the same answer is stopped and writes it up
t0 = time.time()
ev = chat("find the minimum of g(x)", model="qwen3-loop:4b")
took = time.time() - t0
settled = [e for e in ev if e["type"] == "settled"]
text = "".join(e["text"] for e in ev if e["type"] == "text")
calls = log()
raw = [c for c in calls if "raw_generate" in c]
check("EDITH notices she keeps arriving at (B)", settled and settled[0]["by"] == "auto" and settled[0]["answer"] == "(B)", settled)
check("her thinking is stopped early", any("stopped_loop" in c and c["at"] < 590 for c in calls) and took < 11, (took, [c for c in calls if "stopped_loop" in c]))
check("she carries on right after her own thinking", raw and raw[0]["raw_generate"] == "qwen3-loop:4b"
      and raw[0]["prompt_start"].startswith("<|im_start|>system") and raw[0]["prompt_end"].endswith("</think>\n\n")
      and "So the answer is (B)" in raw[0]["prompt_end"], raw and raw[0]["prompt_end"][-200:])
check("and writes the answer", text.startswith("**Answer: (B)**"), text)
check("the stop comes after her thinking, before the answer", [e["type"] for e in ev].index("settled") < [e["type"] for e in ev].index("text"))
acts = call("/api/dashboard")["activity"]
check("it's in the activity log", any("kept re-checking (B)" in (a.get("text") or "") for a in acts), acts[:3])

# ---- 4. other model families (DeepSeek-R1): asked again with their thinking, told to stop checking
ev = chat("find the minimum of g(x)", model="deepseek-r1-loop:7b")
again = [c for c in log() if "messages" in c and "<your_thinking>" in c["messages"][-1]["content"]]
check("DeepSeek: asked again with its own thinking", again and "Stop checking now" in again[0]["messages"][-1]["content"]
      and "So the answer is (B)" in again[0]["messages"][-1]["content"], again and again[0]["messages"][-1]["content"][:120])
check("DeepSeek: writes the answer", "".join(e["text"] for e in ev if e["type"] == "text").startswith("**Answer: (B)**"))

# ---- 5. "Answer now": you decide she's thought enough
check("Answer now needs EDITH's window", call("/api/answer_now", {}, token=False).get("status") == 401)
check("Answer now with nothing thinking does nothing", call("/api/answer_now", {}) == {"ok": False})
box = {}
th = threading.Thread(target=lambda: box.update(ev=chat("prove this inequality", model="qwen3-slowthink:4b")))
t0 = time.time(); th.start(); time.sleep(2.0)
check("Answer now reaches her while she's thinking", call("/api/answer_now", {}) == {"ok": True})
th.join(30); took = time.time() - t0
ev = box.get("ev") or []
settled = [e for e in ev if e["type"] == "settled"]
check("she stops thinking and answers", settled and settled[0]["by"] == "you" and took < 8, (settled, round(took, 1)))
check("with what she had thought so far", any("raw_generate" in c and "Approach 0" in c["prompt_end"] + c["prompt_start"] or
      "raw_generate" in c and "Approach" in c["prompt_end"] for c in log()))
check("a slow thinker who isn't repeating an answer isn't cut off by EDITH", not [e for e in ev if e["type"] == "settled" and e["by"] == "auto"])

# ---- 6. the same in "Auto: local first" (Hybrid), where most answers come from
for mode in ("auto",):
    ev = chat("find the minimum of g(x)", provider=mode, model="qwen3-loop:4b")
    settled = [e for e in ev if e["type"] == "settled"]
    text = "".join(e["text"] for e in ev if e["type"] == "text")
    check(f"{mode}: EDITH stops the re-checking", settled and settled[0]["answer"] == "(B)", [e["type"] for e in ev][-6:])
    check(f"{mode}: and she writes the answer", "Answer: (B)" in text, text)
    check(f"{mode}: her looping thinking was cut off", any("stopped_loop" in c for c in log()))
    box = {}
    th = threading.Thread(target=lambda: box.update(ev=chat("prove this inequality", provider=mode, model="qwen3-slowthink:4b")))
    t0 = time.time(); th.start(); time.sleep(2.0)
    check(f"{mode}: Answer now reaches her", call("/api/answer_now", {}) == {"ok": True})
    th.join(30)
    ev = box.get("ev") or []
    check(f"{mode}: Answer now works", [e for e in ev if e["type"] == "settled" and e["by"] == "you"] and time.time() - t0 < 8
          and "Answer: (B)" in "".join(e["text"] for e in ev if e["type"] == "text"), [e["type"] for e in ev][-6:])
check("once she's answering, Answer now has nothing to stop", call("/api/answer_now", {}) == {"ok": False})

call("/api/settings", {"provider": "auto", "local_roles": {"chat": "", "reason": "", "vision": ""}}, "PUT")
print(f"{count} checks")
print("All passed" if not fails else f"{len(fails)} FAILED")
