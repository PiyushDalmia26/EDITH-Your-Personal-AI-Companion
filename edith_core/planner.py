"""Your day with EDITH: a to-do list, study sessions (Pomodoro style) and a daily briefing.

- To-dos are saved in data/todos.json.
- Study sessions: focus for N minutes, then a short break. Time studied is logged in data/study.json,
  so EDITH can tell you how much you studied today, this week, and your streak.
- The briefing ("good morning", "aaj ka plan") pulls together the date, weather, today's alarms and
  reminders, your to-dos and your study streak. Everything except the weather works offline.
"""
import re
import threading
import time
import uuid
from datetime import date, datetime, timedelta

from . import storage
from .bus import bus

MAX_TODOS = 200
_lock = threading.Lock()


def _say(en, hi, text):
    from .smart import say
    return say(en, hi, text)


def _hi(text):
    from .smart import hinglish
    return hinglish(text)


# ============================================================================= to-dos

def _todo_file():
    return storage.DATA_DIR / "todos.json"


def todos():
    data = storage._read_json(_todo_file(), [])
    return [t for t in data if isinstance(t, dict) and isinstance(t.get("text"), str) and t.get("id")] if isinstance(data, list) else []


def _save_todos(items):
    storage._write_json(_todo_file(), items[-MAX_TODOS:])
    bus.publish("todos")


def open_todos():
    return [t for t in todos() if not t.get("done")]


def add_todo(text):
    text = " ".join((text or "").split()).strip(" .,:;-")[:160]
    if not text:
        raise ValueError("What should I add?")
    text = text[0].upper() + text[1:]
    with _lock:
        items = todos()
        for t in items:
            if not t.get("done") and t["text"].lower() == text.lower():
                return t, False
        if len([t for t in items if not t.get("done")]) >= MAX_TODOS:
            raise ValueError("Your list is full (200 things). Tick a few off first.")
        item = {"id": uuid.uuid4().hex[:8], "text": text, "done": False, "created": time.time()}
        items.append(item)
        _save_todos(items)
    return item, True


def set_done(todo_id, done=True):
    with _lock:
        items = todos()
        for t in items:
            if t["id"] == todo_id:
                t["done"] = bool(done)
                t["done_at"] = time.time() if done else None
                _save_todos(items)
                return t
    return None


def remove_todo(todo_id):
    with _lock:
        items = todos()
        keep = [t for t in items if t["id"] != todo_id]
        if len(keep) == len(items):
            return False
        _save_todos(keep)
    return True


def clear_done():
    with _lock:
        items = todos()
        keep = [t for t in items if not t.get("done")]
        n = len(items) - len(keep)
        if n:
            _save_todos(keep)
    return n


def clear_all():
    with _lock:
        n = len(todos())
        if n:
            _save_todos([])
    return n


_SMALL_WORDS = {"the", "a", "an", "my", "to", "of", "for", "and", "on", "in", "ka", "ki", "ke", "wala", "wali", "wale",
                "item", "task", "todo", "thing"}


def _key_words(text):
    return [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _SMALL_WORDS and len(w) > 1]


def find_todos(phrase, only_open=True):
    """To-dos that match what the user said ("dsa" matches "Finish DSA assignment"), or a number from the list."""
    items = open_todos() if only_open else todos()
    phrase = phrase.strip().lower()
    m = re.fullmatch(r"(?:number\s+|no\.?\s*|#)?(\d{1,3})(?:st|nd|rd|th)?(?:\s+(?:one|wala|wali|item|number))?", phrase)
    if m:
        n = int(m.group(1))
        return [items[n - 1]] if 1 <= n <= len(items) else []
    ordinals = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "last": -1, "pehla": 1, "pehli": 1,
                "dusra": 2, "dusri": 2, "teesra": 3, "teesri": 3, "aakhri": -1}
    m = re.fullmatch(r"(?:the\s+)?(" + "|".join(ordinals) + r")(?:\s+(?:one|wala|wali|item|thing|task|todo))?", phrase)
    if m and items:
        n = ordinals[m.group(1)]
        return [items[n - 1 if n > 0 else -1]] if abs(n) <= len(items) else []
    words = _key_words(phrase)
    if not words:
        return []
    exact = [t for t in items if t["text"].lower() == phrase]
    if exact:
        return exact
    hits = []
    for t in items:
        tw = set(_key_words(t["text"]))
        if all(any(w == x or (len(w) >= 3 and (x.startswith(w) or w.startswith(x) and len(x) >= 3)) for x in tw) for w in words):
            hits.append(t)
    return hits


