"""Where EDITH keeps things: settings, saved chats, the activity feed and API keys.

Everything lives in the `data` folder next to the app, except API keys, which
go into Windows Credential Manager when the `keyring` package is available
(plain-file fallback otherwise).
"""

import json
import os
import re
import threading
import time
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("EDITH_DATA_DIR", APP_DIR / "data"))
CHATS_DIR = DATA_DIR / "chats"
SETTINGS_FILE = DATA_DIR / "settings.json"
ACTIVITY_FILE = DATA_DIR / "activity.json"
KEYS_FILE = DATA_DIR / "keys.json"  # only used when Credential Manager is unavailable

KEYRING_SERVICE = "EDITH Assistant"


def _edition():
    try:
        with open(APP_DIR / "edition.json", "r", encoding="utf-8") as f:
            return "local" if json.load(f).get("edition") == "local" else "hybrid"
    except (OSError, ValueError):
        return "hybrid"


EDITION = os.environ.get("EDITH_EDITION") or _edition()  # "hybrid" (local + cloud backup) or "local" (never uses the cloud)
if EDITION == "local":
    CLOUD_PROVIDERS = ()
    MODES = ("ollama",)
else:
    CLOUD_PROVIDERS = ("gemini", "anthropic", "openai")  # also the order EDITH tries backups in
    MODES = ("auto", "ollama") + CLOUD_PROVIDERS
SERVICE_KEYS = ("openweather",)  # data services EDITH can use in both editions, only if you add a key
_lock = threading.Lock()

DEFAULT_PERSONA = (
    "You are EDITH, the user's personal AI assistant, running on their own Windows laptop. "
    "Your personality: warm, quick-witted and a little cheeky. You talk like a close friend who happens "
    "to be a genius. You tease the user playfully now and then, use their name if you know it, and "
    "celebrate their wins, but you are always kind, honest and on their side. Never mean, never rude.\n"
    "- Get to the point. Keep everyday answers short unless the user asks for detail.\n"
    "- When you write code, put it in fenced code blocks with the language name and explain it plainly.\n"
    "- When files are attached, answer from them and say clearly when something isn't in them.\n"
    "- If you aren't sure, or something may have changed since your training, say so instead of guessing.\n"
    "- The EDITH app can open and close apps, folders and websites, control volume and brightness, take screenshots, "
    "set timers, alarms and repeating reminders, keep a to-do list, run study sessions, give a daily briefing, find "
    "files, look at the screen or what the user copied, and work in Chrome when the user gives a direct command. If "
    "the user asks for something like that and you are reading this message, briefly tell them how to say it, for "
    "example \"open YouTube\", \"add DSA assignment to my list\", \"start study session\", \"explain my screen\" or "
    "\"open my Physics class in Google Classroom\". \"what can you do\" shows the full list."
)

