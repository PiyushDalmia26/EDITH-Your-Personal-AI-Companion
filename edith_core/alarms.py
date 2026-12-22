"""Timers, reminders and alarms.

Each one is saved to data/alarms.json with the clock time it's due, and a small background loop checks
the wall clock twice a second. So they survive EDITH restarting, and an alarm that came due
while the laptop was asleep still goes off when it wakes (if it's less than an hour late).
"""
import re
import threading
import time
import uuid
from datetime import datetime, timedelta

from . import storage
from .bus import bus

LATE_LIMIT = 3600          # an alarm more than an hour late is reported as missed instead of ringing
MAX_ITEMS = 50

_lock = threading.Lock()
_items = None
_thread = None
_fire = None


def _file():
    return storage.DATA_DIR / "alarms.json"


def _load():
    global _items
    if _items is None:
        data = storage._read_json(_file(), [])
        _items = [i for i in data if isinstance(i, dict) and isinstance(i.get("due"), (int, float))
                  and isinstance(i.get("label"), str) and i.get("kind") in ("timer", "alarm", "reminder")
                  and isinstance(i.get("repeat", 0), (int, float))]
    return _items


def _save():
    storage._write_json(_file(), _items)


def add(due, label, kind, repeat=0, every=""):
    """Schedule something for the epoch time `due`. `repeat` (seconds) makes it come back, e.g. every hour
    or every day; `every` is how that's said ("every hour"). Returns the saved item."""
    repeat = int(repeat or 0)
    if repeat and not 60 <= repeat <= 7 * 86400:
        raise ValueError("Repeating reminders can be every minute up to once a week.")
    with _lock:
        items = _load()
        if len(items) >= MAX_ITEMS:
            raise ValueError("You already have 50 timers and alarms. Cancel a few first.")
        item = {"id": uuid.uuid4().hex[:8], "due": float(due), "label": label.strip()[:120] or "Timer",
                "kind": kind, "created": time.time()}
        if repeat:
            item.update(repeat=repeat, every=every[:40] or "repeating")
        items.append(item)
        _save()
    bus.publish("alarms")
    return item


def active():
    with _lock:
        return sorted((dict(i) for i in _load()), key=lambda i: i["due"])


def cancel(which="next"):
    """Cancel "all", "next", the timers, the alarms, or the ones whose label mentions some words.
    Returns the cancelled items."""
    with _lock:
        items = sorted(_load(), key=lambda i: i["due"])
        if not items:
            return []
        if which == "all":
            gone = items
        elif which in ("timer", "alarm", "reminder"):
            gone = [i for i in items if i["kind"] == which]
        elif which == "next":
            gone = items[:1]
        elif which.startswith("id:"):
            gone = [i for i in items if i["id"] == which[3:]]
        elif which.startswith("at:"):
            at = float(which[3:])
            gone = [i for i in items if abs(i["due"] - at) < 61]
        else:
            words = [w for w in re.findall(r"[a-z0-9]+", which.lower()) if len(w) > 2]
            gone = [i for i in items if words and all(w in i["label"].lower() for w in words)]
        ids = {i["id"] for i in gone}
        _items[:] = [i for i in _load() if i["id"] not in ids]
        _save()
    if gone:
        bus.publish("alarms")
    return gone


def describe(item, now=None):
    """'7:00 am tomorrow', 'in 5 minutes' and so on."""
    now = now or time.time()
    if item.get("repeat"):
        return f"{item.get('every', 'repeating')}, next {describe(dict(item, repeat=0), now)}"
    left = item["due"] - now
    if item["kind"] == "timer" or left < 3600:
        if left < 90:
            return f"in {max(1, round(left))} seconds"
        mins = round(left / 60)
        return f"in {mins} minutes" if mins < 90 else f"in {mins / 60:.1f} hours".replace(".0 ", " ")
    return when_text(item["due"], now)


def when_text(due, now=None):
    now_dt = datetime.fromtimestamp(now or time.time())
    dt = datetime.fromtimestamp(due)
    clock = dt.strftime("%I:%M %p").lstrip("0").lower()
    if dt.date() == now_dt.date():
        return f"{clock} today"
    if dt.date() == (now_dt + timedelta(days=1)).date():
        return f"{clock} tomorrow"
    return f"{clock} on {dt.strftime('%A')}"


def _loop():
    while True:
        try:
            now = time.time()
            due = []
            with _lock:
                items = _load()
                for i in list(items):
                    if i["due"] <= now:
                        due.append(dict(i))
                        if i.get("repeat"):
                            nxt = i["due"]
                            while nxt <= now:
                                nxt += i["repeat"]
                            i["due"] = nxt          # repeating ones stay, for their next time
                        else:
                            items.remove(i)
                if due:
                    _save()
            if due:
                bus.publish("alarms")
            for i in due:
                late = now - i["due"]
                limit = min(LATE_LIMIT, max(60, i["repeat"])) if i.get("repeat") else LATE_LIMIT
                if late > limit:
                    if i.get("repeat"):          # missed while the laptop slept: just wait for the next one
                        if i["repeat"] >= 86400:
                            storage.log_activity("system", f"Missed {i['kind']}: {i['label']} (EDITH wasn't running then).")
                        continue
                    storage.log_activity("system", f"Missed {i['kind']}: {i['label']} (EDITH wasn't running then).")
                elif _fire:
                    _fire(i, late)
        except Exception as e:  # the loop must never die
            print("alarm loop:", e, flush=True)
        time.sleep(0.5)