def todo_list_text(text=""):
    items = open_todos()
    done_today = [t for t in todos() if t.get("done") and (t.get("done_at") or 0) > time.time() - 86400]
    if not items:
        extra = _say(f" You ticked off {len(done_today)} today. Nice.", f" Aaj {len(done_today)} kaam khatam kiye, badhiya.", text) if done_today else ""
        return _say("Your to-do list is empty." + extra + " Say “add <something> to my list” to add one.",
                    "Tumhari to-do list khaali hai." + extra + " “list mein <kaam> daal do” bolo toh add kar dungi.", text)
    lines = [f"{i}. {t['text']}" for i, t in enumerate(items[:15], 1)]
    more = f"\n…and {len(items) - 15} more on the Tasks page." if len(items) > 15 else ""
    head = _say(f"You have {len(items)} thing{'s' if len(items) != 1 else ''} to do:",
                f"Tumhari list mein {len(items)} kaam hain:", text)
    return head + "\n" + "\n".join(lines) + more


# ============================================================================= study sessions

DEFAULT_FOCUS = 25
_study_lock = threading.Lock()


def _study_file():
    return storage.DATA_DIR / "study.json"


def _study():
    data = storage._read_json(_study_file(), {})
    if not isinstance(data, dict):
        data = {}
    data.setdefault("current", None)
    data.setdefault("log", [])
    return data


def _save_study(data):
    data["log"] = data["log"][-600:]
    storage._write_json(_study_file(), data)
    bus.publish("study")


def current_session():
    return _study()["current"]


def _log_minutes(data, minutes, topic, start):
    if minutes >= 1:
        data["log"].append({"date": datetime.fromtimestamp(start).strftime("%Y-%m-%d"), "minutes": int(round(minutes)),
                            "topic": topic, "start": start})


def start_study(minutes=None, topic=""):
    minutes = int(minutes or storage.load_settings().get("focus_minutes", DEFAULT_FOCUS))
    if not 1 <= minutes <= 240:
        raise ValueError("Study sessions can be 1 minute to 4 hours long.")
    topic = " ".join((topic or "").split())[:60]
    with _study_lock:
        data = _study()
        cur = data["current"]
        if cur and cur["phase"] == "focus":
            done = (time.time() - cur["start"]) / 60
            _log_minutes(data, min(done, cur["minutes"]), cur.get("topic", ""), cur["start"])
        now = time.time()
        brk = 10 if minutes >= 50 else 5
        data["current"] = {"id": uuid.uuid4().hex[:8], "phase": "focus", "topic": topic, "start": now,
                           "end": now + minutes * 60, "minutes": minutes, "break_minutes": brk}
        _save_study(data)
        return data["current"]


def stop_study():
    """End the session now. Returns minutes studied in it (0 if it was a break)."""
    with _study_lock:
        data = _study()
        cur = data["current"]
        if not cur:
            return None
        studied = 0
        if cur["phase"] == "focus":
            studied = min((time.time() - cur["start"]) / 60, cur["minutes"])
            _log_minutes(data, studied, cur.get("topic", ""), cur["start"])
        data["current"] = None
        _save_study(data)
        return int(round(studied))


def take_break():
    """Switch from focus to the break now."""
    with _study_lock:
        data = _study()
        cur = data["current"]
        if not cur or cur["phase"] != "focus":
            return None
        studied = min((time.time() - cur["start"]) / 60, cur["minutes"])
        _log_minutes(data, studied, cur.get("topic", ""), cur["start"])
        now = time.time()
        data["current"] = dict(cur, phase="break", start=now, end=now + cur["break_minutes"] * 60)
        _save_study(data)
        return int(round(studied)), cur["break_minutes"]


def study_stats(today=None):
    today = today or date.today()
    by_day = {}
    for e in _study()["log"]:
        if isinstance(e, dict) and isinstance(e.get("minutes"), int):
            by_day[e.get("date")] = by_day.get(e.get("date"), 0) + e["minutes"]
    week = [(today - timedelta(days=i)) for i in range(6, -1, -1)]
    days = [{"date": d.isoformat(), "label": d.strftime("%a"), "minutes": by_day.get(d.isoformat(), 0)} for d in week]
    monday = today - timedelta(days=today.weekday())
    this_week = sum(m for d, m in by_day.items() if d and d >= monday.isoformat() and d <= today.isoformat())
    streak, d = 0, today
    if not by_day.get(d.isoformat()):
        d -= timedelta(days=1)          # the streak is still alive if you studied yesterday
    while by_day.get(d.isoformat()):
        streak += 1
        d -= timedelta(days=1)
    return {"today": by_day.get(today.isoformat(), 0), "yesterday": by_day.get((today - timedelta(days=1)).isoformat(), 0),
            "week": this_week, "streak": streak, "days": days}


