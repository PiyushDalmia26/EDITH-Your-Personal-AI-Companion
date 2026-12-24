"""/api/tones through the real server: list, upload your own sound (and refuse bad files), test, stop."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import base64, json, re, sys, urllib.error, urllib.request
B = _URL
T = re.search(r'edith-token" content="([^"]+)"', urllib.request.urlopen(B + "/").read().decode()).group(1)
fails, count = [], 0
def check(name, cond, detail=""):
    global count; count += 1
    if not cond: print(f"FAIL {name} -> {detail}"); fails.append(name)
def call(path, body=None, token=T):
    req = urllib.request.Request(B + path, data=json.dumps(body).encode() if body is not None else None,
                                 method="POST" if body is not None else "GET",
                                 headers={"X-Edith-Token": token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"{}")

s, t = call("/api/tones")
check("list", s == 200 and set(t["builtin"]) == {"classic", "digital", "chime", "bells", "rise"} and "ringing" in t, t)
check("needs the token", call("/api/tones", token="nope")[0] in (401, 403))
check("token needed to upload too", call("/api/tones/custom", {"which": "alarm", "name": "a.wav", "data": ""}, token="nope")[0] in (401, 403))
wav = open(_os.path.join(_TMP, "tone.wav"), "rb").read()[:400000]
s, r = call("/api/tones/custom", {"which": "alarm", "name": "C:\\Users\\Aarav\\Music\\Wake up <script>.wav", "data": base64.b64encode(wav).decode()})
check("own WAV saved, name cleaned", s == 200 and r.get("ok") and "<" not in r["name"] and "\\" not in r["name"], (s, r))
s, st = call("/api/settings")
check("and chosen for alarms", st["alarm_tone"] == "custom" and st["alarm_tone_name"] == r.get("name"), st.get("alarm_tone"))
s, t = call("/api/tones")
check("listed as your sound", t["custom"]["alarm"] == r.get("name") and t["custom"]["reminder"] == "", t["custom"])
for body, want in [({"which": "alarm", "name": "x.exe", "data": base64.b64encode(b"MZ...").decode()}, 400),
                   ({"which": "alarm", "name": "x.mp3", "data": base64.b64encode(b"<html>").decode()}, 400),
                   ({"which": "alarm", "name": "x.mp3", "data": "not base64!!"}, 400),
                   ({"which": "../x", "name": "x.mp3", "data": ""}, 400),
                   ({"which": "alarm", "name": "x.mp3", "data": base64.b64encode(b"ID3" + b"\0" * (16 * 1024 * 1024)).decode()}, 400)]:
    s, r = call("/api/tones/custom", body)
    check(f"refused {body['name']} / {body['which']}", s == want and r.get("error"), (s, r))
s, r = call("/api/tones/test", {"which": "alarm"})
check("test plays", s == 200 and r["ok"] is True)
check("stop", call("/api/tones/stop", {})[0] == 200)
s, r = call("/api/tones/snooze", {"minutes": 5})
check("snooze with nothing ringing says so", s == 200 and r.get("ok") is False, r)
check("bad tone setting ignored", call("/api/settings", {"reminder_tone": "<img>"})[1].get("reminder_tone", "chime") != "<img>")
call("/api/settings", {"alarm_tone": "classic", "reminder_tone": "chime"})
print(f"\n{count} checks"); print("All passed" if not fails else f"{len(fails)} FAILED")
