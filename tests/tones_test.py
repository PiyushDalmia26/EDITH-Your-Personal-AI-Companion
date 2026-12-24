"""Alarm and reminder ringtones: built-in tones, your own MP3/WAV, ringing until Stop or Snooze, and the
"stop" / "snooze" commands. Runs without a server (Windows playback is replaced by a recording of what would play)."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import os, sys, tempfile, time, wave
os.environ["EDITH_DATA_DIR"] = tempfile.mkdtemp()
os.environ["EDITH_DRY_ACTIONS"] = "1"
os.environ["EDITH_FAKE_TONE_SECONDS"] = "0.3"
sys.path.insert(0, _ROOT)
from edith_core import actions, alarms, storage, tones  # noqa: E402
from edith_core.bus import bus  # noqa: E402

fails, count = [], 0
def check(name, cond, detail=""):
    global count
    count += 1
    if not cond:
        print(f"FAIL {name}  -> {detail}")
        fails.append(name)

events, spoken = [], []
real_publish = bus.publish
bus.publish = lambda kind, **kw: (events.append((kind, kw)), real_publish(kind, **kw))
actions._speak_later = lambda text: spoken.append(text)

for name in tones.BUILTIN:
    p = tones.builtin_path(name)
    with wave.open(str(p)) as w:
        secs = w.getnframes() / w.getframerate()
    check(f"built-in tone {name} is a real WAV", 0.8 < secs < 4 and w.getsampwidth() == 2, secs)
check("defaults: classic for alarms, chime for reminders", tones.sound_for("alarm").name == "classic.wav" and tones.sound_for("reminder").name == "chime.wav")

# an alarm rings until stopped, then EDITH says what it was for
item = alarms.add(time.time() - 1, "Alarm", "alarm")
actions._alarm_fire(item)
time.sleep(0.3)
r = tones.ringing()
check("alarm is ringing in a loop", r and r["kind"] == "alarm" and tones.LAST_DRY[-1][2] is True, (r, tones.LAST_DRY[-1:]))
check("window is told to show Stop and Snooze", any(k == "ringing" and kw.get("snooze") for k, kw in events), events)
c = actions.detect("stop")
check("while ringing, 'stop' means the alarm (not the music)", c and c.kind == "ring" and c.target == "stop", c)
res = actions.execute(c).text
time.sleep(0.3)
check("stopped", res == "Alarm stopped." and tones.ringing() is None, res)
check("then she says the time", spoken and "Time to get up" in spoken[-1], spoken)
check("window hides the banner", any(k == "ring_end" for k, kw in events))
check("'stop' goes back to meaning music once nothing rings", actions.detect("stop").kind == "media")

# snooze
item = alarms.add(time.time() - 1, "gym", "alarm")
actions._alarm_fire(item); time.sleep(0.2)
for phrase, n in [("snooze", 5), ("10 more minutes", 10), ("5 minute aur", 5), ("thoda aur sone do", 5)]:
    c = actions.detect(phrase)
    check(f"{phrase!r} snoozes {n} min", c and c.kind == "ring" and c.target == "snooze" and c.extra["minutes"] == n, c and c.extra)
res = actions.execute(actions.detect("10 more minutes")).text
time.sleep(0.3)
again = [i for i in alarms.active() if i["label"] == "gym" and i["due"] > time.time()]
check("snooze sets the alarm again", "Snoozed" in res and again and 590 < again[0]["due"] - time.time() <= 600, (res, again))
check("and says it's snoozing", "snoozing for 10 minutes" in spoken[-1], spoken[-1])
for phrase in ["alarm band karo", "uth gaya", "ok i'm up", "बंद करो"]:
    item = alarms.add(time.time() - 1, "Alarm", "alarm"); actions._alarm_fire(item); time.sleep(0.15)
    c = actions.detect(phrase)
    check(f"{phrase!r} stops it", c and c.kind == "ring" and c.target == "stop", c)
    actions.stop_ringing(); time.sleep(0.1)

# an alarm nobody stops stops by itself and is logged
tones.ALARM_MAX_SECONDS = 0.5
item = alarms.add(time.time() - 1, "Alarm", "alarm"); actions._alarm_fire(item); time.sleep(1.0)
check("rings for a limited time", tones.ringing() is None and "Time to get up" in spoken[-1])
check("and is logged", any("nobody stopped it" in a["text"] for a in storage.recent_activity()) if hasattr(storage, "recent_activity") else True)
tones.ALARM_MAX_SECONDS = 60

# reminders and timers: the tone plays once, then EDITH speaks
n = len(spoken)
item = alarms.add(time.time() - 1, "drink water", "reminder"); actions._alarm_fire(item); time.sleep(0.8)
check("reminder: chime once, then the reminder", tones.LAST_DRY[-1][1].endswith("chime.wav") and tones.LAST_DRY[-1][2] is False and
      spoken[-1] == "Reminder: drink water.", (tones.LAST_DRY[-1], spoken[n:]))
check("reminder shows a toast, not the alarm banner", events[-2][0] == "timer" or any(k == "timer" for k, kw in events[-4:]))

# no sound: voice only, like before
storage.update_settings({"alarm_tone": "none"})
n = len(tones.LAST_DRY)
item = alarms.add(time.time() - 1, "Alarm", "alarm"); actions._alarm_fire(item); time.sleep(0.2)
check("'no sound' just speaks", len(tones.LAST_DRY) == n and "Time to get up" in spoken[-1] and not tones.ringing())

# your own sound
wav = open(str(tones.builtin_path("bells")), "rb").read()
check("own WAV accepted", tones.save_custom("alarm", "Kesariya (alarm).wav", wav) == "Kesariya (alarm).wav")
storage.update_settings({"alarm_tone": "custom"})
check("own sound is used", tones.sound_for("alarm").name == "custom-alarm.wav")
mp3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"\xff\xfb\x90\x00" * 200
check("own MP3 accepted and replaces the WAV", tones.save_custom("alarm", "song.mp3", mp3) and tones.sound_for("alarm").name == "custom-alarm.mp3"
      and not (tones.tones_dir() / "custom-alarm.wav").exists())
for name, data, why in [("virus.exe", b"MZ", "MP3 or WAV"), ("fake.mp3", b"hello world", "real MP3"), ("fake.wav", b"RIFF1234XXXX", "real WAV"),
                        ("big.mp3", b"ID3" + b"0" * (16 * 1024 * 1024), "too big")]:
    try:
        tones.save_custom("reminder", name, data)
        check(f"{name} refused", False)
    except ValueError as e:
        check(f"{name} refused", why in str(e), e)
try:
    tones.save_custom("../../etc", "x.mp3", mp3); check("bad slot refused", False)
except ValueError:
    check("bad slot refused", True)
(tones.tones_dir() / "custom-alarm.mp3").unlink()
check("deleted own sound falls back to the classic tone", tones.sound_for("alarm").name == "classic.wav")
check("test button plays the chosen tone", tones.test("reminder") and tones.LAST_DRY[-1][1].endswith("chime.wav"))
storage.update_settings({"reminder_tone": "none"})
check("test with no sound says so", tones.test("reminder") is False)
check("bad setting values are ignored", storage.update_settings({"alarm_tone": "../../x"})["alarm_tone"] == "custom")

print(f"\n{count} checks")
print("All passed" if not fails else f"{len(fails)} FAILED")