def mins_text(m):
    m = int(m)
    if m < 60:
        return f"{m} minute{'s' if m != 1 else ''}"
    h, r = divmod(m, 60)
    return f"{h} hour{'s' if h != 1 else ''}" + (f" {r} min" if r else "")


def study_stats_text(text="", when="today"):
    st = study_stats()
    hi = _hi(text)
    streak = st["streak"]
    streak_en = f" You're on a {streak}-day streak." if streak >= 2 else ""
    streak_hi = f" {streak} din se lagataar padh rahe ho." if streak >= 2 else ""
    cur = current_session()
    now_line = ""
    if cur and cur["phase"] == "focus":
        left = max(0, cur["end"] - time.time()) / 60
        now_line = (f" Abhi ek session chal raha hai, {mins_text(round(left))} baaki." if hi else
                    f" A session is running now, {mins_text(round(left))} to go.")
    if when == "week":
        if hi:
            return f"Is hafte tumne {mins_text(st['week'])} padhai ki.{streak_hi}{now_line}"
        return f"You've studied {mins_text(st['week'])} this week.{streak_en}{now_line}"
    if not st["today"]:
        if hi:
            return f"Aaj abhi tak koi study session nahi hua.{streak_hi} “padhai mode on” bolo, shuru karte hain!{now_line}"
        return f"No study sessions yet today.{streak_en} Say “start study session” and let's go.{now_line}"
    if hi:
        return f"Aaj tumne {mins_text(st['today'])} padhai ki, aur is hafte {mins_text(st['week'])}.{streak_hi}{now_line}"
    return f"You've studied {mins_text(st['today'])} today and {mins_text(st['week'])} this week.{streak_en}{now_line}"


_watch = {"thread": None}


def _session_tick(fire):
    with _study_lock:
        data = _study()
        cur = data["current"]
        if not cur or time.time() < cur["end"]:
            return
        late = time.time() - cur["end"]
        if cur["phase"] == "focus":
            _log_minutes(data, cur["minutes"], cur.get("topic", ""), cur["start"])
            if late > 600:
                data["current"] = None
                _save_study(data)
                storage.log_activity("system", f"A {cur['minutes']}-minute study session finished while EDITH was closed.")
                return
            now = time.time()
            data["current"] = dict(cur, phase="break", start=now, end=now + cur["break_minutes"] * 60)
            _save_study(data)
            st = study_stats()
            fire(f"Focus session done: {mins_text(cur['minutes'])}. Take a {cur['break_minutes']} minute break. "
                 f"That's {mins_text(st['today'])} today.")
        else:
            data["current"] = None
            _save_study(data)
            if late <= 600:
                fire("Break's over. Ready for another round? Say “start study session”.")


def start_watch(fire):
    if _watch["thread"] is not None:
        return

    def loop():
        while True:
            try:
                _session_tick(fire)
            except Exception as e:
                print("study watch:", e, flush=True)
            time.sleep(1)

    _watch["thread"] = threading.Thread(target=loop, daemon=True, name="edith-study")
    _watch["thread"].start()


# ============================================================================= briefing

def first_name(settings=None):
    """The user's first name from the Memory page ("My name is Aarav", "I'm Aarav Sharma", "call me Aarav")."""
    about = (settings or storage.load_settings()).get("about_me") or ""
    for pattern in (r"\b(?i:call me|you can call me|my name is|my name's|i am|i'm|mera naam)\s+([A-Z][a-z]{1,20})\b",
                    r"\b(?i:name)\s*[:=-]\s*([A-Z][a-z]{1,20})\b"):
        m = re.search(pattern, about)
        if m and m.group(1).lower() not in ("a", "an", "the", "in", "studying", "student", "from", "currently", "not"):
            return m.group(1)
    return ""


def _greeting(now):
    h = now.hour
    return "Good morning" if 4 <= h < 12 else "Good afternoon" if 12 <= h < 17 else "Good evening" if 17 <= h < 22 else "Hey"


def _today_alarms(now):
    from . import alarms
    end = datetime.combine(now.date(), datetime.max.time()).timestamp()
    return [a for a in alarms.active() if a["due"] <= end]


def _weather_line(settings):
    if not storage.get_key("openweather") or not settings.get("weather_city"):
        return ""
    try:
        from . import weather
        return weather.answer("", "now", settings)
    except Exception:
        return ""


