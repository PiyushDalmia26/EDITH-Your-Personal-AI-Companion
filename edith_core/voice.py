"""EDITH's voice: listening (speech to text) and speaking (text to speech), all on the laptop.

- Listening uses faster-whisper (an open speech-recognition model) on the processor.
- Speaking uses Kokoro (an open, Apache-licensed voice model). EDITH's default voice is an
  original blend of two of its voices, with an optional subtle digital tone.
- The global shortcut (default Ctrl+Alt+Space) works even when EDITH's window is hidden.
Models download once on first use (speech recognition ~75-250 MB, voice ~120 MB).
"""

import math
import os
import queue
import re
import threading
import time
import urllib.request
import wave
from pathlib import Path

from . import hindi, storage
from .bus import bus

MODELS_DIR = storage.DATA_DIR / "models"
_KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
# The fp16 voice model makes speech about 2.5x faster than the int8 one on laptop processors (measured: 1.7x
# real time against 0.6x), so EDITH can prepare the next sentence before the current one ends: no gaps.
VOICE_MODEL = "kokoro-v1.0.fp16.onnx"
OLD_VOICE_MODEL = "kokoro-v1.0.int8.onnx"      # what 2.4.4 and earlier downloaded: used until the faster one is in
VOICE_STYLES = "voices-v1.0.bin"
KOKORO_FILES = {VOICE_MODEL: _KOKORO_URL + VOICE_MODEL, VOICE_STYLES: _KOKORO_URL + VOICE_STYLES}
EDITH_BLEND = {"af_heart": 0.6, "af_nova": 0.4}
EDITH_HINDI_BLEND = {"hf_alpha": 0.6, "hf_beta": 0.4}   # used for replies written in Devanagari
SAMPLE_LINE = "Hi, I'm EDITH. Systems are online, and I'm ready when you are. Try not to break anything."
WAKE_RE = re.compile(r"\b(?:hey|hi|ok|okay|hello)?[\s,]*(?:edith|edit|eddie|edie|edyth|editha)\b[\s,.!?]*", re.I)
HOTKEY_MAP = {"ctrl+alt+space": "<ctrl>+<alt>+<space>", "ctrl+shift+space": "<ctrl>+<shift>+<space>",
              "ctrl+alt+e": "<ctrl>+<alt>+e"}


def _try_import(name):
    try:
        return __import__(name)
    except Exception:  # missing package, or no audio/display system
        return None


def features():
    return {
        "speech_to_text": _try_import("faster_whisper") is not None,
        "text_to_speech": _try_import("kokoro_onnx") is not None,
        "audio": _try_import("sounddevice") is not None,
        "hotkey": _try_import("pynput") is not None,
    }


def _kokoro_dir():
    return Path(os.environ.get("EDITH_KOKORO_DIR") or MODELS_DIR / "kokoro")


# ----------------------------------------------------------------------------- text helpers

_GREEK = {"alpha": "alpha", "beta": "beta", "gamma": "gamma", "delta": "delta", "Delta": "delta", "theta": "theta",
          "lambda": "lambda", "mu": "mu", "pi": "pi", "sigma": "sigma", "Sigma": "sigma", "omega": "omega",
          "Omega": "ohms", "phi": "phi", "epsilon": "epsilon", "rho": "rho", "tau": "tau", "eta": "eta"}
_TEX_WORDS = [(r"\\times|\\cdot", " times "), (r"\\div", " divided by "), (r"\\pm", " plus or minus "),
              (r"\\leq?|\\leqslant", " less than or equal to "), (r"\\geq?|\\geqslant", " greater than or equal to "),
              (r"\\neq|\\ne\b", " not equal to "), (r"\\approx", " approximately "), (r"\\infty", " infinity "),
              (r"\\to|\\rightarrow|\\Rightarrow|\\implies", " gives "), (r"\\int", " the integral of "),
              (r"\\sum", " the sum of "), (r"\\lim", " the limit "), (r"\\partial", " partial "), (r"\\degree|\^\\circ", " degrees "),
              (r"\\quad|\\qquad|\\,|\\;|\\!|\\ ", " ")]


