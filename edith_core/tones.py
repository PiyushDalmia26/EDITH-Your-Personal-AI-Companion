"""Ringtones for alarms, timers and reminders.

- Built-in tones are made by EDITH herself the first time (small WAV files in data/tones), so nothing is downloaded.
- You can also pick your own MP3 or WAV song. It's copied into data/tones.
- Alarms ring until you press Stop or Snooze (or say "stop" / "snooze"), for up to a minute. Timers and reminders
  play their tone once. Then EDITH says what the alarm or reminder was for.

Playback uses Windows' built-in media player (MCI), so no extra packages are needed.
"""
import array
import math
import os
import re
import sys
import threading
import time

from . import storage

WINDOWS = sys.platform == "win32"
DRY_RUN = bool(os.environ.get("EDITH_DRY_ACTIONS")) or not WINDOWS
LAST_DRY = []
RATE = 22050
ALARM_MAX_SECONDS = 60
MAX_CUSTOM_BYTES = 15 * 1024 * 1024
BUILTIN = {"classic": "Classic alarm clock", "digital": "Digital beeps", "chime": "Gentle chime", "bells": "Soft bells",
           "rise": "Rising tone"}
CHOICES = tuple(BUILTIN) + ("none", "custom")
DEFAULTS = {"alarm": "classic", "reminder": "chime"}


def tones_dir():
    d = storage.DATA_DIR / "tones"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ----------------------------------------------------------------------------- making the built-in tones

def _note(freq, secs, volume=0.5, decay=0.0, harmonics=((1, 1.0),), attack=0.01):
    n = int(RATE * secs)
    out = []
    for i in range(n):
        t = i / RATE
        env = min(1.0, t / attack) if attack else 1.0
        if decay:
            env *= math.exp(-decay * t)
        release = min(1.0, (n - i) / (RATE * 0.01))         # no clicks at the end
        v = sum(a * math.sin(2 * math.pi * freq * h * t) for h, a in harmonics)
        out.append(volume * env * release * v)
    return out


def _silence(secs):
    return [0.0] * int(RATE * secs)


def _mix(*tracks):
    n = max(len(t) for t in tracks)
    return [sum(t[i] for t in tracks if i < len(t)) for i in range(n)]


def _make(name):
    if name == "classic":           # beep-beep-beep-beep, pause
        beep = _note(1046, 0.09, 0.55, harmonics=((1, 1.0), (2, 0.25)))
        gap = _silence(0.07)
        return (beep + gap) * 4 + _silence(0.55)
    if name == "digital":
        a, b = _note(1318, 0.07, 0.45), _note(1568, 0.07, 0.45)
        return (a + _silence(0.03) + b + _silence(0.03)) * 3 + _silence(0.6)
    if name == "chime":             # three soft notes going up
        bell = ((1, 1.0), (2, 0.35), (3, 0.12))
        notes = [_silence(i * 0.28) + _note(f, 1.6, 0.32, decay=2.6, harmonics=bell) for i, f in enumerate((659, 784, 1047))]
        return _mix(*notes) + _silence(0.4)
    if name == "bells":
        bell = ((1, 1.0), (2.76, 0.4), (5.4, 0.18))
        strike = lambda f: _note(f, 2.2, 0.3, decay=1.6, harmonics=bell, attack=0.003)  # noqa: E731
        return _mix(strike(880), _silence(0.55) + strike(660)) + _silence(0.3)
    if name == "rise":              # gets a little more urgent each time
        seq = []
        for i, f in enumerate((523, 659, 784, 1047)):
            seq += _note(f, 0.16, 0.25 + i * 0.1, harmonics=((1, 1.0), (2, 0.2))) + _silence(0.06)
        return seq + _silence(0.5)
    raise ValueError(name)


