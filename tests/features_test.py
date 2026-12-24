"""Closing apps (window matching), alarms at a clock time (detection + scheduler), and Devanagari Hindi commands."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import os, sys, time, tempfile
os.environ["EDITH_DATA_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, _ROOT)
from datetime import datetime
from edith_core import actions as a, alarms

fails = []
def check(name, cond, detail=""):
    if not cond:
        fails.append(name)
        print("FAIL", name, "->", detail)

# ---------------------------------------------------------------- closing apps: detection
for t, want in {"close chrome": "chrome", "close crome": "chrome", "chrome band karo": "chrome", "spotify band kar do": "spotify",
                "close whatsapp": "whatsapp", "exit spotify": "spotify", "close the notepad": "notepad", "quit vs code": "vs code",
                "please close chrome bro": "chrome", "chrome close karo": "chrome", "क्रोम बंद करो": "chrome"}.items():
    c = a.detect(t)
    check(f"close detect {t!r}", c and c.kind == "close" and c.target == want, c and (c.kind, c.target))
for t in ["close everything", "close all apps", "sab band karo", "close it", "close edith"]:
    c = a.detect(t)
    check(f"close note {t!r}", c and c.kind == "note", c and (c.kind, c.target))
for t in ["close reading meaning", "close the door", "close your eyes", "close friend meaning", "how to close a file in python",
          "awaaz band karo"]:
    c = a.detect(t)
    check(f"not close {t!r}", not c or c.kind != "close", c and (c.kind, c.target))

# ---------------------------------------------------------------- closing apps: which windows
wins = [{"hwnd": 1, "title": "New Tab - Google Chrome", "exe": "chrome.exe", "pid": 10},
        {"hwnd": 2, "title": "Inbox - Gmail - Google Chrome", "exe": "chrome.exe", "pid": 10},
        {"hwnd": 3, "title": "Spotify Premium", "exe": "Spotify.exe", "pid": 11},
        {"hwnd": 4, "title": "Untitled - Notepad", "exe": "Notepad.exe", "pid": 12},
        {"hwnd": 5, "title": "Calculator", "exe": "ApplicationFrameHost.exe", "pid": 13},
        {"hwnd": 6, "title": "EDITH", "exe": "pythonw.exe", "pid": 99},
        {"hwnd": 7, "title": "Program Manager", "exe": "explorer.exe", "pid": 14},
        {"hwnd": 8, "title": "Downloads - File Explorer", "exe": "explorer.exe", "pid": 14},
        {"hwnd": 9, "title": "main.py - edith - Visual Studio Code", "exe": "Code.exe", "pid": 15},
        {"hwnd": 10, "title": "Document1 - Word", "exe": "WINWORD.EXE", "pid": 16},
        {"hwnd": 11, "title": "WhatsApp", "exe": "WhatsApp.exe", "pid": 17}]
expect = {"chrome": [1, 2], "spotify": [3], "notepad": [4], "calculator": [5], "vs code": [9], "word": [10],
          "microsoft word": [10], "whatsapp": [11], "file explorer": [8], "explorer": [8], "minecraft": [], "python": []}
for name, ids in expect.items():
    got = sorted(w["hwnd"] for w in a._match_windows(name, wins, own_pid=99))
    check(f"windows for {name!r}", got == ids, got)

# ---------------------------------------------------------------- alarms: detection
now = time.time()
for t, kind in {"wake me at 7 am": "alarm", "wake me up at 6:45 tomorrow": "alarm", "set an alarm for 7:15 pm": "alarm",
                "alarm at 21:30": "alarm", "subah 7 baje alarm lagao": "alarm", "kal subah 6 baje uthana": "alarm",
                "saat baje alarm laga do": "alarm", "set alram for 6 am": "alarm", "alarm 7 o'clock": "alarm",
                "remind me at 5 pm to call mom": "reminder", "remind me to call mom at 5": "reminder",
                "shaam 5 baje yaad dilana ki call mom": "reminder", "raat 10 baje yaad dilana ki sona hai": "reminder",
                "सुबह 7 बजे अलार्म लगाओ": "alarm", "कल सुबह 6 बजे उठा देना": "alarm"}.items():
    c = a.detect(t)
    check(f"alarm detect {t!r}", c and c.kind == "alarm" and c.extra["kind"] == kind and c.extra["due"] > now,
          c and (c.kind, c.extra))
for t, label in {"remind me at 5 pm to call mom": "call mom", "remind me to call mom at 5": "call mom",
                 "shaam 5 baje yaad dilana ki call mom": "call mom", "raat 10 baje yaad dilana ki sona hai": "sona hai",
                 "wake me at 7 am": "Alarm"}.items():
    c = a.detect(t)
    check(f"alarm label {t!r}", c and c.extra.get("label") == label, c and c.extra.get("label"))
c = a.detect("remind me to call mom at 5")
check("bare 5 in a reminder means 5 pm", c and datetime.fromtimestamp(c.extra["due"]).hour == 17, c and c.extra)
for t, kind in {"what alarms do i have": "alarm_list", "show my timers": "alarm_list", "alarms dikhao": "alarm_list",
                "cancel my alarm": "alarm_cancel", "cancel all alarms": "alarm_cancel", "alarm band karo": "alarm_cancel",
                "stop the timer": "alarm_cancel", "delete the 7 am alarm": "alarm_cancel", "sab alarm hatao": "alarm_cancel",
                "timer cancel karo": "alarm_cancel"}.items():
    c = a.detect(t)
    check(f"alarm manage {t!r}", c and c.kind == kind, c and (c.kind, c.target))
for t in ["how do alarms work", "what is an alarm clock", "remind me in 5 minutes to drink water", "5 min timer",
          "wake me in 10 min", "chapter 7 notes", "what time is it"]:
    c = a.detect(t)
    check(f"not a clock alarm {t!r}", not c or c.kind != "alarm", c and (c.kind, c.extra))

# ---------------------------------------------------------------- alarms: scheduler round trip
a.DRY_RUN = True
r = a.execute(a.detect("5 min timer")); check("timer saved", "5 minutes" in r.text and len(alarms.active()) == 1, r.text)
r = a.execute(a.detect("wake me at 7 am")); check("alarm saved", "Alarm set" in r.text or "wake you" in r.text, r.text)
r = a.execute(a.detect("remind me at 5 pm to call mom")); check("reminder saved", "call mom" in r.text, r.text)
r = a.execute(a.detect("what alarms do i have")); check("list shows all three", r.text.count("•") == 3, r.text)
r = a.execute(a.detect("cancel the 7 am alarm")); check("cancel by time", "Cancelled your alarm" in r.text, r.text)
r = a.execute(a.detect("cancel my timer")); check("cancel timer", "Cancelled your timer" in r.text, r.text)
check("one left on disk", len(alarms.storage._read_json(alarms._file(), [])) == 1)
alarms._items = None   # pretend EDITH restarted
check("kept across restart", len(alarms.active()) == 1 and alarms.active()[0]["kind"] == "reminder")
fired = []
alarms.cancel("all")
alarms.add(time.time() + 1, "Timer", "timer")
alarms.add(time.time() - 600, "call mom", "reminder")            # came due while asleep: still rings, marked late
alarms.add(time.time() - 7200, "old thing", "alarm")             # far too late: logged as missed
alarms.start(lambda item, late: fired.append((item["label"], round(late))))
time.sleep(4.5)
labels = [f[0] for f in fired]
check("due timer fires", "Timer" in labels, fired)
check("late reminder still fires", "call mom" in labels, fired)
check("very old alarm doesn't ring", "old thing" not in labels, fired)
check("nothing left", alarms.active() == [], alarms.active())

# ---------------------------------------------------------------- Devanagari commands
for t, want in {"क्रोम खोलो": ("app", "chrome"), "यूट्यूब खोलो": ("url", "youtube"), "आवाज़ कम करो": ("volume", "down"),
                "आवाज बढ़ाओ": ("volume", "up"), "पाँच मिनट का टाइमर": ("timer", ""), "५ मिनट का टाइमर लगाओ": ("timer", ""),
                "स्क्रीनशॉट लो": ("screenshot", ""), "लैपटॉप लॉक करो": ("lock", ""), "मौसम कैसा है": ("weather", ""),
                "अरिजीत के गाने बजाओ": ("url", "youtube"), "नोटपैड खोल दो": ("app", "notepad"), "म्यूट करो": ("volume", "mute"),
                "कल बारिश होगी क्या": ("weather", "")}.items():
    c = a.detect(t)
    ok = c and c.kind == want[0] and (not want[1] or want[1] in (c.target or "") or want[1] == c.extra.get("level"))
    check(f"hindi {t!r}", ok, c and (c.kind, c.target, c.extra))
for t in ["नमस्ते", "तुम कौन हो", "फोटोसिंथेसिस क्या है", "मुझे पढ़ाई में मदद चाहिए"]:
    c = a.detect(t)
    check(f"hindi chat stays chat {t!r}", not c, c and (c.kind, c.target))

print("\nAll passed" if not fails else f"\n{len(fails)} FAILED")
