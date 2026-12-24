"""Picture questions: right-sized pictures for the local reader, per-step timings with GPU/CPU, RAM-aware unloading,
and the opt-in cloud brain for pictures."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import base64, io, json, os, re, sys, urllib.request
sys.path.insert(0, _ROOT)
os.environ.setdefault("EDITH_DATA_DIR", (_TMP + "/speed_unit"))
from PIL import Image  # noqa: E402
from edith_core import assistant, providers  # noqa: E402

FAILED = 0
def check(name, cond, detail=""):
    global FAILED
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" -> {detail}"))
    FAILED += 0 if cond else 1

def png(w, h):
    out = io.BytesIO(); Image.new("RGB", (w, h), (20, 30, 40)).save(out, "PNG")
    return {"mime": "image/png", "data": base64.b64encode(out.getvalue()).decode()}
big = assistant.reader_picture(png(2400, 1600))
size = Image.open(io.BytesIO(base64.b64decode(big["data"]))).size
check("a big picture is sized for the local reader (1120 on the long side)", max(size) == 1120 and size[1] == 747, size)
small = png(800, 400)
check("a small picture is left exactly as it is", assistant.reader_picture(small) is small)
check("a broken picture is passed on, not crashed on", assistant.reader_picture({"mime": "image/png", "data": "xx"})["data"] == "xx")

line = assistant.speed_line([{"step": "read", "total": 48, "start": 48, "think": 0, "gpu": 0},
                             {"step": "answer", "total": 300, "start": 12, "think": 180, "rate": 8.0, "load": 9, "gpu": 0}])
check("speed line says where the time went", line == "picture read 48 s · start 12 s (loading 9 s) · thinking 3.0 min · "
      "writing 108 s · 6 words/s · on the CPU", line)
check("GPU is named when the model is on it", assistant.speed_line([{"step": "answer", "total": 20, "start": 1, "think": 0,
      "rate": 30, "gpu": 100}]).endswith("on the GPU"))

# RAM-aware: only unload when the next model doesn't fit
real = providers._fits_alongside
unloaded = []
providers.ollama_unload = lambda m: unloaded.append(m)
providers._fits_alongside = lambda m: True
providers._in_memory["model"] = "qwen3-vl:4b-instruct"; providers._make_room("qwen3:4b", {"one_brain": True})
check("enough RAM: the picture reader stays loaded", unloaded == [], unloaded)
providers._fits_alongside = lambda m: False
providers._in_memory["model"] = "qwen3-vl:4b-instruct"; providers._make_room("qwen3:4b", {"one_brain": True})
check("RAM short: the previous brain is unloaded", unloaded == ["qwen3-vl:4b-instruct"], unloaded)
providers._fits_alongside = real

# through EDITH: a picture question logs its timings, and the cloud option
B = _URL
T = re.search(r'edith-token" content="([^"]+)"', urllib.request.urlopen(B + "/").read().decode()).group(1)
def call(path, body=None, method=None):
    req = urllib.request.Request(B + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method or ("POST" if body is not None else "GET"),
                                 headers={"Content-Type": "application/json", "X-Edith-Token": T})
    t = urllib.request.urlopen(req, timeout=120).read().decode()
    return [json.loads(l) for l in t.splitlines() if l.strip()] if t.startswith('{"type"') else json.loads(t or "{}")
call("/api/ollama/pull", {"model": "qwen3-vl:4b-instruct"})
call("/api/settings", {"provider": "auto", "models": {"ollama": "auto"}, "pictures_cloud": False,
                       "local_roles": {"chat": "", "code": "", "reason": "", "vision": "qwen3-vl:4b-instruct"}}, "PUT")
pic = png(2000, 1200)
ev = call("/api/chat", dict(provider="auto", model="auto", messages=[{"role": "user", "content": "solve this", "images": [pic]}]))
routes = [e for e in ev if e["type"] == "route"]
check("picture question: read and solved on the laptop", routes and routes[-1]["provider"] == "ollama", routes)
acts = call("/api/dashboard")["activity"]
timing = [a for a in acts if "Time:" in json.dumps(a)]
check("its timings are kept in Activity, with CPU/GPU", timing and "picture read" in json.dumps(timing[0])
      and "on the CPU" in json.dumps(timing[0]), timing[:1])
sent = [json.loads(l) for l in open((_TMP + "/mock_ollama_calls.jsonl")) if "Copy out the question" in l]
if sent:
    img = sent[-1]["messages"][-1]["images"][0]
    w, h = Image.open(io.BytesIO(base64.b64decode(img))).size
    check("the local reader got the right-sized picture", max(w, h) == 1120, (w, h))
call("/api/keys", {"provider": "gemini", "key": "FAKE-gemini-key-for-tests"})
call("/api/settings", {"backup_provider": "gemini", "pictures_cloud": True}, "PUT")
ev = call("/api/chat", dict(provider="auto", model="auto", messages=[{"role": "user", "content": "solve this", "images": [pic]}]))
routes = [e for e in ev if e["type"] == "route"]
check("setting on: the cloud brain solves the picture", routes and routes[-1]["provider"] == "gemini", routes)
ev = call("/api/chat", dict(provider="auto", model="auto", messages=[{"role": "user", "content": "kya haal hai", "images": []}]))
check("text chat still stays on the laptop", [e for e in ev if e["type"] == "route"][-1]["provider"] == "ollama")
call("/api/settings", {"pictures_cloud": False}, "PUT")
call("/api/keys/gemini", None, "DELETE")
print("All passed" if not FAILED else f"{FAILED} FAILED")