def builtin_path(name):
    """The WAV file for a built-in tone, made the first time it's needed."""
    if name not in BUILTIN:
        raise ValueError("unknown tone")
    path = tones_dir() / f"{name}.wav"
    if not path.exists() or path.stat().st_size < 1000:
        samples = _make(name)
        peak = max(1e-9, max(abs(s) for s in samples))
        scale = 0.85 / peak if peak > 0.85 else 1.0
        data = array.array("h", (int(max(-1.0, min(1.0, s * scale)) * 32767) for s in samples))
        import wave
        tmp = path.with_suffix(".tmp")
        with wave.open(str(tmp), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(data.tobytes())
        os.replace(tmp, path)
    return path


# ----------------------------------------------------------------------------- your own sound

def custom_path(which):
    for ext in (".mp3", ".wav"):
        p = tones_dir() / f"custom-{which}{ext}"
        if p.exists():
            return p
    return None


def save_custom(which, name, data):
    """Keep a copy of the user's MP3 or WAV as the alarm or reminder sound. Returns the shown name."""
    if which not in DEFAULTS:
        raise ValueError("Choose alarm or reminder.")
    ext = os.path.splitext(name or "")[1].lower()
    if ext not in (".mp3", ".wav"):
        raise ValueError("Pick an MP3 or WAV file.")
    if not data or len(data) > MAX_CUSTOM_BYTES:
        raise ValueError("That file is too big. Pick one under 15 MB.")
    looks_right = (data[:4] == b"RIFF" and data[8:12] == b"WAVE") if ext == ".wav" else \
        (data[:3] == b"ID3" or (data[0] == 0xFF and (data[1] & 0xE0) == 0xE0))
    if not looks_right:
        raise ValueError(f"That doesn't look like a real {ext[1:].upper()} file.")
    for old in (".mp3", ".wav"):
        p = tones_dir() / f"custom-{which}{old}"
        if p.exists():
            p.unlink()
    path = tones_dir() / f"custom-{which}{ext}"
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    shown = re.sub(r"[^\w .()&'-]+", "", os.path.basename(name))[:80] or f"Your sound{ext}"
    return shown


def sound_for(which, settings=None):
    """The file to play for "alarm" or "reminder", or None for EDITH's voice only."""
    settings = settings or storage.load_settings()
    choice = settings.get(f"{which}_tone") or DEFAULTS[which]
    if choice == "none":
        return None
    if choice == "custom":
        return custom_path(which) or builtin_path(DEFAULTS[which])
    return builtin_path(choice if choice in BUILTIN else DEFAULTS[which])


# ----------------------------------------------------------------------------- playing

class _Player:
    def __init__(self):
        self.stop_event = threading.Event()
        self.thread = None
        self.info = None          # what's ringing: {"id", "label", "kind", "text", "started"}
        self.lock = threading.Lock()

    def ringing(self):
        return self.info if self.thread and self.thread.is_alive() else None

    def stop(self):
        self.stop_event.set()
        t = self.thread
        if t and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=3)

    def play(self, path, loop, max_seconds, info=None, on_end=None):
        """Play `path` (looping for alarms) on a background thread until stopped or `max_seconds` pass."""
        self.stop()
        self.stop_event = threading.Event()
        stop_event = self.stop_event
        self.info = info if info is not None else {}      # the caller's own dict, so Snooze can mark it
        self.info["started"] = time.time()

        def run():
            reason = "stopped"
            try:
                reason = _play_file(path, loop, max_seconds, stop_event)
            except Exception as e:
                print("ringtone:", e, flush=True)
                reason = "error"
            finally:
                if on_end:
                    try:
                        on_end(reason)
                    except Exception as e:
                        print("ringtone end:", e, flush=True)

        self.thread = threading.Thread(target=run, daemon=True, name="edith-ring")
        self.thread.start()


def _mci(cmd):
    import ctypes
    buf = ctypes.create_unicode_buffer(256)
    err = ctypes.windll.winmm.mciSendStringW(cmd, buf, 255, 0)
    return err, buf.value


def _play_file(path, loop, max_seconds, stop_event):
    """Returns "stopped" (someone pressed Stop), "timeout" or "finished"."""
    if DRY_RUN:
        LAST_DRY.append(("play", str(path), loop))
        del LAST_DRY[:-30]
        wait = max_seconds if loop else min(max_seconds, float(os.environ.get("EDITH_FAKE_TONE_SECONDS", "0.3")))
        return "stopped" if stop_event.wait(wait) else ("timeout" if loop else "finished")
    alias = "edithring"
    _mci(f"close {alias}")
    err, _ = _mci(f'open "{path}" type mpegvideo alias {alias}')
    if err:
        raise RuntimeError(f"can't open the sound (MCI error {err})")
    try:
        _mci(f"play {alias} repeat" if loop else f"play {alias}")
        end = time.time() + max_seconds
        while time.time() < end:
            if stop_event.wait(0.2):
                return "stopped"
            if not loop:
                _, mode = _mci(f"status {alias} mode")
                if mode and mode.lower() not in ("playing", "seeking", "not ready"):
                    return "finished"
        return "timeout"
    finally:
        _mci(f"stop {alias}")
        _mci(f"close {alias}")


player = _Player()


def ringing():
    return player.ringing()


def stop():
    """Stop whatever is ringing. Returns what was ringing, or None."""
    info = player.ringing()
    if info:
        info["stopped_by_user"] = True
    player.stop()
    return info


def test(which):
    """Play the chosen sound for a few seconds (the Test button)."""
    path = sound_for(which)
    if not path:
        return False
    player.play(path, loop=False, max_seconds=6, info={"kind": "test"})
    return True
