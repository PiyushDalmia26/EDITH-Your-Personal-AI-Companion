"""Exercise EDITH's API, especially local-first routing, against the mock services."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import time, base64, json, re, sys, urllib.request

PORT = int(_URL.rsplit(':', 1)[1])
BASE = f"http://127.0.0.1:{PORT}"
html = urllib.request.urlopen(BASE + "/").read().decode()
TOKEN = re.search(r'name="edith-token" content="([^"]+)"', html).group(1)
fails = []
IMG = base64.b64encode(b"\x89PNG fake").decode()


def call(path, method="GET", body=None, raw=None):
    data = json.dumps(body).encode() if body is not None else raw
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={"X-Edith-Token": TOKEN, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            text = r.read().decode()
            if "ndjson" in r.headers.get("Content-Type", ""):
                return r.status, [json.loads(l) for l in text.splitlines() if l.strip()]
            return r.status, json.loads(text)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {str(detail)[:600]}"))
    if not cond:
        fails.append(name)


def chat(content, provider="auto", model="llama3.2:3b", images=None, **extra):
    msg = {"role": "user", "content": content}
    if images:
        msg["images"] = images
    s, ev = call("/api/chat", "POST", dict(provider=provider, model=model, messages=[msg], **extra))
    routes = [e for e in ev if e["type"] == "route"]
    text = "".join(e.get("text", "") for e in ev if e["type"] == "text")
    return ev, routes, text


def last(p):
    return json.load(open((_TMP + f"/mock_last_{p}.json")))


s, st = call("/api/status")
check("status", st["ollama"]["running"] and st["ollama"]["models"] == 2 and st["backup"] == "", st)
s, settings = call("/api/settings")
check("default mode auto", settings["provider"] == "auto" and "EDITH" in settings["persona"], settings)
call("/api/dashboard"); time.sleep(1.5)            # the first call starts the CPU meter; it has a value a moment later
s, d = call("/api/dashboard")
check("dashboard", "stats" in d and "activity" in d and d["system"]["disk"] is not None and d["system"]["cpu"] is not None, d)

ev, routes, text = chat("Hello")
check("auto answers locally", routes and routes[0]["provider"] == "ollama" and not routes[0]["escalated"] and text.endswith("Done.") and ev[-1]["type"] == "done", ev[-2:])
check("no escalate rule without backup", "[ESCALATE]" not in last("ollama")["messages"][0]["content"])

ev, routes, text = chat("what is this", images=[{"mime": "image/png", "data": IMG}])
check("image, no backup -> clear error", ev[-1]["type"] == "error" and "no backup brain" in ev[-1]["message"], ev)

s, r = call("/api/keys", "POST", {"provider": "gemini", "key": "FAKE-gemini-key-for-tests"})
s, st = call("/api/status")
check("gemini becomes backup", st["backup"] == "gemini", st)

ev, routes, text = chat("Hello again")
check("escalate rule present with backup", "[ESCALATE]" in last("ollama")["messages"][0]["content"] and routes[0]["provider"] == "ollama", routes)

ev, routes, text = chat("what is this", images=[{"mime": "image/png", "data": IMG}])
check("image escalates to gemini", len(routes) == 1 and routes[0]["provider"] == "gemini" and routes[0]["escalated"] and "image" in routes[0]["reason"] and text.endswith("Done."), routes)
check("gemini got the image + default model", "inline_data" in last("gemini")["contents"][0]["parts"][0] and routes[0]["model"] == "gemini-3.8-flash", routes)

ev, routes, text = chat("ESCALATE_ME please integrate this")
check("local self-escalation", [r["provider"] for r in routes] == ["ollama", "gemini"] and "advanced calculus" in routes[1]["reason"] and "[ESC" not in text and text.endswith("Done."), (routes, text[:80]))

ev, routes, text = chat("CRASH_ME")
check("local crash escalates", routes[-1]["provider"] == "gemini" and "hit a problem" in routes[-1]["reason"], routes)

big = "x" * 40000
ev, routes, text = chat(big + " summarise")
check("too long escalates", routes[0]["provider"] == "gemini" and "too long" in routes[0]["reason"], routes)
ev, routes, text = chat(big + " summarise", force="local")
lm = last("ollama")["messages"][-1]["content"]
check("forced local trims", routes[0]["provider"] == "ollama" and len(lm) < 30000 and "cut because" in lm and "[ESCALATE]" not in last("ollama")["messages"][0]["content"], (routes, len(lm)))

ev, routes, text = chat("Hi", force="cloud")
check("force cloud", routes[0]["provider"] == "gemini" and routes[0]["escalated"], routes)

ev, routes, text = chat("what", force="local", images=[{"mime": "image/png", "data": IMG}])
check("forced local + image errors", ev[-1]["type"] == "error" and "can't" in ev[-1]["message"], ev)

call("/api/settings", "PUT", {"confirm_cloud": True})
ev, routes, text = chat("pic", images=[{"mime": "image/png", "data": IMG}])
conf = [e for e in ev if e["type"] == "confirm"]
check("confirm before cloud", conf and conf[0]["provider"] == "gemini" and not routes and ev[-1]["type"] == "done", ev)
ev, routes, text = chat("pic", images=[{"mime": "image/png", "data": IMG}], allow_cloud=True)
check("allowed after confirm", routes and routes[0]["provider"] == "gemini", routes)
call("/api/settings", "PUT", {"confirm_cloud": False})

call("/api/keys", "POST", {"provider": "anthropic", "key": "FAKE-claude-key-for-tests"})
call("/api/settings", "PUT", {"backup_provider": "anthropic"})
ev, routes, text = chat("pic", images=[{"mime": "image/png", "data": IMG}])
check("chosen backup used", routes[0]["provider"] == "anthropic" and routes[0]["model"] == "claude-sonnet-5-5" and last("anthropic")["messages"][0]["content"][0]["type"] == "image", routes)
call("/api/settings", "PUT", {"backup_provider": "openai"})  # no key -> falls back to first connected
s, st = call("/api/status")
check("backup falls back when chosen has no key", st["backup"] == "gemini", st)
call("/api/settings", "PUT", {"backup_provider": ""})

ev, routes, text = chat("pic", provider="ollama", images=[{"mime": "image/png", "data": IMG}])
check("local-only never escalates", not any(r["provider"] != "ollama" for r in routes) and ev[-1]["type"] == "error", ev)
ev, routes, text = chat("Hi", provider="gemini", model="gemini-3.8-flash")
check("direct cloud mode", routes[0]["provider"] == "gemini" and not routes[0]["escalated"], routes)

# old images in history shouldn't block a non-vision local model
msgs = [{"role": "user", "content": "pic", "images": [{"mime": "image/png", "data": IMG}]}, {"role": "assistant", "content": "A logo."}, {"role": "user", "content": "thanks"}]
s, ev = call("/api/chat", "POST", {"provider": "auto", "model": "llama3.2:3b", "messages": msgs})
routes = [e for e in ev if e["type"] == "route"]
check("old images don't force escalation", routes[0]["provider"] == "ollama" and "images" not in last("ollama")["messages"][1], routes)

s, d = call("/api/dashboard")
kinds = [a["kind"] for a in d["activity"]]
check("activity logs escalations + keys", "escalation" in kinds and "brain" in kinds, d["activity"][:4])

s, nid = call("/api/new-id")
call(f"/api/chats/{nid['id']}", "PUT", {"title": "t", "messages": [
    {"role": "user", "content": "a", "attachments": [{"name": "x.pdf", "kind": "pdf"}]},
    {"role": "assistant", "content": "b", "provider": "ollama"},
    {"role": "assistant", "content": "c", "provider": "gemini", "escalated": True}]})
s, d = call("/api/dashboard")
check("stats", d["stats"] == {"chats": 1, "messages": 3, "files": 1, "local_answers": 1, "cloud_answers": 1, "escalations": 1}, d["stats"])

s, r = call("/api/extract?name=a.txt", "POST", raw=b"hello")
check("extract still works", r["text"] == "hello", r)
s, r = call("/api/ollama/pull", "POST", {"model": "gemma3:4b"})
check("pull", r[-1]["type"] == "done", r[-1])
ev, routes, text = chat("pic", model="gemma3:4b", images=[{"mime": "image/png", "data": IMG}])
check("vision local model keeps it local", routes[0]["provider"] == "ollama", routes)

print("\nAll passed" if not fails else f"\n{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