def briefing(text="", settings=None, now=None, include_weather=True):
    settings = settings or storage.load_settings()
    now = now or datetime.now()
    hi = _hi(text)
    name = first_name(settings)
    greet = _greeting(now)
    who = f", {name}" if name else ""
    clock = now.strftime("%I:%M %p").lstrip("0").lower()
    day = f"{now.strftime('%A')}, {now.day} {now.strftime('%B')}"
    lines = [f"{greet}{who}! It's {day}, {clock}." if not hi else f"{greet}{who}! Aaj {day} hai, {clock} ho rahe hain."]
    if re.match(r"^(?:good )?morning|^gm\b|^(?:su|shubh |subh )prabhat", (text or "").lower().strip()) and now.hour >= 12:
        late = (f"Good morning{who}? It's {clock}, sleepyhead. But okay, good morning! It's {day}." if not hi else
                f"Good morning{who}? {clock} ho gaye hain, Kumbhkaran! Chalo, good morning. Aaj {day} hai.")
        lines = [late]
    if include_weather:
        w = _weather_line(settings)
        if w:
            lines.append(w)
    from . import alarms
    today = _today_alarms(now)
    if today:
        bits = []
        for a in today[:3]:
            label = a["label"] if a["label"] not in ("Timer", "Alarm", "Reminder") else a["kind"]
            bits.append(f"{label} {alarms.describe(a)}")
        more = f" and {len(today) - 3} more" if len(today) > 3 else ""
        lines.append(("Aaj ke reminders: " if hi else "Coming up today: ") + "; ".join(bits) + more + ".")
    items = open_todos()
    if items:
        top = ", ".join(t["text"] for t in items[:3])
        more = (f" aur {len(items) - 3} aur" if hi else f", plus {len(items) - 3} more") if len(items) > 3 else ""
        lines.append((f"Tumhari list mein {len(items)} kaam hain: {top}{more}." if hi else
                      f"On your list ({len(items)}): {top}{more}."))
    st = study_stats(now.date())
    if st["today"]:
        lines.append(f"Aaj tak {mins_text(st['today'])} padhai ho chuki hai." if hi else f"You've studied {mins_text(st['today'])} so far today.")
    elif st["yesterday"]:
        streak = f", {st['streak']} din ki streak" if st["streak"] >= 2 and hi else f", a {st['streak']}-day streak" if st["streak"] >= 2 else ""
        lines.append(f"Kal tumne {mins_text(st['yesterday'])} padhai ki{streak}. Aaj bhi karte hain?" if hi else
                     f"Yesterday you studied {mins_text(st['yesterday'])}{streak}. Keep it going today?")
    from . import pcinfo
    b = pcinfo.battery()
    if b and not b["plugged"] and b["percent"] <= 30:
        lines.append(f"Battery sirf {b['percent']}% hai, charger paas rakhna." if hi else f"Battery's at {b['percent']}%, keep the charger close.")
    if len(lines) == 1:
        lines.append("Aaj ka din bilkul khaali hai. Kuch plan karein?" if hi else "Your day looks wide open. Want to plan something?")
    elif now.hour < 12:
        lines.append(("Chalo, aaj ka din badhiya banate hain." if hi else "Let's make it a good one."))
    return " ".join(lines)


def good_night(text="", settings=None, now=None):
    from . import alarms
    now = now or datetime.now()
    hi = _hi(text)
    name = first_name(settings)
    who = f", {name}" if name else ""
    wake = [a for a in alarms.active() if a["kind"] == "alarm" and now.timestamp() < a["due"] <= now.timestamp() + 16 * 3600]
    st = study_stats(now.date())
    lines = [f"Good night{who}!" if not hi else f"Good night{who}! Achhe se sona."]
    if st["today"]:
        lines.append(f"Aaj {mins_text(st['today'])} padhai ki, proud of you." if hi else f"You studied {mins_text(st['today'])} today. Proud of you.")
    if wake:
        lines.append(f"Alarm {alarms.describe(wake[0])} laga hai." if hi else f"Your alarm is set for {alarms.describe(wake[0])}.")
    else:
        lines.append("Kal ke liye koi alarm nahi hai. Chahiye toh bolo “subah 7 baje alarm lagao”." if hi else
                     "No alarm for tomorrow. If you want one, say “wake me at 7 am”.")
    left = open_todos()
    if left:
        lines.append(f"List mein {len(left)} kaam kal ke liye bache hain." if hi else f"{len(left)} thing{'s' if len(left) != 1 else ''} left on your list for tomorrow.")
    lines.append("Phone side mein rakh do." if hi else "Don't stay up scrolling.")
    return " ".join(lines)


# The first time EDITH's window opens each day, it can greet you with the briefing.
_briefed_this_run = False


