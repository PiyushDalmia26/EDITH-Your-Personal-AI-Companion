"""Memory across chats through the server: a new chat answers from an old one; cloud brains don't see old chats
unless allowed."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import json, re, time, urllib.request
B = _URL
T = re.search(r'edith-token" content="([^"]+)"', urllib.request.urlopen(B + "/").read().decode()).group(1)
fails, count = [], 0
def check(name, cond, detail=""):
    global count; count += 1
    if not cond: print(f"FAIL {name} -> {detail}"); fails.append(name)
def call(path, body=None, method=None):
    req = urllib.request.Request(B + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method or ("POST" if body is not None else "GET"),
                                 headers={"X-Edith-Token": T, "Content-Type": "application/json"})
    t = urllib.request.urlopen(req, timeout=90).read().decode()
    return [json.loads(l) for l in t.splitlines() if l.strip()] if t.startswith('{"type"') else json.loads(t or "{}")
call("/api/chats/oldchat1", {"title": "Hostel", "messages": [
    {"role": "user", "content": "my roll number is 2023CS0042 and my hostel is Ganga", "ts": int(time.time() * 1000) - 86400000},
    {"role": "assistant", "content": "Got it! Ganga hostel.", "provider": "ollama"}]}, "PUT")
call("/api/settings", {"chat_recall": "local", "about_me": ""}, "PUT")
def ask(text, provider="auto", model="llama3.2:3b"):
    ev = call("/api/chat", {"provider": provider, "model": model, "messages": [{"role": "user", "content": text, "images": []}]})
    return ev
ask("what's my roll number?")
sent = json.load(open((_TMP + "/mock_last_ollama.json")))["messages"][0]["content"]
check("a new chat's local brain sees the old chat", "2023CS0042" in sent and "other chats" in sent, sent[-400:])
ask("tell me a joke about cats")
sent = json.load(open((_TMP + "/mock_last_ollama.json")))["messages"][0]["content"]
check("nothing from old chats for an unrelated question", "2023CS0042" not in sent and "other chats" not in sent)
check("setting saved and checked", call("/api/settings", {"chat_recall": "sometimes"}, "PUT")["chat_recall"] == "local")
call("/api/settings", {"chat_recall": "off"}, "PUT")
ask("what's my roll number?")
sent = json.load(open((_TMP + "/mock_last_ollama.json")))["messages"][0]["content"]
check("'off' keeps old chats out", "2023CS0042" not in sent)
call("/api/settings", {"chat_recall": "local"}, "PUT")
call("/api/chats/oldchat1", method="DELETE")
ask("what's my roll number?")
sent = json.load(open((_TMP + "/mock_last_ollama.json")))["messages"][0]["content"]
check("a deleted chat is no longer used", "2023CS0042" not in sent)
print(f"\n{count} checks"); print("All passed" if not fails else f"{len(fails)} FAILED")