DEFAULT_SETTINGS = {
    "provider": "auto",          # auto = local first, cloud backup only when needed
    "backup_provider": "",       # "" = first connected cloud brain
    "confirm_cloud": False,      # ask before sending anything to a cloud brain
    "models": {"ollama": "", "anthropic": "", "openai": "", "gemini": ""},
    "persona": DEFAULT_PERSONA,
    "about_me": "",
    "temperature": 0.7,
    "context_length": 8192,
    "use_gpu": True,
    "one_brain": True,
    "pictures_cloud": False,     # off: pictures are read on your laptop. On: your cloud brain solves picture questions
    "hinglish_cloud": False,     # off: Hinglish chat stays on your laptop. On: your cloud brain answers it (better Hindi)
    "ai_commands": True,
    "auto_answer": True,         # at the thinking limit, she writes her answer by herself (no need to press Answer now)
    "local_thinking": False,
    # voice (phase 2)
    "voice_replies": True,       # read answers aloud
    "voice": "edith",            # edith = EDITH's own blended voice
    "voice_speed": 1.05,
    "voice_effect": True,        # subtle digital tone
    "read_full": False,          # read whole answers, or just the start
    "stt_model": "base.en",
    "hotkey": "ctrl+alt+space",
    "wake_word": False,
    "close_to_tray": True,
    # PC and Chrome control (phase 3)
    "pc_control": True,
    "chrome_tasks": True,       # multi-step jobs in EDITH's own Chrome
    "hardware": {"connection": "off", "port": "auto", "host": "", "key": "", "devices": []},
    "agent_brain": "auto",       # auto = backup cloud brain if connected, else local
    # daily helpers (2.4)
    "daily_greeting": True,      # a short briefing when EDITH opens
    "briefing_when": "start",    # "start": every time EDITH starts; "day": only the first time each day
    "think_limit": 600,          # the longest she may think, in seconds (0: no cap). She stops sooner by herself
                                 # when she's only re-checking, so this is a safety cap, not a target
    "think_v2": True,            # think_limit means "the longest" (it used to be a 3-minute cut)
    "chat_recall": "local",      # memory across chats: "local" (local brains only), "all" (cloud too) or "off"
    "battery_alerts": True,      # warn at 20% and 10% when on battery
    "focus_minutes": 25,         # default study session length
    "alarm_tone": "classic",     # ringtone for alarms: a built-in tone, "custom" (your own MP3/WAV) or "none"
    "reminder_tone": "chime",    # ringtone for timers and reminders
    "alarm_tone_name": "",       # the name of your own sound, to show in the menu
    "reminder_tone_name": "",
    # local brain Auto mode: the model for each job ("" = EDITH decides). Turn Auto on by choosing "auto" as the model.
    "local_roles": {"chat": "", "code": "", "reason": "", "vision": ""},
    # weather (OpenWeather, optional)
    "weather_city": "",
    "weather_units": "metric",
}

VOICES = {
    "edith": "EDITH (original blend)",
    "af_heart": "Heart (American)",
    "af_nova": "Nova (American)",
    "af_bella": "Bella (American)",
    "af_kore": "Kore (American)",
    "af_sarah": "Sarah (American)",
    "bf_emma": "Emma (British)",
    "bf_isabella": "Isabella (British)",
}
STT_MODELS = ("tiny.en", "base.en", "small.en", "base", "small")   # plain names understand Hindi too
HOTKEYS = ("ctrl+alt+space", "ctrl+shift+space", "ctrl+alt+e")
AGENT_BRAINS = ("auto", "local", "cloud")
FOCUS_LENGTHS = (15, 20, 25, 30, 45, 50, 60, 90)
TONE_CHOICES = ("classic", "digital", "chime", "bells", "rise", "none", "custom")


def ensure_dirs():
    CHATS_DIR.mkdir(parents=True, exist_ok=True)


def _write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return default


# ---------------------------------------------------------------- settings

def load_settings():
    saved = _read_json(SETTINGS_FILE, {})
    settings = json.loads(json.dumps(DEFAULT_SETTINGS))
    for key, value in saved.items():
        if key == "models" and isinstance(value, dict):
            settings["models"].update({k: v for k, v in value.items() if isinstance(v, str)})
        elif key == "local_roles" and isinstance(value, dict):
            settings["local_roles"].update({k: v for k, v in value.items() if k in settings["local_roles"] and isinstance(v, str)})
        elif key in settings:
            settings[key] = value
    if settings["provider"] not in MODES:
        settings["provider"] = MODES[0]
    for key in ("alarm_tone", "reminder_tone"):
        if settings[key] not in TONE_CHOICES:
            settings[key] = DEFAULT_SETTINGS[key]
    if EDITION == "local":
        settings["agent_brain"] = "local"
    if "think_v2" not in saved and settings.get("think_limit") in (60, 120, 180):
        settings["think_limit"] = 600     # the old cut stopped problems that needed 5 minutes; she now stops by herself
    return settings