def auto_briefing(settings=None, now=None):
    """The briefing when EDITH's window opens: every time EDITH starts (default), or only the first time each day."""
    global _briefed_this_run
    settings = settings or storage.load_settings()
    if not settings.get("daily_greeting", True):
        return ""
    now = now or datetime.now()
    if settings.get("briefing_when", "start") != "day":
        if _briefed_this_run:            # the window reopened from the tray, or reloaded: not a new start
            return ""
        _briefed_this_run = True
        state_file = storage.DATA_DIR / "planner_state.json"
        state = storage._read_json(state_file, {})
        state = state if isinstance(state, dict) else {}
        state["greeted"] = now.date().isoformat()
        storage._write_json(state_file, state)
        return briefing("", settings, now)
    state_file = storage.DATA_DIR / "planner_state.json"
    state = storage._read_json(state_file, {})
    if not isinstance(state, dict):
        state = {}
    today = now.date().isoformat()
    if state.get("greeted") == today:
        return ""
    state["greeted"] = today
    storage._write_json(state_file, state)
    return briefing("", settings, now)


# ============================================================================= understanding requests

_LISTWORD = r"(?:(?:to-?do|to do|todo|task|tasks|shopping|kaam ki|kaam)\s+)?list"
_ADD_HI = r"(?:add karo|add kar do|add kardo|daal do|daalo|dalo|daal de|daal dena|likh do|likho|likh lo|likh le|jod do|add)"
_TODO_ADD = [
    r"^(?:add|put|write|note|jot down|note down|save|stick)\s+(?P<t>.+?)\s+(?:to|on|in|into)\s+(?:my\s+|the\s+)?" + _LISTWORD + r"$",
    r"^(?:add|create|make|new)\s+(?:a\s+|an\s+)?(?:to-?do|to do|todo|task)(?:\s+item)?\s*(?::|-|to|for|that says|called)?\s+(?P<t>.+)$",
    r"^(?:to-?do|todo)\s*[:\-]\s*(?P<t>.+)$",
    r"^(?:to do)\s*:\s*(?P<t>.+)$",
    r"^(?:meri\s+|mere\s+|apni\s+)?" + _LISTWORD + r"\s+(?:mein|me|main|par|pe)\s+(?P<t>.+?)\s+" + _ADD_HI + r"$",
    r"^(?P<t>.+?)\s+(?:ko\s+)?(?:meri\s+|mere\s+|apni\s+)?" + _LISTWORD + r"\s+(?:mein|me|main|par|pe)\s+" + _ADD_HI + r"$",
]
_TODO_SHOW = [
    r"^(?:show|read|tell me|check|open|view|display|see|give me|what(?:'s| is)|whats)?\s*(?:me\s+)?(?:my|the)\s+(?:to-?do|to do|todo|task)s?(?:\s+list)?$",
    r"^(?:show|read|open|check|view)\s+(?:me\s+)?(?:my|the)\s+list$",
    r"^what(?:'s| is|s)\s+on\s+(?:my|the)\s+" + _LISTWORD + r"(?:\s+today)?$",
    r"^(?:my\s+)?(?:to-?do|to do|todo)(?:\s+list)?$|^(?:my\s+)?(?:to-?dos|todos)$",
    r"^what do i (?:have|need) to do(?: today)?$|^what(?:'s| is) (?:left|pending) (?:on my list|to do)$|^what(?:'s| is) left to do$",
    r"^what are my (?:to-?dos|todos|tasks)(?: for today| today)?$",
    r"^(?:meri\s+|mere\s+)?" + _LISTWORD + r"\s+(?:dikhao|dikha do|batao|bata do|padho|padh do|sunao|kya hai|me kya hai|mein kya hai)$",
    r"^list\s+(?:mein|me)\s+kya(?: kya)? hai$",
    r"^(?:aaj\s+)?(?:kya kya|kya) karna (?:hai|baaki hai)(?: aaj)?$|^(?:aaj\s+)?(?:ke|ka)\s+kaam\s+(?:dikhao|batao|kya hai|kya hain)$",
    r"^(?:mere|meri)\s+(?:kaam|to-?dos|todos)\s+(?:dikhao|batao)$|^kaam (?:ki|ka) list(?: dikhao| batao)?$",
]
_TODO_DONE_EXPLICIT = [
    r"^mark\s+(?P<t>.+?)\s+(?:as\s+)?(?:done|complete|completed|finished)(?:\s+(?:on|from|in)\s+my\s+list)?$",
    r"^(?:tick off|tick|check off|cross off|cross out)\s+(?P<t>.+?)(?:\s+(?:as\s+)?(?:done|complete|completed|finished))?"
    r"(?:\s+(?:on|from|in)\s+my\s+list)?$",
    r"^(?:done|tick)\s+(?P<t>\d{1,3})$|^(?P<t2>\d{1,3})\s+(?:done|ho gaya|ho gayi|complete)$",
    r"^(?P<t>.+?)\s+(?:ko\s+)?(?:done mark karo|done mark kar do|done kar do|done karo|tick karo|tick kar do|complete mark karo)$",
]
_TODO_DONE_SOFT = [
    r"^(?:i(?:'ve| have)?\s+)?(?:finished|done with|completed|did)\s+(?P<t>.+)$",
    r"^(?:i'?m|i am)\s+done with\s+(?P<t>.+)$",
    r"^(?:complete)\s+(?P<t>.+)$",
    r"^(?P<t>.+?)\s+(?:is|are)\s+(?:done|finished|complete|completed)$",
    r"^(?P<t>.+?)\s+(?:ho gaya|ho gayi|ho gaye|kar liya|kar li|kar liye|done|khatam|khatam ho gaya|complete ho gaya|complete)(?:\s+hai)?$",
]
_TODO_REMOVE = [
    r"^(?:remove|delete|take off|drop|erase|strike)\s+(?P<t>.+?)\s+(?:from|off)\s+(?:my\s+|the\s+)?" + _LISTWORD + r"$",
    r"^(?:" + _LISTWORD + r")\s+(?:se|me se|mein se)\s+(?P<t>.+?)\s+(?:hatao|hata do|nikalo|nikal do|delete karo|delete kar do|remove karo|kaat do)$",
    r"^(?P<t>.+?)\s+(?:ko\s+)?(?:" + _LISTWORD + r")\s+se\s+(?:hatao|hata do|nikalo|nikal do|delete karo|delete kar do|remove karo|kaat do)$",
]
_TODO_CLEAR_DONE = re.compile(
    r"^(?:clear|empty|wipe|clean|clean up|tidy)\s+(?:up\s+)?(?:my\s+|the\s+)?" + _LISTWORD + r"$"
    r"|^(?:clear|remove|delete)\s+(?:all\s+)?(?:the\s+)?(?:done|finished|completed|ticked)(?:\s+(?:items|ones|tasks|to-?dos|todos|things))?$"
    r"|^(?:list|to-?do list)\s+(?:saaf karo|saaf kar do|clear karo|clear kar do)$")
