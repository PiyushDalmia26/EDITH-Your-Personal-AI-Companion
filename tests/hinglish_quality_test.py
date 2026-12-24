"""Hinglish quality on small local models: chat-only sampling, style examples, and a stronger Hindi model when present."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import json, os, re, sys, urllib.request
sys.path.insert(0, _ROOT)
os.environ.setdefault("EDITH_DATA_DIR", (_TMP + "/hq_unit"))
from edith_core import assistant, localpick, storage  # noqa: E402

FAILED = 0
def check(name, cond, detail=""):
    global FAILED
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" -> {detail}"))
    FAILED += 0 if cond else 1

S = storage.load_settings()
hi = assistant.build_system_prompt(S, "ollama", "llama3.2:3b", question="kal subah 8 baje exam hai, 3 lines mein plan batao")
en = assistant.build_system_prompt(S, "ollama", "llama3.2:3b", question="give me a 3 line plan for my exam tomorrow")
cloud = assistant.build_system_prompt(S, "gemini", "gemini-flash-lite", question="kal exam hai, plan batao")
check("Hinglish message: style examples in her instructions", "Hinglish style examples" in hi)
check("English message: no Hinglish examples", "Hinglish style examples" not in en)
check("cloud brains don't need them", "Hinglish style examples" not in cloud)
check("rule: always 'tum', never 'tujhe'", "never \"tu\", \"tujhe\"" in hi)
check("rule: exactly the number of lines asked", "give exactly that many" in hi)
check("rule: use the current time (6 hours is today)", "is today" in hi)
check("examples speak as a woman", "kar sakti hoon" in assistant.HINGLISH_EXAMPLES)

M = [{"id": "llama3.2:3b", "label": "llama3.2:3b (3.2B)"}, {"id": "gemma3:4b", "label": "gemma3:4b (4.3B)"},
     {"id": "qwen3:4b", "label": "qwen3:4b (4.0B)"}]
check("gemma3 is the Hindi chat model", localpick.hindi_chat_model(M) == "gemma3:4b", localpick.hindi_chat_model(M))
check("no Hindi model downloaded: none", localpick.hindi_chat_model(M[:1] + M[2:]) is None)
H = {"id": "hf.co/itlwas/Nemotron-4-Mini-Hindi-4B-Instruct-Q4_K_M-GGUF:latest"}
check("a model made for Hindi comes first", localpick.hindi_chat_model(M + [H]) == H["id"], localpick.hindi_chat_model(M + [H]))
msg = lambda t: [{"role": "user", "content": t, "images": []}]
model, job = localpick.pick(msg("yaar kal exam hai, thoda motivate karo"), {"local_roles": {}}, M)
check("Hinglish chat goes to gemma3 when you have it", (model, job) == ("gemma3:4b", "chat"), (model, job))
model, job = localpick.pick(msg("yaar kal exam hai, thoda motivate karo"), {"local_roles": {"chat": "llama3.2:3b"}}, M)
check("but your own chat brain choice wins", model == "llama3.2:3b", model)
model, job = localpick.pick(msg("solve x^2 - 5x + 6 = 0"), {"local_roles": {}}, M)
check("maths is unaffected (its own brain, as before)", job == "reason" and model == localpick.roles({"local_roles": {}}, M)["reason"]["model"],
      (model, job))
model, job = localpick.pick(msg("solve kar do: x^2 - 5x + 6 = 0, kitna hoga"), {"local_roles": {}}, M)
check("Hinglish maths is still maths", job == "reason" and model == localpick.roles({"local_roles": {}}, M)["reason"]["model"], (model, job))

# through EDITH: chat gets the no-repeat settings, coding doesn't
B = _URL
T = re.search(r'edith-token" content="([^"]+)"', urllib.request.urlopen(B + "/").read().decode()).group(1)
def call(path, body=None, method=None):
    req = urllib.request.Request(B + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method or ("POST" if body is not None else "GET"),
                                 headers={"Content-Type": "application/json", "X-Edith-Token": T})
    return urllib.request.urlopen(req, timeout=60).read().decode()
def chat_options(text):
    open((_TMP + "/mock_ollama_calls.jsonl"), "w").close()
    call("/api/chat", dict(provider="ollama", model="auto", messages=[{"role": "user", "content": text, "images": []}]))
    sent = [json.loads(l) for l in open((_TMP + "/mock_ollama_calls.jsonl")) if '"messages"' in l]
    return sent[-1] if sent else {}
call("/api/settings", {"provider": "ollama", "models": {"ollama": "auto"}, "local_roles": {"chat": "llama3.2:3b"}}, "PUT")
s = chat_options("kal subah exam hai yaar, 3 lines mein plan batao")
o = s.get("options", {})
check("chat: repeat penalty and less randomness", o.get("repeat_penalty") == 1.15 and o.get("repeat_last_n") == 128
      and o.get("temperature", 1) <= 0.6, o)
check("chat: the examples reach the model", "Hinglish style examples" in (s.get("messages") or [{}])[0].get("content", ""))
s = chat_options("write code for bubble sort in python")
check("coding: no repeat penalty (code repeats itself)", "repeat_penalty" not in s.get("options", {}), s.get("options"))
# your exact case: the picture model is never the Hinglish brain, and a repeated message is answered fresh
call("/api/ollama/pull", {"model": "qwen3-vl:4b-instruct"})
V = [{"id": "llama3.2:3b"}, {"id": "qwen3:4b"}, {"id": "qwen3-vl:4b-instruct"}]
check("the picture model is never the Hinglish chat brain", localpick.hindi_chat_model(V) is None, localpick.hindi_chat_model(V))
call("/api/settings", {"local_roles": {"chat": "", "code": "", "reason": "", "vision": ""}}, "PUT")
said = '"Chrome mat kholna, bas ye batao ki laptop hang kyun ho raha hai."'
history = [{"role": "user", "content": said, "images": []},
           {"role": "assistant", "content": "I couldn't find an app called “chrome mat” on this laptop. Try the exact name.", "images": []}]
open((_TMP + "/mock_ollama_calls.jsonl"), "w").close()
ev = [json.loads(l) for l in call("/api/chat", dict(provider="ollama", model="auto", messages=history + [
      {"role": "user", "content": said, "images": []}])).splitlines() if l.strip()]
route = [e for e in ev if e["type"] == "route"][-1]
sent = [json.loads(l) for l in open((_TMP + "/mock_ollama_calls.jsonl")) if '"messages"' in l]
check("your message: a chat brain answers, not a command", route["provider"] == "ollama" and route.get("job") == "chat", route)
check("not the picture model", "-vl" not in route["model"], route["model"])
check("the old wrong reply is not shown to the brain", sent and not any("chrome mat" in (m.get("content") or "").lower()
      and m["role"] == "assistant" for m in sent[-1]["messages"]), sent and [m["content"][:40] for m in sent[-1]["messages"]])
print("All passed" if not FAILED else f"{FAILED} FAILED")