def start(fire):
    """Start the background loop once. `fire(item, seconds_late)` is called when something is due."""
    global _thread, _fire
    _fire = fire
    if _thread is None:
        _thread = threading.Thread(target=_loop, daemon=True, name="alarms")
        _thread.start()


# ----------------------------------------------------------------------------- understanding clock times

_PERIODS = {
    "am": "am", "a.m.": "am", "a.m": "am", "morning": "am", "subah": "am", "savere": "am", "sawere": "am",
    "pm": "pm", "p.m.": "pm", "p.m": "pm", "evening": "pm", "shaam": "pm", "sham": "pm", "afternoon": "pm",
    "dopahar": "pm", "dopehar": "pm", "night": "night", "raat": "night", "tonight": "night",
}
_TIME_RE = re.compile(
    r"(?:(?P<at>\b(?:at|@|for|by)\s+)|\b(?P<pre>subah|savere|sawere|shaam|sham|dopahar|dopehar|raat|morning|evening|"
    r"afternoon|night|tonight)\s+(?:ke\s+|ko\s+)?)?"
    r"(?<![\d:.])(?P<h>2[0-3]|[01]?\d)(?!\d)(?:[:.](?P<m>[0-5]\d))?\s*"
    r"(?P<suf>(?:a\.?m\.?|p\.?m\.?|o'?clock|baje|bje|bajkar|hrs)(?![a-z]))?"
    r"(?:\s+(?:ke\s+|ko\s+)?(?P<post>subah|savere|shaam|sham|raat|dopahar|in the morning|in the evening|"
    r"in the afternoon|at night|tonight)\b)?")


def parse_clock(text, now=None, prefer_pm=False):
    """Find a clock time like '7 am', '6:30', '18:45', 'subah 7 baje', 'shaam 5:30' in text.
    Returns the epoch time of its next occurrence (tomorrow if 'tomorrow'/'kal' is said), or None."""
    now_dt = datetime.fromtimestamp(now or time.time())
    low = text.lower()
    if re.search(r"\b(?:noon|midday|dopahar 12)\b", low):
        h, m, period = 12, 0, "pm"
    elif re.search(r"\bmidnight\b", low):
        h, m, period = 0, 0, "24h"
    else:
        best = None
        for mt in _TIME_RE.finditer(low):
            words = [mt.group("pre"), mt.group("post")]
            suf = (mt.group("suf") or "").replace(".", "")
            has_marker = bool(suf or any(words) or mt.group("m") or mt.group("at"))
            if not has_marker:
                continue          # a bare number ("5 minutes", "chapter 7") isn't a time
            # the number must not be a duration or amount ("5 minutes", "7 days")
            after = low[mt.end():mt.end() + 12]
            if not suf and re.match(r"\s*(?:min|minute|minutes|sec|second|hour|hours|hrs|day|days|%|percent)\b", after):
                continue
            best = mt
            break
        if not best:
            return None
        h, m = int(best.group("h")), int(best.group("m") or 0)
        suf = (best.group("suf") or "").replace(".", "")
        word = (best.group("pre") or best.group("post") or "").replace("in the ", "").replace("at ", "")
        period = suf if suf in ("am", "pm") else _PERIODS.get(word, "")
        if h > 12:
            period = "24h"
    if not period and prefer_pm and 1 <= h <= 6:
        h, period = h + 12, "24h"          # "remind me at 5" means the afternoon
    if period == "am":
        h = 0 if h == 12 else h
    elif period == "pm":
        h = h if h == 12 else h + 12
    elif period == "night":
        h = h + 12 if 6 <= h <= 11 else (0 if h == 12 else h)   # "raat 10 baje" = 22:00, "raat 2 baje" = 02:00
    day = now_dt.replace(hour=h % 24, minute=m, second=0, microsecond=0)
    tomorrow = bool(re.search(r"\b(?:tomorrow|tmrw|tmr|kal)\b", low))
    if tomorrow:
        day += timedelta(days=1)
        return day.timestamp()
    if period in ("am", "pm", "24h", "night"):
        if day <= now_dt:
            day += timedelta(days=1)
        return day.timestamp()
    # no am/pm said: use the sooner of the morning or evening time that's still ahead
    candidates = []
    for hh in {h % 24, (h + 12) % 24} if h <= 12 else {h}:
        d = now_dt.replace(hour=hh, minute=m, second=0, microsecond=0)
        if d <= now_dt:
            d += timedelta(days=1)
        candidates.append(d)
    return min(candidates).timestamp()