_TODO_CLEAR_ALL = re.compile(
    r"^(?:delete|remove|clear|erase)\s+(?:everything|all items|all (?:my\s+)?(?:to-?dos|todos|tasks)|all the items)\s+(?:from|on|in)\s+(?:my\s+|the\s+)?" + _LISTWORD + r"$"
    r"|^(?:clear|delete)\s+all\s+(?:my\s+)?(?:to-?dos|todos)$|^(?:puri|poori|saari)\s+list\s+(?:delete karo|delete kar do|hata do|saaf karo|saaf kar do)$"
    r"|^(?:clear|delete|empty)\s+(?:my\s+)?(?:whole|entire)\s+" + _LISTWORD + r"$")

_N = r"(\d+(?:\.\d+)?)"
_FOCUSWORD = r"(?:study|focus|pomodoro|padhai|deep work|revision|reading)"
_STUDY_START = [
    r"^(?:start|begin|kick off|launch|turn on|switch on|activate|enable)\s+(?:a\s+|the\s+|my\s+)?(?:(?P<n>\d+(?:\.\d+)?)\s*(?P<u>minutes|hours)?\s+)?"
    + _FOCUSWORD + r"(?:\s+(?:session|mode|timer|time|block))?(?:\s+(?:for|of)\s+(?P<n2>\d+(?:\.\d+)?)\s*(?P<u2>minutes|hours))?"
    r"(?:\s+(?:for|on)\s+(?P<topic>[a-z][a-z0-9 +#.&-]{1,40}?))?$",
    r"^(?:start|begin)\s+(?:studying|focusing|revising)(?:\s+(?:for\s+)?(?P<n>\d+(?:\.\d+)?)\s*(?P<u>minutes|hours))?(?:\s+(?P<topic>[a-z][a-z0-9 +#.&-]{1,40}?))?$",
    r"^" + _FOCUSWORD + r"\s+mode(?:\s+(?:on|chalu karo|chalu kar do|on karo|on kar do|start karo|start kar do|activate))?$",
    r"^(?:pomodoro|start pomodoro|pomodoro timer|focus time|study time|deep work)$",
    r"^(?:i'?m going to|i will|i'll|gonna|time to|i want to|i need to)\s+(?:study|focus|revise)(?:\s+(?P<topic>[a-z][a-z0-9 +#.&-]{1,40}?))?"
    r"(?:\s+for\s+(?P<n>\d+(?:\.\d+)?)\s*(?P<u>minutes|hours))?$",
    r"^(?:study|focus|padhai|revise)\s+(?:for\s+)?(?P<n>\d+(?:\.\d+)?)\s*(?P<u>minutes|hours)(?:\s+(?:karni hai|karunga|karungi|karte hain|karo|start karo|shuru karo))?$",
    r"^(?:study|focus|revise)\s+(?P<topic>[a-z][a-z0-9 +#.&-]{1,40}?)\s+for\s+(?P<n>\d+(?:\.\d+)?)\s*(?P<u>minutes|hours)$",
    r"^(?:(?P<topic>[a-z][a-z0-9 +#.&-]{1,30}?)\s+(?:ki|ka)\s+)?(?P<n>\d+(?:\.\d+)?)\s*(?P<u>minutes|hours)?\s*(?:ki|ka|ke)?\s*" + _FOCUSWORD +
    r"(?:\s+(?:session|mode|timer))?(?:\s+(?:karni hai|karunga|karungi|karte hain|karo|start karo|start kar do|shuru karo|lagao|laga do|chalu karo))?$",
    r"^(?:(?P<topic>[a-z][a-z0-9 +#.&-]{1,30}?)\s+(?:ki|ka)\s+)?(?:padhai|study)\s+(?:shuru|start|chalu)\s*(?:karo|kar do|karte hain|karein|karna hai)?"
    r"(?:\s+(?P<n>\d+(?:\.\d+)?)\s*(?P<u>minutes|hours)\s*(?:ke liye)?)?$",
    r"^padhne baith(?:a|i|e|na)?\s*(?:raha|rahi|rahe|hai)?\s*(?:hoon|hun|hu|hain)?$|^(?:chalo\s+)?padhai karte hain$",
    r"^padhai ka timer (?:lagao|laga do|start karo|chalu karo)$|^focus timer (?:lagao|laga do|start karo)$",
    # "study session start (karo)", "focus mode shuru kar do"
    r"^(?:study|focus|padhai|pomodoro)\s+(?:session|mode|timer)\s+(?:shuru|start|chalu|on)\s*(?:karo|kar do|karna|kar dena|karte hain)?$",
    r"^(?:padhai karein|padhai karte hain|chalo padhte hain|padhte hain)$",
]
_STUDY_STOP = re.compile(
    r"^(?:stop|end|finish|cancel|quit|exit|turn off|switch off|close)\s+(?:the\s+|my\s+|this\s+)?" + _FOCUSWORD + r"(?:\s+(?:session|mode|timer))?$"
    r"|^" + _FOCUSWORD + r"(?:\s+(?:session|mode))?\s+(?:off|band karo|band kar do|band|khatam|khatam karo|stop karo|stop|over)$"
    r"|^(?:i'?m |i am )?(?:done|finished) (?:studying|with studying|focusing|for (?:today|now))$|^(?:done|finished|stop) studying$"
    r"|^padhai (?:ho gayi|khatam|khatam ho gayi|band|band karo|khatam karo|ho gayi aaj ki)$|^aaj ke liye bas$|^(?:stop|end) (?:the )?pomodoro$")
