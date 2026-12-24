"""Thinking never shows in the answer, whatever the model: out-loud thinking is caught as it streams and moved to the
hidden box; normal answers are left alone."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import sys
sys.path.insert(0, _ROOT)
from edith_core.providers import guard_thinking  # noqa: E402

fails, count = [], 0
def check(name, cond, detail=""):
    global count; count += 1
    if not cond: print(f"FAIL {name} -> {detail}"); fails.append(name)
def run(pieces):
    out = list(guard_thinking(iter(pieces)))
    text = "".join(t for k, t in out if k == "text"); think = "".join(t for k, t in out if k == "thinking")
    return text, think, [k for k, t in out]
def chunks(s, n=7):
    return [("text", s[i:i + n]) for i in range(0, len(s), n)]

leak = ("Okay, the user asked for run length encoding code. Let me think about how to approach this.\n\n"
        "First, I need to recall what RLE is. Since the user is in ECE at Sunrise College...\n\nWait, maybe another version.")
answer = "\n\nHere's the code:\n\n```python\ndef rle(s):\n    return s\n```"
for name, pieces in [("qwen3 thinking build (close tag only)", chunks(leak + "</think>" + answer)),
                     ("close tag split across pieces", [("text", leak[:50]), ("text", leak[50:] + "</th"), ("text", "ink>" + answer)]),
                     ("with an opening tag", chunks("<think>" + leak + "</think>" + answer, 11))]:
    text, think, kinds = run(pieces)
    check(f"{name}: thinking kept out of the answer", "Okay, the user" not in text and "College" not in text and "</think>" not in text, text[:80])
    check(f"{name}: thinking goes to the hidden box", think.startswith("Okay, the user") and "another version." in think, think[:60])
    check(f"{name}: the answer is all there", text.startswith("Here's the code") and "def rle(s)" in text, text[:60])
for opener in ["Okay, so the user wants", "Alright, let me figure out", "Hmm, the user is asking", "Let me think about this.",
               "We are given a string s.", "The user is asking for", "First, I need to understand", "So the user wants code",
               "Okay, let's tackle this problem step by step.", "I need to figure out what"]:
    text, think, kinds = run(chunks(opener + " More reasoning here about the problem and the approach to take.\n\nAnd more.</think>Final answer."))
    check(f"caught: {opener!r}", think.startswith(opener[:10]) and text == "Final answer.", (text[:40], think[:30]))
for normal in ["Okay! Here's the code for run length encoding:\n\n```python\nprint(1)\n```", "Sure, here's how RLE works: it counts runs.",
               "Run-length encoding (RLE) replaces repeated characters with a count.", "Haan Aarav, yeh raha code:\n\n```python\nx = 1\n```",
               "So, RLE stands for run-length encoding. It is simple.", "Hmm, interesting question! The answer is 5.",
               "Hi Aarav!", "Let me explain how it works: count each run.", "Good evening, Aarav! Your alarm is set for 7 am.",
               "The answer is $x = 2$ or $x = 3$.", "1. First point\n2. Second point"]:
    text, think, kinds = run(chunks(normal))
    check(f"left alone: {normal[:30]!r}", text == normal and not think and "unthink" not in kinds, (text[:40], think[:30], kinds[-2:]))
# out-loud thinking that never says where it ends: shown as the answer after all (nothing is lost)
s = "Okay, let me explain how it works. RLE counts each run of the same character and writes the count first."
text, think, kinds = run(chunks(s))
check("no end marker: everything is still delivered", kinds[-1] == "unthink" and think + text == s, kinds[-3:])
# real thinking from Ollama passes straight through
text, think, kinds = run([("thinking", "Let me think."), ("thinking", " Yes."), ("text", "Okay! Answer.")])
check("Ollama's own thinking channel passes through", think == "Let me think. Yes." and text == "Okay! Answer.", (think, text))
# closing the guard closes the model's stream (Stop works)
closed = []
def model():
    try:
        yield "text", "Okay, the user asked something long. "
        yield "text", "More."
    finally:
        closed.append(True)
g = guard_thinking(model()); next(g, None); g.close()
check("stop closes the model's stream", closed == [True])
print(f"\n{count} checks"); print("All passed" if not fails else f"{len(fails)} FAILED")