def math_speech(tex):
    """LaTeX to words: \\frac{5}{2} -> "5 over 2", x^2 -> "x squared", \\sqrt{x} -> "the square root of x"."""
    t = tex
    t = re.sub(r"\\(?:text|mathrm|mathbf|operatorname|textbf|mbox)\{([^{}]*)\}", r" \1 ", t)
    t = re.sub(r"\\boxed\{", "{", t)
    for _ in range(4):          # inner fractions and roots first
        t = re.sub(r"\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}", r" \1 over \2 ", t)
        t = re.sub(r"\\sqrt\[(\d)\]\{([^{}]*)\}", lambda m: f" the {'cube' if m.group(1) == '3' else m.group(1) + 'th'} root of {m.group(2)} ", t)
        t = re.sub(r"\\sqrt\{([^{}]*)\}", r" the square root of \1 ", t)
    t = re.sub(r"\\int_\{?([^{}\s^]+)\}?\^\{?([^{}\s]+)\}?", r" the integral from \1 to \2 of ", t)
    t = re.sub(r"\\sum_\{?([^{}\s^]+)\}?\^\{?([^{}\s]+)\}?", r" the sum from \1 to \2 of ", t)
    t = re.sub(r"\^\{?2\}?(?![\d])", " squared ", t)
    t = re.sub(r"\^\{?3\}?(?![\d])", " cubed ", t)
    t = re.sub(r"\^\{([^{}]*)\}|\^(\w)", lambda m: f" to the power {m.group(1) or m.group(2)} ", t)
    t = re.sub(r"_\{([^{}]*)\}|_(\w)", lambda m: f" {m.group(1) or m.group(2)} ", t)
    for pattern, words in _TEX_WORDS:
        t = re.sub(pattern, words, t)
    t = re.sub(r"\\(sin|cos|tan|log|ln|exp|det)\b", r" \1 ", t)
    t = re.sub(r"\\([A-Za-z]+)", lambda m: f" {_GREEK.get(m.group(1), '')} ", t)
    t = re.sub(r"\\begin\{\w+\}|\\end\{\w+\}|&|\\\\", " ", t)
    t = t.replace("=", " equals ").replace("+", " plus ").replace("−", " minus ")
    t = re.sub(r"(?<=\s)-(?=\s)|(?<=\w)\s*-\s*(?=\w)", " minus ", t)
    t = re.sub(r"[{}]", " ", t)
    t = re.sub(r"\s+([,.;:])", r"\1", t)
    return re.sub(r"\s+", " ", t).strip()


def speech_text(md):
    """Turn a markdown answer into something pleasant to hear."""
    t = re.sub(r"```.*?```", " I've put the code on screen. ", md or "", flags=re.S)
    t = re.sub(r"\$\$(.+?)\$\$|\\\[(.+?)\\\]", lambda m: f" {math_speech(m.group(1) or m.group(2))}. ", t, flags=re.S)
    t = re.sub(r"\\\((.+?)\\\)", lambda m: f" {math_speech(m.group(1))} ", t, flags=re.S)
    t = re.sub(r"(?<![\w$\\])\$(?!\s)([^$\n]{1,400}?)(?<!\s)\$(?![\d$])", lambda m: f" {math_speech(m.group(1))} ", t)
    t = re.sub(r"```.*$", " ", t, flags=re.S)
    t = re.sub(r"<think>.*?</think>", " ", t, flags=re.S)
    t = re.sub(r"^.*</think>", " ", t, flags=re.S)      # thinking whose opening tag went missing
    t = re.sub(r"<think>.*$", " ", t, flags=re.S)       # still thinking
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"https?://\S+", "a link", t)
    t = re.sub(r"^\s{0,3}#{1,6}\s*", "", t, flags=re.M)
    t = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", t, flags=re.M)
    t = re.sub(r"^\|.*\|\s*$", " ", t, flags=re.M)
    t = re.sub(r"[*_~>#|]+", "", t)
    t = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    return re.sub(r"\s+", " ", t).strip()