_STUDY_BREAK = re.compile(r"^(?:take a break|break time|i need a break|i want a break|break lena hai|break chahiye|break do|break lo|"
                          r"thoda break|start (?:my |the )?break)$")
_TIME_LEFT = re.compile(r"^(?:how much time(?: is)? left|how long (?:is )?left|time left|how much longer|how many minutes left|"
                        r"kitna time (?:bacha|baaki) hai|kitni der (?:aur|bachi hai|baaki hai)|kitne minute (?:bache|baaki) hain|"
                        r"kitna time aur)(?: in (?:my|the|this) (?:session|study session|focus session|timer|break))?$")
_STUDY_STATS = re.compile(
    r"^(?:how (?:much|long) (?:did|have) i (?:study|studied|focus|focused)(?: today| this week| so far)?|study (?:stats|time|report|summary)"
    r"|my study (?:stats|time|report)|(?:aaj|is hafte|iss hafte|hafte mein|is week) kitna padha(?: maine| hai| hoon)?|"
    r"maine (?:aaj|is hafte|iss hafte) kitna padha(?: hai)?|kitni padhai (?:hui|ki)(?: aaj| maine| is hafte)?|"
    r"(?:aaj|is hafte|iss hafte) kitni padhai (?:hui|ki)(?: hai)?|(?:my\s+)?study streak|my streak|how'?s my streak)$")