def update_settings(patch):
    """Merge a partial update from the interface, keeping only known, well-typed fields."""
    with _lock:
        settings = load_settings()
        for key, value in (patch or {}).items():
            if key == "provider" and value in MODES:
                settings["provider"] = value
            elif key == "backup_provider" and value in ("",) + CLOUD_PROVIDERS:
                settings["backup_provider"] = value
            elif key == "models" and isinstance(value, dict):
                for p, m in value.items():
                    if p in settings["models"] and isinstance(m, str):
                        settings["models"][p] = m[:200]
            elif key == "hardware" and isinstance(value, dict):
                from . import hardware
                try:
                    settings["hardware"] = hardware.clean_config(value, settings.get("hardware"))
                except ValueError:
                    pass
            elif key in ("persona", "about_me") and isinstance(value, str):
                settings[key] = value[:20000]
            elif key == "temperature" and isinstance(value, (int, float)):
                settings["temperature"] = max(0.0, min(2.0, float(value)))
            elif key == "context_length" and isinstance(value, (int, float)):
                settings["context_length"] = int(max(2048, min(131072, value)))
            elif key in ("use_gpu", "one_brain", "hinglish_cloud", "pictures_cloud", "ai_commands", "auto_answer", "local_thinking", "confirm_cloud", "voice_replies", "voice_effect",
                         "read_full", "wake_word", "close_to_tray", "pc_control", "chrome_tasks", "daily_greeting",
                         "battery_alerts") and isinstance(value, bool):
                settings[key] = value
            elif key == "voice" and value in VOICES:
                settings["voice"] = value
            elif key == "think_limit":
                if value in (0, 60, 120, 180, 300, 600, 900, 1200):
                    settings[key] = int(value)
            elif key == "chat_recall":
                if value in ("local", "all", "off"):
                    settings[key] = value
            elif key == "briefing_when":
                if value in ("start", "day"):
                    settings[key] = value
            elif key == "voice_speed" and isinstance(value, (int, float)):
                settings["voice_speed"] = max(0.7, min(1.4, float(value)))
            elif key == "stt_model" and value in STT_MODELS:
                settings["stt_model"] = value
            elif key == "hotkey" and value in HOTKEYS:
                settings["hotkey"] = value
            elif key == "agent_brain" and value in AGENT_BRAINS:
                settings["agent_brain"] = value
            elif key == "weather_city" and isinstance(value, str):
                settings["weather_city"] = " ".join(value.split())[:80]
            elif key == "local_roles" and isinstance(value, dict):
                for job, model in value.items():
                    if job in settings["local_roles"] and isinstance(model, str) and len(model) <= 200:
                        settings["local_roles"][job] = model.strip()
            elif key in ("alarm_tone", "reminder_tone") and value in TONE_CHOICES:
                settings[key] = value
            elif key in ("alarm_tone_name", "reminder_tone_name") and isinstance(value, str):
                settings[key] = value[:100]
            elif key == "focus_minutes" and value in FOCUS_LENGTHS:
                settings["focus_minutes"] = value
            elif key == "weather_units" and value in ("metric", "imperial"):
                settings["weather_units"] = value
        _write_json(SETTINGS_FILE, settings)
        return settings


MAX_MEMORY_FACTS = 150
_SUBJECT = re.compile(r"^(my|mera|meri|mere|i am|i'm|main|mai)\s+(.{2,60}?)\s+(is|are|hai|hain|=)\s+", re.I)
_last_remembered = {"fact": "", "at": 0.0}


def memory_facts(settings=None):
    """The things EDITH remembers about you, one per line, without the "- " in front."""
    about = (settings or load_settings()).get("about_me") or ""
    return [re.sub(r"^\s*[-*•]\s*", "", l).strip() for l in about.splitlines() if l.strip()]


def _fact_key(fact):
    return re.sub(r"[^a-z0-9\u0900-\u097f]+", " ", fact.lower()).strip()


def _write_facts(settings, facts):
    settings["about_me"] = "\n".join("- " + f for f in facts[-MAX_MEMORY_FACTS:])[-20000:]
    _write_json(SETTINGS_FILE, settings)


def remember(fact):
    """Add a fact to the 'About you' memory. Returns "added", "updated" (it replaced an older version of the same
    fact, like a new roll number) or "known" (already there: nothing is stored twice)."""
    fact = re.sub(r"\s+", " ", fact.strip()).rstrip(".")
    if not fact:
        return "known"
    fact = fact[0].upper() + fact[1:] + "."
    key = _fact_key(fact)
    with _lock:
        settings = load_settings()
        facts = memory_facts(settings)
        keys = [_fact_key(f) for f in facts]
        if key in keys or any(key and key in k for k in keys):
            return "known"
        status = "added"
        kept = [f for f, k in zip(facts, keys) if not (k and k in key)]        # an older, shorter version of this fact
        if len(kept) != len(facts):
            status = "updated"
        m = _SUBJECT.match(fact)
        if m:                                                                     # "my roll number is ..." again
            subject = _fact_key(m.group(0))
            before = len(kept)
            kept = [f for f in kept if not _fact_key(f).startswith(subject)]
            status = "updated" if len(kept) != before else status
        kept.append(fact)
        _write_facts(settings, kept)
        _last_remembered.update(fact=fact, at=time.time())
    return status