def split_sentences(text):
    parts = re.split(r"(?<=[.!?…।])\s+(?=[A-Z0-9\"'“(\u0900-\u097F])", text)
    out = []
    for p in parts:
        p = p.strip()
        while len(p) > 260:  # very long sentence: break at a comma
            cut = p.rfind(", ", 0, 240)
            cut = cut if cut > 60 else 240
            out.append(p[:cut + 1].strip())
            p = p[cut + 1:].strip()
        if p:
            out.append(p)
    return out


def speakable_prefix(text):
    """The part of a still-streaming answer that is safe to read now (ends on a full sentence, no open code block)."""
    start = text.rfind("<think>")
    if start != -1 and "</think>" not in text[start:]:
        text = text[:start]                              # don't read thinking out loud
    if text.count("```") % 2 == 1:
        text = text[:text.rfind("```")]
    m = None
    for m in re.finditer(r"[.!?…।](?=\s)", text):
        pass
    return text[:m.end()] if m else ""


# ----------------------------------------------------------------------------- audio helpers

def _beep(freq=880, ms=110, sr=24000, vol=0.18):
    import numpy as np
    t = np.arange(int(sr * ms / 1000)) / sr
    env = np.minimum(1, np.minimum(t / 0.01, (t[-1] - t) / 0.03))
    return (vol * np.sin(2 * math.pi * freq * t) * env).astype("float32"), sr


def _digital(x, sr):
    import numpy as np
    y = x.astype("float32").copy()
    for delay, gain in ((0.011, 0.22), (0.023, 0.12)):
        d = int(delay * sr)
        y[d:] += gain * x[:-d]
    hp = y - np.convolve(y, np.ones(24, dtype="float32") / 24, mode="same")  # gentle high-pass for a crisper edge
    y = 0.8 * y + 0.35 * hp
    peak = float(np.abs(y).max()) or 1.0
    return (y * (0.92 / peak)).astype("float32")


SENTENCE_PAUSE = 0.12   # a short breath between sentences
TAIL_PAD = 0.3          # quiet at the very end, so the last word is never the last thing in the speakers' buffer
DRAIN_EXTRA = 0.25      # after the last write, wait this long beyond the sound card's own delay before closing
PLAY_CHUNK = 2048       # about 85 ms of audio: how quickly "stop" takes effect