_BRIEFING = re.compile(
    r"^(?:good morning|gm|morning|good afternoon|good evening|suprabhat|subh prabhat|shubh prabhat)(?:\s+(?:edith|ji|boss))*$"
    r"|^(?:briefing|daily briefing|morning briefing|my briefing|brief me|today'?s briefing|"
    r"give me (?:my |the |a )?(?:daily |morning )?briefing|what'?s (?:my|the) (?:day|plan|schedule)(?: like| look like)?(?: for)?(?: today)?|"
    r"whats (?:my|the) (?:day|plan|schedule)(?: like| look like)?(?: today)?|what does my day look like|what'?s (?:up|on|happening) today|"
    r"plan for today|today'?s plan|today'?s schedule|my day|aaj ka plan(?: kya hai| batao| bata do)?|aaj kya (?:kya )?(?:hai|plan hai)|"
    r"aaj ka schedule(?: kya hai| batao)?|aaj ka din(?: kaisa hai| kaisa rahega)?|din ka plan(?: batao)?)$")
_GOODNIGHT = re.compile(r"^(?:good night|goodnight|gn|night night|nighty night|shubh ratri|shubhratri|"
                        r"(?:main\s+)?so(?:ne)? (?:ja )?raha hoon|(?:main\s+)?so(?:ne)? (?:ja )?rahi hoon|chalo so(?:ta|ti)? (?:hoon|hu)|"
                        r"sone ja raha hoon|sone ja rahi hoon|going to (?:bed|sleep)|off to (?:bed|sleep)|i'?m going to (?:bed|sleep))"
                        r"(?:\s+(?:edith|ji|now|bye))*$")


def _span_text(m, group, cased):
    if cased is None:
        return m.group(group)
    a, b = m.span(group)
    return cased[a:b]


def _minutes(n, u):
    if not n:
        return None
    v = float(n)
    return int(round(v * 60)) if (u or "minutes").startswith("hour") else int(round(v))


def detect(light, cased=None, prepared="", said=""):
    """To-do, study and briefing commands, or None. `light` is lower-case, `cased` the same text in the user's case,
    `said` the message before fillers were removed."""
    from .actions import Command
    low = light
    if not low:
        return None
    if re.fullmatch(r"(?:(?:ok|okay|so|chalo|come on)\s+)?(?:let'?s|lets)\s+(?:study|focus|start studying)|chalo padhai|study time|"
                    r"(?:ok|okay|chalo)\s+(?:study|padhai) (?:time|karte hain)", (said or "").lower().strip(" .!")):
        return Command("study", "start", {"minutes": None, "topic": ""})
    # ---- briefing
    if _BRIEFING.match(low):
        return Command("briefing", "morning")
    if _GOODNIGHT.match(low):
        return Command("briefing", "night")
    # ---- to-dos
    for p in _TODO_ADD:
        m = re.match(p, low)
        if m:
            text = _span_text(m, "t", cased).strip(" \"'“”‘’")
            if re.search(r"\b(?:playlist|watch later|spotify|youtube)\b", low) or not text:
                return None
            return Command("todo", "add", {"text": text})
    if _TODO_CLEAR_ALL.match(low):
        return Command("todo", "clear_all")
    if _TODO_CLEAR_DONE.match(low):
        return Command("todo", "clear_done")
    for p in _TODO_SHOW:
        if re.match(p, low):
            return Command("todo", "list")
    for p in _TODO_REMOVE:
        m = re.match(p, low)
        if m:
            return Command("todo", "remove", {"text": m.group("t"), "explicit": True})
    for p in _TODO_DONE_EXPLICIT:
        m = re.match(p, low)
        if m:
            t = m.groupdict().get("t") or m.groupdict().get("t2")
            if t and not re.match(r"^(?:my|the)?\s*(?:email|mail|messages?|calendar|attendance)\b", t):
                return Command("todo", "done", {"text": t, "explicit": True})
    for p in _TODO_DONE_SOFT:
        m = re.match(p, low)
        if m and find_todos(m.group("t")):
            return Command("todo", "done", {"text": m.group("t"), "explicit": False})
    # ---- study sessions (use the spelling-fixed text: "25 min" -> "25 minutes")
    s = prepared or low
    if _STUDY_STOP.match(s) or _STUDY_STOP.match(low):
        return Command("study", "stop")
    if _STUDY_BREAK.match(s) and current_session():
        return Command("study", "break")
    if _TIME_LEFT.match(s):
        return Command("study", "left")
    if _STUDY_STATS.match(s):
        return Command("study", "stats", {"when": "week" if re.search(r"\b(week|hafte)\b", s) else "today"})
    for p in _STUDY_START:
        m = re.match(p, s)
        if m:
            g = m.groupdict()
            minutes = _minutes(g.get("n"), g.get("u")) or _minutes(g.get("n2"), g.get("u2"))
            topic = (g.get("topic") or "").strip()
            if topic in ("a", "the", "my", "some", "now", "today", "abhi", "aaj"):
                topic = ""
            return Command("study", "start", {"minutes": minutes, "topic": topic.title() if topic else ""})
    return None