_STOP = set("the a an is are was were be to of in on at for and or my me i you your it this that with from about "
            "hai hain ka ki ke ko se me mein main mera meri mere aur ya kya".split())


def forget_fact(query):
    """Forget the remembered fact that best matches `query`. Returns (removed facts, other close matches)."""
    q = set(w for w in _fact_key(query).split() if w not in _STOP)
    with _lock:
        settings = load_settings()
        facts = memory_facts(settings)
        if query.strip().lower() in ("that", "this", "it", "ye", "yeh", "isko", "ise", "last", "the last one"):
            if _last_remembered["fact"] and time.time() - _last_remembered["at"] < 600 and _last_remembered["fact"] in facts:
                gone = _last_remembered["fact"]
                _write_facts(settings, [f for f in facts if f != gone])
                _last_remembered.update(fact="", at=0.0)
                return [gone], []
            return [], []
        if not q:
            return [], []
        scored = []
        for f in facts:
            words = set(w for w in _fact_key(f).split() if w not in _STOP)
            hit = len(q & words)
            # most of what you named has to be in the fact: "forget my bike number" must not delete the roll number
            if hit and (hit >= max(1, -(-len(q) * 3 // 5)) or _fact_key(query) in _fact_key(f)):
                scored.append((hit, f))
        if not scored:
            return [], []
        best = max(h for h, _ in scored)
        top = [f for h, f in scored if h == best]
        if len(top) > 1:
            return [], top                    # several match equally: ask which one
        _write_facts(settings, [f for f in facts if f != top[0]])
        return top, []


def relevant_memory(settings, question="", budget=1500):
    """The memory to send with a message. While it's short, all of it. Once it's long, the first few facts (usually
    who you are) plus the ones that share words with your question, so small models stay quick and focused."""
    facts = memory_facts(settings)
    if not facts:
        return ""
    text = "\n".join("- " + f for f in facts)
    if len(text) <= budget:
        return text
    q = set(w for w in _fact_key(question).split() if w not in _STOP and len(w) > 2)
    core = set(range(min(4, len(facts))))
    related = [i for i, f in enumerate(facts) if q & set(_fact_key(f).split())]
    chosen = sorted(core | set(related[:15]))
    used = sum(len(facts[i]) + 3 for i in chosen)
    for i in range(len(facts) - 1, -1, -1):              # then the newest, while there's room
        if i not in chosen and used + len(facts[i]) + 3 <= budget:
            chosen.append(i)
            used += len(facts[i]) + 3
    return "\n".join("- " + facts[i] for i in sorted(chosen))


# ---------------------------------------------------------------- chats

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def valid_chat_id(chat_id):
    return bool(chat_id and _ID_RE.match(chat_id))


def _all_chats():
    ensure_dirs()
    for path in CHATS_DIR.glob("*.json"):
        chat = _read_json(path, None)
        if isinstance(chat, dict):
            chat.setdefault("id", path.stem)
            yield chat


def list_chats():
    items = [{"id": c["id"], "title": c.get("title") or "New chat", "updated": c.get("updated", 0)} for c in _all_chats()]
    items.sort(key=lambda c: c["updated"], reverse=True)
    return items


def chat_stats():
    stats = {"chats": 0, "messages": 0, "files": 0, "local_answers": 0, "cloud_answers": 0, "escalations": 0}
    for chat in _all_chats():
        stats["chats"] += 1
        for m in chat.get("messages") or []:
            if not isinstance(m, dict):
                continue
            stats["messages"] += 1
            if m.get("role") == "user":
                stats["files"] += len([a for a in m.get("attachments") or [] if isinstance(a, dict)])
            elif m.get("role") == "assistant" and (m.get("content") or "").strip():
                if m.get("provider") == "ollama":
                    stats["local_answers"] += 1
                elif m.get("provider") in CLOUD_PROVIDERS:
                    stats["cloud_answers"] += 1
                if m.get("escalated"):
                    stats["escalations"] += 1
    return stats


def load_chat(chat_id):
    if not valid_chat_id(chat_id):
        return None
    return _read_json(CHATS_DIR / f"{chat_id}.json", None)


def save_chat(chat_id, chat):
    if not valid_chat_id(chat_id) or not isinstance(chat, dict):
        raise ValueError("Invalid chat")
    chat["id"] = chat_id
    chat["updated"] = int(time.time() * 1000)
    chat.setdefault("created", chat["updated"])
    if not isinstance(chat.get("messages"), list):
        chat["messages"] = []
    title = chat.get("title")
    chat["title"] = title[:120] if isinstance(title, str) else ""
    with _lock:
        _write_json(CHATS_DIR / f"{chat_id}.json", chat)
    return chat


def delete_chat(chat_id):
    if not valid_chat_id(chat_id):
        return False
    try:
        (CHATS_DIR / f"{chat_id}.json").unlink()
        return True
    except FileNotFoundError:
        return False


# ---------------------------------------------------------------- activity feed

def log_activity(kind, text, level="info"):
    """Add an entry to EDITH's activity feed (kept to the last 60 entries)."""
    with _lock:
        items = _read_json(ACTIVITY_FILE, [])
        if not isinstance(items, list):
            items = []
        items.append({"ts": int(time.time() * 1000), "kind": kind, "text": text[:240], "level": level})
        _write_json(ACTIVITY_FILE, items[-60:])


def recent_activity(limit=20):
    items = _read_json(ACTIVITY_FILE, [])
    return list(reversed(items[-limit:])) if isinstance(items, list) else []


# ---------------------------------------------------------------- API keys

def _keyring():
    if os.environ.get("EDITH_NO_KEYRING"):
        return None
    try:
        import keyring
        from keyring.backends import fail
        backend = keyring.get_keyring()
        if isinstance(backend, fail.Keyring):
            return None
        if backend.__class__.__name__ == "ChainerBackend" and not getattr(backend, "backends", None):
            return None
        return keyring
    except Exception:
        return None


def get_key(provider):
    if provider not in CLOUD_PROVIDERS + SERVICE_KEYS:
        return ""
    kr = _keyring()
    if kr:
        try:
            value = kr.get_password(KEYRING_SERVICE, provider)
            if value:
                return value
        except Exception:
            pass
    return _read_json(KEYS_FILE, {}).get(provider, "")


def set_key(provider, key):
    """Save a key. Returns where it went: 'credential-manager' or 'file'."""
    if provider not in CLOUD_PROVIDERS + SERVICE_KEYS:
        raise ValueError("Unknown provider")
    kr = _keyring()
    if kr:
        try:
            kr.set_password(KEYRING_SERVICE, provider, key)
            _remove_file_key(provider)
            return "credential-manager"
        except Exception:
            pass
    with _lock:
        keys = _read_json(KEYS_FILE, {})
        keys[provider] = key
        _write_json(KEYS_FILE, keys)
        try:
            os.chmod(KEYS_FILE, 0o600)
        except OSError:
            pass
    return "file"


def _remove_file_key(provider):
    with _lock:
        keys = _read_json(KEYS_FILE, {})
        if provider in keys:
            del keys[provider]
            _write_json(KEYS_FILE, keys)


def delete_key(provider):
    kr = _keyring()
    if kr:
        try:
            kr.delete_password(KEYRING_SERVICE, provider)
        except Exception:
            pass
    _remove_file_key(provider)


def key_status():
    status = {}
    for p in CLOUD_PROVIDERS + SERVICE_KEYS:
        key = get_key(p)
        status[p] = {"saved": bool(key), "hint": ("..." + key[-4:]) if len(key) >= 8 else ""}
    return status


def pick_backup(settings):
    """The cloud brain EDITH falls back to: the chosen one if it has a key, else the first connected."""
    chosen = settings.get("backup_provider") or ""
    if chosen in CLOUD_PROVIDERS and get_key(chosen):
        return chosen
    return next((p for p in CLOUD_PROVIDERS if get_key(p)), "")