def _with_pause(x, sr, pause=SENTENCE_PAUSE):
    """Soften the clip's edges (no clicks) and add a short pause after it."""
    import numpy as np
    y = x.astype("float32").copy()
    n = min(len(y) // 4, int(0.006 * sr))
    if n > 1:
        y[:n] *= np.linspace(0, 1, n, dtype="float32")
        y[-n:] *= np.linspace(1, 0, n, dtype="float32")
    return np.concatenate([y, np.zeros(int(pause * sr), dtype="float32")])


def _read_wav(path):
    import numpy as np
    with wave.open(str(path), "rb") as w:
        sr, n, ch, width = w.getframerate(), w.getnframes(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(n)
    x = np.frombuffer(raw, dtype="<i2" if width == 2 else "<i4").astype("float32")
    x /= 32768.0 if width == 2 else 2147483648.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    if sr != 16000:
        x = np.interp(np.linspace(0, len(x), int(len(x) * 16000 / sr), endpoint=False), np.arange(len(x)), x).astype("float32")
    return x


def _write_wav(path, x, sr):
    import numpy as np
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


# ----------------------------------------------------------------------------- the manager

class VoiceManager:
    def __init__(self):
        self.state = "idle"
        self._tts = None
        self._stt = None
        self._stt_name = ""
        self._styles = {}
        self._tts_model = ""
        self._upgrading = False
        self._load_lock = threading.Lock()
        self.mic_lock = threading.Lock()
        self._speak_q = queue.Queue()        # sentences waiting to be turned into audio
        self._audio_q = queue.Queue(maxsize=4)   # audio made ahead, waiting to be played
        self._speaker = None                 # makes the audio, one sentence ahead of what's playing
        self._player = None                  # plays it through one open sound stream
        self._synth_busy = False
        self._gen = 0                        # goes up on every stop: anything made before a stop is dropped
        self._stop_speaking = threading.Event()
        self._end_listening = threading.Event()
        self._sessions = {}
        self._hotkeys = None
        self._wake_thread = None
        self.download = None  # {"what", "done", "total"} while a model downloads
        self.out_dir = os.environ.get("EDITH_TEST_AUDIO_OUT")  # tests: write speech to files instead of playing

    # -------------------------------------------------------------- state
    def _set_state(self, state, **extra):
        self.state = state
        bus.publish("voice_state", state=state, **extra)

    def status(self):
        f = features()
        folder = _kokoro_dir()
        tts_ready = (folder / VOICE_STYLES).exists() and any((folder / m).exists() for m in (VOICE_MODEL, OLD_VOICE_MODEL))
        return {"features": f, "state": self.state, "tts_downloaded": tts_ready, "download": self.download,
                "hotkey_active": self._hotkeys is not None,
                "can_listen": f["speech_to_text"] and (f["audio"] or bool(os.environ.get("EDITH_TEST_AUDIO"))),
                "can_speak": f["text_to_speech"] and (f["audio"] or bool(self.out_dir))}

    # -------------------------------------------------------------- models
    def _download(self, url, dest, label):
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done, last = 0, 0.0
            while True:
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if time.time() - last > 0.4:
                    self.download = {"what": label, "done": done, "total": total}
                    bus.publish("voice_download", **self.download)
                    last = time.time()
        if total and done != total:
            tmp.unlink(missing_ok=True)
            self.download = None
            raise OSError(f"the download stopped early ({done} of {total} bytes)")
        os.replace(tmp, dest)
        self.download = None
        bus.publish("voice_download", what=label, done=1, total=1, finished=True)

    def _ensure_tts(self):
        with self._load_lock:
            folder = _kokoro_dir()
            fast, old = folder / VOICE_MODEL, folder / OLD_VOICE_MODEL
            if self._tts is not None and not (self._tts_model == OLD_VOICE_MODEL and fast.exists()):
                return self._tts
            from kokoro_onnx import Kokoro
            if not (folder / VOICE_STYLES).exists():
                self._download(KOKORO_FILES[VOICE_STYLES], folder / VOICE_STYLES, "EDITH's voice (one-time download)")
            if not fast.exists() and not old.exists():
                self._download(KOKORO_FILES[VOICE_MODEL], fast, "EDITH's voice (one-time download, about 170 MB)")
            model = fast if fast.exists() else old
            tts = Kokoro(str(model), str(folder / VOICE_STYLES))
            self._tts, self._tts_model, self._styles = tts, model.name, {}
            if model == old:
                self._get_faster_voice()           # keep speaking with the old one while the faster one downloads
            elif old.exists():
                try:
                    old.unlink()                   # the faster one works: free the space
                except OSError:
                    pass
            return self._tts

    def _get_faster_voice(self):
        if self._upgrading:
            return
        self._upgrading = True

        def run():
            folder = _kokoro_dir()
            try:
                self._download(KOKORO_FILES[VOICE_MODEL], folder / VOICE_MODEL,
                               "A faster voice for EDITH, so she doesn't pause between sentences (one-time, about 170 MB)")
            except Exception as e:                 # offline: try again next time she speaks
                bus.publish("voice_error", message=f"Couldn't download the faster voice yet: {e}")
            finally:
                self._upgrading = False
        threading.Thread(target=run, daemon=True, name="edith-voice-upgrade").start()

    def _style(self, voice):
        if voice in self._styles:
            return self._styles[voice]
        tts = self._ensure_tts()
        if voice == "edith":
            style = sum(tts.get_voice_style(v) * w for v, w in EDITH_BLEND.items())
        elif voice == "edith_hi":
            style = sum(tts.get_voice_style(v) * w for v, w in EDITH_HINDI_BLEND.items())
        else:
            style = tts.get_voice_style(voice)
        self._styles[voice] = style
        return style

    def _ensure_stt(self, name):
        with self._load_lock:
            if self._stt is not None and self._stt_name == name:
                return self._stt
            from faster_whisper import WhisperModel
            self._set_state("loading", text="Loading speech recognition (the first time it downloads, about 75–250 MB)…")
            self._stt = WhisperModel(name, device="cpu", compute_type="int8", download_root=str(MODELS_DIR / "whisper"))
            self._stt_name = name
            return self._stt

    # -------------------------------------------------------------- speaking
    def synthesize(self, text, voice=None, speed=None, effect=None):
        settings = storage.load_settings()
        voice = voice or settings.get("voice", "edith")
        speed = speed or settings.get("voice_speed", 1.05)
        effect = settings.get("voice_effect", True) if effect is None else effect
        lang = "en-gb" if voice.startswith("bf_") else "en-us"
        if hindi.has_devanagari(text):           # Hindi reply: read it with EDITH's Hindi voice
            voice, lang = ("edith_hi" if not voice.startswith(("hf_", "hm_")) else voice), "hi"
        samples, sr = self._ensure_tts().create(text, voice=self._style(voice), speed=float(speed), lang=lang)
        if effect:
            samples = _digital(samples, sr)
        return samples, sr

    def _speaker_loop(self):
        """Turns queued sentences into audio while the previous one is still playing, so there's no gap."""
        while True:
            text, voice, gen = self._speak_q.get()
            if gen != self._gen:
                continue
            self._synth_busy = True
            try:
                samples, sr = self.synthesize(text, voice=voice)
                samples = _with_pause(samples, sr)
                while gen == self._gen:
                    try:
                        self._audio_q.put((samples, sr, gen, text), timeout=0.2)
                        break
                    except queue.Full:
                        continue
            except Exception as e:
                bus.publish("voice_error", message=f"EDITH couldn't speak: {e}")
            finally:
                self._synth_busy = False

    def _more_coming(self):
        return self._synth_busy or not self._speak_q.empty() or not self._audio_q.empty()

    def _player_loop(self):
        """Plays the audio through one sound stream that stays open between sentences. The stream is closed only
        after everything has reached the speakers, so the last word isn't cut off."""
        import numpy as np
        stream, stream_sr = None, None
        while True:
            try:
                samples, sr, gen, text = self._audio_q.get(timeout=0.5 if stream is not None or self.state == "speaking" else None)
            except queue.Empty:
                if self._more_coming():
                    continue                     # the next sentence is still being made: keep the stream open
                if stream is not None:
                    self._finish_stream(stream, stream_sr)
                    stream = None
                if self.state == "speaking" and not self._more_coming():
                    self._set_state("idle")
                continue
            if gen != self._gen:
                continue
            self._set_state("speaking", text=text)
            if self.out_dir:
                Path(self.out_dir).mkdir(parents=True, exist_ok=True)
                _write_wav(Path(self.out_dir) / f"say-{int(time.time() * 1000)}.wav", samples, sr)
                time.sleep(min(len(samples) / sr, 0.2))
                continue
            try:
                import sounddevice as sd
                if stream is None or stream_sr != sr:
                    if stream is not None:
                        self._finish_stream(stream, stream_sr)
                    stream = sd.OutputStream(samplerate=sr, channels=1, dtype="float32")
                    stream.start()
                    stream_sr = sr
                for i in range(0, len(samples), PLAY_CHUNK):
                    if gen != self._gen:
                        break
                    stream.write(np.ascontiguousarray(samples[i:i + PLAY_CHUNK]))
                if gen != self._gen:             # stopped: cut it off now
                    try:
                        stream.abort()
                        stream.close()
                    except Exception:
                        pass
                    stream = None
            except Exception as e:
                bus.publish("voice_error", message=f"EDITH couldn't play her voice: {e}")
                stream = None

    @staticmethod
    def _finish_stream(stream, sr):
        """Let the last word reach the speakers. Windows' default sound system can hold back half a second of audio
        and drop it when the stream closes, so wait out the card's own delay before closing."""
        import numpy as np
        try:
            stream.write(np.zeros(int(TAIL_PAD * (sr or 24000)), dtype="float32"))
            try:
                delay = float(stream.latency)
            except Exception:
                delay = 0.5
            time.sleep(min(max(delay, 0.05), 1.5) + DRAIN_EXTRA)
            stream.stop()
            stream.close()
        except Exception:
            pass

    def _drop_queued(self):
        self._gen += 1
        for q in (self._speak_q, self._audio_q):
            while True:
                try:
                    q.get_nowait()
                except queue.Empty:
                    break

    def say(self, text, session=None, final=False, interrupt=False, voice=None, clean=True):
        """Queue text to be spoken. With a session id, answers can be sent piece by piece while they stream."""
        if not self.status()["can_speak"]:
            return False
        if interrupt:
            self.stop()
        self._stop_speaking.clear()
        if self._speaker is None or not self._speaker.is_alive():
            self._speaker = threading.Thread(target=self._speaker_loop, daemon=True, name="edith-speaker")
            self._speaker.start()
        if self._player is None or not self._player.is_alive():
            self._player = threading.Thread(target=self._player_loop, daemon=True, name="edith-player")
            self._player.start()
        gen = self._gen
        read_full = storage.load_settings().get("read_full", False)
        sess = self._sessions.setdefault(session, {"count": 0, "dropped": False, "ts": time.time()}) if session else None
        for sentence in split_sentences(speech_text(text) if clean else text):
            if sess is not None and not read_full and sess["count"] >= 3:
                sess["dropped"] = True
                continue
            if sess is not None:
                sess["count"] += 1
            self._speak_q.put((sentence, voice, gen))
        if sess is not None and final:
            if sess["dropped"]:
                self._speak_q.put(("The rest is on screen.", voice, gen))
            self._sessions.pop(session, None)
        for k in [k for k, v in self._sessions.items() if time.time() - v["ts"] > 600]:
            self._sessions.pop(k, None)
        return True

    def stop(self):
        self._stop_speaking.set()
        self._drop_queued()
        if not self.out_dir:
            sd = _try_import("sounddevice")
            if sd:
                try:
                    sd.stop()
                except Exception:
                    pass
        self._end_listening.set()
        if self.state in ("speaking", "listening"):
            self._set_state("idle")

    def _play_beep(self, high=True):
        if self.out_dir or not features()["audio"]:
            return
        try:
            import sounddevice as sd
            tone, sr = _beep(880 if high else 520)
            sd.play(tone, sr)
            sd.wait()
        except Exception:
            pass

    # -------------------------------------------------------------- listening
    def record(self, max_wait=8.0, max_len=20.0, silence=0.9):
        """Record until the speaker pauses. Returns float32 16 kHz audio, or None if nothing was said."""
        import numpy as np
        self._end_listening.clear()
        test = os.environ.get("EDITH_TEST_AUDIO")
        if test:
            audio = _read_wav(test)
            for i in range(5):
                bus.publish("voice_level", level=0.3 + 0.1 * i)
                time.sleep(0.05)
            return audio
        import sounddevice as sd
        sr, block = 16000, 480
        frames, preroll, noise = [], [], []
        started, silent, t0, last_level = False, 0.0, time.time(), 0.0
        with sd.InputStream(samplerate=sr, channels=1, dtype="float32", blocksize=block) as stream:
            while True:
                if self._end_listening.is_set():
                    break
                data, _ = stream.read(block)
                x = data[:, 0].copy()
                rms = float(np.sqrt(np.mean(x * x)) + 1e-9)
                if time.time() - last_level > 0.08:
                    bus.publish("voice_level", level=min(1.0, rms * 12))
                    last_level = time.time()
                if len(noise) < 10:
                    noise.append(rms)
                floor = sorted(noise)[len(noise) // 2] if noise else 0.005
                loud = rms > max(0.012, floor * 3.0)
                if started:
                    frames.append(x)
                    silent = 0.0 if loud else silent + block / sr
                    if silent >= silence:
                        break
                else:
                    preroll = (preroll + [x])[-10:]
                    if loud:
                        started = True
                        frames = preroll[:]
                    elif time.time() - t0 > max_wait:
                        return None
                if time.time() - t0 > max_len:
                    break
        return np.concatenate(frames) if frames else None

    def transcribe(self, audio):
        fake = os.environ.get("EDITH_FAKE_STT")
        if fake is not None:
            return fake
        settings = storage.load_settings()
        name = settings.get("stt_model", "base.en")
        model = self._ensure_stt(name)
        opts = dict(beam_size=1, vad_filter=True, condition_on_previous_text=False)
        if name.endswith(".en"):
            segments, _info = model.transcribe(audio, language="en", initial_prompt="EDITH, Google Classroom, YouTube, Python.",
                                               **opts)
            return " ".join(s.text.strip() for s in segments).strip()
        # Hindi + English: let Whisper pick, but only between Hindi and English (it sometimes guesses Urdu)
        segments, info = model.transcribe(audio, language=None, initial_prompt="EDITH, YouTube, Chrome. Haan, theek hai.",
                                          **opts)
        if info.language not in ("en", "hi"):
            probs = dict(info.all_language_probs or [])
            lang = "hi" if probs.get("hi", 0) + probs.get("ur", 0) >= probs.get("en", 0) else "en"
            segments, info = model.transcribe(audio, language=lang, **opts)
        return " ".join(s.text.strip() for s in segments).strip()

    def listen_once(self):
        """Record and transcribe one utterance. Returns text ('' if nothing was heard)."""
        if not self.mic_lock.acquire(blocking=False):
            self._end_listening.set()  # second press: finish the current recording now
            return None
        try:
            self.stop_speaking_only()
            self._set_state("listening")
            self._play_beep(True)
            audio = self.record()
            if audio is None or len(audio) < 3200:
                self._set_state("idle")
                return ""
            self._set_state("transcribing")
            text = self.transcribe(audio)
            self._set_state("idle")
            return text
        except Exception:
            self._set_state("idle")
            raise
        finally:
            self.mic_lock.release()

    def stop_speaking_only(self):
        self._stop_speaking.set()
        self._drop_queued()
        if not self.out_dir:
            sd = _try_import("sounddevice")
            if sd:
                try:
                    sd.stop()
                except Exception:
                    pass

    # -------------------------------------------------------------- full conversation (shortcut / wake word)
    def converse(self, text=None):
        try:
            if text is None:
                text = self.listen_once()
                if text is None:
                    return
            if not text.strip():
                self.say("Sorry, I didn't catch that.", interrupt=True)
                return
            bus.publish("voice_heard", text=text)
            if bus.ui_active():
                bus.publish("voice_input", text=text)  # the open window sends it like a typed message
            else:
                self._answer_headless(text)
        except Exception as e:
            bus.publish("voice_error", message=str(e))
            self.say("Something went wrong with my voice. Open EDITH to see what happened.")

    def _answer_headless(self, text):
        from . import assistant
        settings = storage.load_settings()
        day = time.strftime("%Y%m%d")
        chat_id = f"voice-{day}"
        chat = storage.load_chat(chat_id) or {"title": f"Voice chat, {time.strftime('%d %b %Y')}", "messages": []}
        chat["messages"].append({"role": "user", "content": text, "display": text, "via": "voice",
                                 "attachments": [], "images": [], "ts": int(time.time() * 1000)})
        history = assistant.clean_messages(chat["messages"])
        reply = {"role": "assistant", "content": "", "thinking": "", "provider": "", "model": "", "ts": int(time.time() * 1000)}
        session = f"headless-{time.time()}"
        spoken = {"upto": 0}

        def emit(ev):
            kind = ev.get("type")
            if kind == "route":
                reply.update(provider=ev["provider"], model=ev["model"])
                if ev.get("escalated"):
                    reply.update(escalated=True, reason=ev.get("reason"), content="")
                    spoken["upto"] = 0
            elif kind == "text":
                reply["content"] += ev["text"]
                ready = speakable_prefix(reply["content"])
                if len(ready) > spoken["upto"]:
                    self.say(ready[spoken["upto"]:], session=session)
                    spoken["upto"] = len(ready)
            elif kind == "thinking":
                reply["thinking"] += ev.get("text") or ""
            elif kind == "unthink":
                reply["content"] = reply["thinking"] + reply["content"]
                reply["thinking"] = ""
            elif kind == "task":
                reply["task_id"] = ev["task_id"]
            elif kind == "attach":   # EDITH read the screen, clipboard or a file (or a picture's text) for this question
                q = chat["messages"][-1]
                q.update(content=ev["content"], images=ev["images"],
                         attachments=(q.get("attachments") or []) + list(ev.get("attachments") or []))
            elif kind == "read" and ev.get("stage") == "done":
                reply["read"] = {"model": ev["model"], "text": ev["text"]}
            elif kind == "error":
                reply["error"] = ev["message"]
            elif kind == "confirm":
                reply["confirm"] = {"provider": ev["provider"], "reason": ev["reason"]}

        mode = settings.get("provider", "auto")
        model = settings["models"].get("ollama" if mode in ("auto", "ollama") else mode, "")
        self._set_state("thinking")
        assistant.Turn(emit, settings).respond(mode, model, history, spoken=True)
        rest = reply["content"][spoken["upto"]:]
        if reply.get("error") and not reply["content"]:
            self.say("I hit a problem: " + reply["error"], interrupt=True)
        elif reply.get("confirm"):
            self.say("That one needs a cloud brain, and you asked me to check first. Open EDITH to approve it.")
        else:
            self.say(rest, session=session, final=True)
        if self.state == "thinking":
            self._set_state("idle")
        if not reply.get("confirm"):
            reply["ts"] = int(time.time() * 1000)          # when the answer arrived
            chat["messages"].append(reply)
            storage.save_chat(chat_id, chat)
        bus.publish("chats_changed")

    # -------------------------------------------------------------- shortcut and wake word
    def start_background(self):
        self.restart_hotkey()
        self.restart_wake_word()

    def restart_hotkey(self):
        if self._hotkeys is not None:
            try:
                self._hotkeys.stop()
            except Exception:
                pass
            self._hotkeys = None
        if os.environ.get("EDITH_NO_HOTKEY"):
            return
        pynput = _try_import("pynput")
        if not pynput:
            return
        try:
            from pynput import keyboard
            combo = HOTKEY_MAP.get(storage.load_settings().get("hotkey"), HOTKEY_MAP["ctrl+alt+space"])
            self._hotkeys = keyboard.GlobalHotKeys({combo: self.on_hotkey})
            self._hotkeys.daemon = True
            self._hotkeys.start()
        except Exception:
            self._hotkeys = None

    def on_hotkey(self):
        if self.mic_lock.locked():
            self._end_listening.set()
            return
        threading.Thread(target=self.converse, daemon=True, name="edith-converse").start()

    def restart_wake_word(self):
        if storage.load_settings().get("wake_word") and (self._wake_thread is None or not self._wake_thread.is_alive()):
            self._wake_thread = threading.Thread(target=self._wake_loop, daemon=True, name="edith-wake")
            self._wake_thread.start()

    def _wake_loop(self):
        """Experimental: listen for "Hey EDITH" using short speech snippets (only runs while switched on)."""
        if not (features()["audio"] and features()["speech_to_text"]):
            return
        while storage.load_settings().get("wake_word"):
            if not self.mic_lock.acquire(blocking=False):
                time.sleep(0.5)
                continue
            heard = ""
            try:
                audio = self.record(max_wait=30, max_len=4.0, silence=0.5)
                if audio is not None and len(audio) > 4000:
                    heard = self.transcribe(audio)
            except Exception:
                time.sleep(2)
            finally:
                self.mic_lock.release()
            m = WAKE_RE.search(heard or "")
            if m:
                rest = heard[m.end():].strip()
                self._play_beep(True)
                self.converse(rest if len(rest.split()) >= 2 else None)


manager = VoiceManager()
