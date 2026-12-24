"""A picture of a question: the model that can see reads it out, then the maths (or code) model solves it.
Photos go straight to the seeing model. Runs against the real server with the test Ollama."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import base64, json, os, re, sys, time, urllib.request
sys.path.insert(0, _ROOT)
from edith_core import localpick as L  # noqa: E402

fails, count = [], 0
def check(name, cond, detail=""):
    global count; count += 1
    if not cond: print(f"FAIL {name} -> {detail}"); fails.append(name)

# ---- what does the user want done with the picture?
for text, want in [("", "maybe"), ("solve this", "solve"), ("isko solve karo", "solve"), ("jee adv ka sawal hai", "solve"),
                   ("Q.14", "solve"), ("which option is correct", "solve"), ("find the current through R2", "solve"),
                   ("why is this code failing", "solve"), ("explain this", "maybe"), ("ye kya hai", "maybe"), ("help", "maybe"),
                   ("describe this photo", "look"), ("who is this", "look"), ("read this", "look"), ("which car is this", "look"),
                   ("what breed is this dog and how big will it get when it grows up", "look"),
                   ("[EDITH took a screenshot of the user's screen just now. It's attached.]\n\nexplain my screen", "maybe"),
                   ("[EDITH took a screenshot of the user's screen just now. It's attached.]\n\nsolve the question on my screen", "solve")]:
    check(f"picture_task({text[-30:]!r}) = {want}", L.picture_task(text) == want, L.picture_task(text))
read_q = {"role": "user", "images": [{"mime": "image/png", "data": "x"}],
          "content": 'solve\n\n<picture_text read_by="gemma3:4b">\nA block of mass $2$ kg... find its acceleration\n</picture_text>'}
check("a picture already read is not 'unread'", not L.unread_picture(read_q) and L.unread_picture(dict(read_q, content="solve")))
check("follow-up to a read question stays with the maths brain",
      L.classify([read_q, {"role": "assistant", "content": "a = 5"}, {"role": "user", "content": "explain step 2", "images": []}])[0] == "reason")
check("follow-up to an unread photo keeps the seeing brain",
      L.classify([dict(read_q, content="what is this"), {"role": "assistant", "content": "a cat"}, {"role": "user", "content": "explain it more", "images": []}])[0] == "vision")
check("code read from a picture goes to the coder", L.solver_job("```python\nnums = [1]\nprint(nums[3])\n```\nIndexError: list index out of range") == "code")
check("physics read from a picture goes to the maths brain", L.solver_job("A block of mass 2 kg slides down a smooth incline. Find a.") == "reason")

# ---- through the server
B = _URL
T = re.search(r'edith-token" content="([^"]+)"', urllib.request.urlopen(B + "/").read().decode()).group(1)
def call(path, body=None, method=None, timeout=120):
    req = urllib.request.Request(B + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method or ("POST" if body is not None else "GET"),
                                 headers={"X-Edith-Token": T, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        t = r.read().decode()
    return [json.loads(l) for l in t.splitlines() if l.strip()] if t.startswith('{"type"') else json.loads(t or "{}")
for m in ("gemma3:4b", "qwen2.5-coder:7b"):
    call("/api/ollama/pull", {"model": m}, timeout=60)
call("/api/settings", {"models": {"ollama": "auto"}, "local_roles": {"chat": "", "code": "", "reason": "", "vision": ""}}, "PUT")

def img(marker):
    return {"mime": "image/png", "data": base64.b64encode(b"\x89PNG fake picture " + marker).decode()}
UNLOADS = []
def ask(text, images=(), history=(), provider="auto", model="auto"):
    open((_TMP + "/mock_ollama_calls.jsonl"), "w").close()
    ev = call("/api/chat", dict(provider=provider, model=model, messages=list(history) + [{"role": "user", "content": text, "images": list(images)}]))
    time.sleep(0.3)                               # the reader is unloaded in the background
    lines = [json.loads(l) for l in open((_TMP + "/mock_ollama_calls.jsonl")) if l.strip()]
    calls = [c for c in lines if "unload" not in c]
    UNLOADS[:] = [c["unload"] for c in lines if "unload" in c]
    routes = [e for e in ev if e["type"] == "route"]
    reads = [e for e in ev if e["type"] == "read"]
    errs = [e for e in ev if e["type"] == "error"]
    return ev, calls, routes, reads, errs

# a JEE question in a picture
ev, calls, routes, reads, errs = ask("solve this", [img(b"QUESTION")])
check("question: the seeing model reads it", reads and reads[0]["stage"] == "start" and reads[0]["model"] == "gemma3:4b"
      and reads[-1]["stage"] == "done" and "incline" in reads[-1]["text"] and not reads[-1]["text"].startswith("QUESTION"), reads)
check("question: two local calls, reader then solver", [c["model"] for c in calls] == ["gemma3:4b", "qwen3:4b"], [c["model"] for c in calls])
check("question: the reader got the picture and the read-only instructions",
      calls and calls[0]["messages"][-1].get("images") and "Do not solve" in calls[0]["messages"][0]["content"]
      and calls[0]["options"]["temperature"] == 0.1 and calls[0]["options"].get("num_predict") == 1500)
solver = calls[-1] if calls else {}
last = solver.get("messages", [{}])[-1]
check("question: the maths model got the question as text, without the picture",
      "<picture_text" in last.get("content", "") and "incline" in last.get("content", "") and not last.get("images"), last)
check("question: the answer is credited to the maths model", routes and routes[-1]["model"] == "qwen3:4b" and routes[-1]["job"] == "reason", routes)
att = [e for e in ev if e["type"] == "attach"]
check("question: the read text is kept with the question (for follow-ups)", att and "<picture_text" in att[0]["content"] and att[0]["images"], att)
check("question: no errors", not errs, errs)
check("question: the reader is taken out of memory after handing over", UNLOADS == ["gemma3:4b"], UNLOADS)
check("question: the maths model thinks first (thinking goes in the Thought process box)", solver.get("think") is True, solver.get("think"))
check("question: the reader doesn't think (it only copies)", calls and calls[0].get("think") in (None, False), calls[0].get("think") if calls else None)
check("reader is told to copy powers and product terms exactly", calls and "raised to a power" in calls[0]["messages"][0]["content"]
      and "Don't guess" in calls[0]["messages"][0]["content"])
saved_q = {"role": "user", "content": att[0]["content"], "images": att[0]["images"]} if att else {}

# follow-up and Answer again use the text, without reading again
ev, calls, routes, reads, errs = ask("explain step 2", history=[saved_q, {"role": "assistant", "content": "a = 5 m/s², so (A)."}])
check("follow-up: maths model, no reading, no picture sent", [c["model"] for c in calls] == ["qwen3:4b"] and not reads
      and not any(m.get("images") for m in calls[0]["messages"]), ([c["model"] for c in calls], reads))
open((_TMP + "/mock_ollama_calls.jsonl"), "w").close()
ev = call("/api/chat", dict(provider="auto", model="auto", messages=[saved_q]))
calls = [json.loads(l) for l in open((_TMP + "/mock_ollama_calls.jsonl")) if l.strip()]
check("answer again: straight to the maths model (the read box is shown again, nothing is read again)",
      [c["model"] for c in calls] == ["qwen3:4b"] and not [e for e in ev if e["type"] == "read" and e["stage"] == "start"]
      and [e for e in ev if e["type"] == "read" and e["stage"] == "done" and "incline" in e["text"]],
      [c["model"] for c in calls])

# no words, just the picture: the reader decides
ev, calls, routes, reads, errs = ask("", [img(b"QUESTION")])
check("picture alone of a question: read, then solved", [c["model"] for c in calls] == ["gemma3:4b", "qwen3:4b"], [c["model"] for c in calls])
ev, calls, routes, reads, errs = ask("", [img(b"holiday")])
check("picture alone of a photo: reader says OTHER, the seeing model answers with the picture",
      [c["model"] for c in calls] == ["gemma3:4b", "gemma3:4b"] and reads[-1]["stage"] == "skip" and calls[-1]["messages"][-1].get("images")
      and "Do not solve" not in calls[-1]["messages"][0]["content"] and routes[-1]["model"] == "gemma3:4b", ([c["model"] for c in calls], reads))
check("photo: nothing added to the question", not [e for e in ev if e["type"] == "attach"])
check("photo: the seeing model stays loaded (it answers itself; only the brain before it is let go)", "gemma3:4b" not in UNLOADS, UNLOADS)
ev, calls, routes, reads, errs = ask("describe this photo", [img(b"QUESTION")])
check("'describe this photo': one call, straight to the seeing model", [c["model"] for c in calls] == ["gemma3:4b"] and not reads, [c["model"] for c in calls])

# a maths question read as LaTeX (lots of { } and \\frac) goes to the maths brain, not the coder
ev, calls, routes, reads, errs = ask("solve this", [img(b"LATEXQ")])
check("LaTeX maths from a picture: the maths brain, not coding", [c["model"] for c in calls] == ["gemma3:4b", "qwen3:4b"]
      and routes[-1]["job"] == "reason", ([c["model"] for c in calls], routes[-1:]))
check("an unclosed $ in what was read is closed", reads and reads[-1]["text"].rstrip().endswith("(D) $3e$"), reads[-1]["text"][-30:] if reads else None)

# code screenshot -> the coder
ev, calls, routes, reads, errs = ask("fix this", [img(b"CODE")])
check("code picture: read, then the coding model", [c["model"] for c in calls] == ["gemma3:4b", "qwen2.5-coder:7b"]
      and routes[-1]["job"] == "code", [c["model"] for c in calls])

# a reader that starts solving is cut off before the solution
ev, calls, routes, reads, errs = ask("solve", [img(b"QUESTION SOLVING")])
check("reader's own solution is removed", reads and "Solution" not in reads[-1]["text"] and "(D)" in reads[-1]["text"], reads[-1:])

# Local-only mode with Auto
ev, calls, routes, reads, errs = ask("solve this", [img(b"QUESTION")], provider="ollama")
check("Local-only mode does the same", [c["model"] for c in calls] == ["gemma3:4b", "qwen3:4b"], [c["model"] for c in calls])

# typed maths thinks first, a spoken maths question and plain chat don't
ev, calls, routes, reads, errs = ask("solve x^2 - 5x + 6 = 0")
check("typed maths: thinks first", calls and calls[-1]["model"] == "qwen3:4b" and calls[-1].get("think") is True, [(c["model"], c.get("think")) for c in calls])
open((_TMP + "/mock_ollama_calls.jsonl"), "w").close()
call("/api/chat", dict(provider="auto", model="auto", spoken=True, messages=[{"role": "user", "content": "solve x^2 - 5x + 6 = 0", "images": []}]))
calls = [json.loads(l) for l in open((_TMP + "/mock_ollama_calls.jsonl")) if l.strip()]
check("spoken maths: thinking still kept in its own channel (never read aloud)", calls and calls[-1]["model"] == "qwen3:4b" and calls[-1].get("think") is True, [(c["model"], c.get("think")) for c in calls])
call("/api/settings", {"models": {"ollama": "qwen3:4b"}}, "PUT")
ev, calls, routes, reads, errs = ask("tell me a joke", model="qwen3:4b")
check("any model that can think thinks in its own channel, even for chat", calls and calls[-1].get("think") is True, [(c["model"], c.get("think")) for c in calls])
call("/api/settings", {"models": {"ollama": "auto"}}, "PUT")

# a model that always thinks (DeepSeek-R1): thinking on, even for coding and spoken questions
call("/api/ollama/pull", {"model": "deepseek-r1:8b"}, timeout=60)
call("/api/settings", {"local_roles": {"code": "deepseek-r1:8b"}}, "PUT")
ev, calls, routes, reads, errs = ask("write a python program for run length encoding")
check("R1 for coding: thinking switched on, so it stays out of the answer", calls and calls[-1]["model"] == "deepseek-r1:8b"
      and calls[-1].get("think") is True, [(c["model"], c.get("think")) for c in calls])
text = "".join(e.get("text", "") for e in ev if e["type"] == "text")
think = "".join(e.get("text", "") for e in ev if e["type"] == "thinking")
check("R1 for coding: the answer has no reasoning in it", "Okay, the user" not in text and think, (text[:80], think[:40]))
open((_TMP + "/mock_ollama_calls.jsonl"), "w").close()
call("/api/chat", dict(provider="auto", model="auto", spoken=True, messages=[{"role": "user", "content": "write a python program for run length encoding", "images": []}]))
calls = [json.loads(l) for l in open((_TMP + "/mock_ollama_calls.jsonl")) if l.strip()]
check("R1 spoken: thinking on too (otherwise she'd read the reasoning out)", calls and calls[-1].get("think") is True)
ev, calls, routes, reads, errs = ask("tell me a joke")
check("plain chat model: no thinking switch sent", calls and calls[-1]["model"] == "llama3.2:3b" and "think" not in calls[-1], calls[-1] if calls else None)
call("/api/settings", {"local_roles": {"code": ""}}, "PUT")

# a model that thinks out loud in the answer whatever it's told: caught and moved, for every kind of question
call("/api/ollama/pull", {"model": "leaky:4b"}, timeout=60)
for q in ("write code for run length encoding", "kya haal hai", "solve x^2 - 5x + 6 = 0"):
    ev = call("/api/chat", dict(provider="ollama", model="leaky:4b", messages=[{"role": "user", "content": q, "images": []}]))
    text = "".join(e.get("text", "") for e in ev if e["type"] == "text")
    think = "".join(e.get("text", "") for e in ev if e["type"] == "thinking")
    check(f"out-loud thinking hidden: {q!r}", "Okay, the user" not in text and "</th" not in text and text.startswith("Here's the code")
          and think.startswith("Okay, the user"), (text[:50], think[:30]))

# your own model instead of Auto
call("/api/settings", {"models": {"ollama": "qwen3:4b"}}, "PUT")
ev, calls, routes, reads, errs = ask("solve this", [img(b"QUESTION")], model="qwen3:4b")
check("picked a maths model yourself: it solves what the seeing model read", [c["model"] for c in calls] == ["gemma3:4b", "qwen3:4b"]
      and not routes[-1].get("job"), [c["model"] for c in calls])
ev, calls, routes, reads, errs = ask("solve this", [img(b"QUESTION")], model="llama3.2:3b")
check("picked a plain chat model: the seeing model answers itself", [c["model"] for c in calls] == ["gemma3:4b"], [c["model"] for c in calls])
call("/api/settings", {"local_roles": {"reason": "gemma3:4b", "code": "gemma3:4b"}, "models": {"ollama": "auto"}}, "PUT")
ev, calls, routes, reads, errs = ask("solve this", [img(b"QUESTION")])
check("seeing model is also your maths model: one call", [c["model"] for c in calls] == ["gemma3:4b"] and not reads, [c["model"] for c in calls])
call("/api/settings", {"local_roles": {"reason": "", "code": ""}}, "PUT")

# the screen: "solve the question on my screen"
ev, calls, routes, reads, errs = ask("solve the question on my screen")
check("screen question: screenshot read, then solved", [c["model"] for c in calls][:1] == ["gemma3:4b"] and len(calls) == 2 if b"QUESTION" in open(os.environ.get("EDITH_FAKE_SCREEN", (_TMP + "/fake_screen.png")), "rb").read() else
      reads and reads[-1]["stage"] == "skip" and routes[-1]["model"] == "gemma3:4b", ([c["model"] for c in calls], reads))

print(f"\n{count} checks"); print("All passed" if not fails else f"{len(fails)} FAILED")
