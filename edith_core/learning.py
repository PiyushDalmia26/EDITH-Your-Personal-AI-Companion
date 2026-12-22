"""What EDITH learns from you: your own phrases for commands ("jab main bolu 'gaana rok de' to music pause karna"),
and, after she misunderstands something and you say it another way, an offer to remember the link.

Learned phrases are a small lookup table in data/learned.json: they cost the AI nothing (no extra text sent to any
model) and work offline, instantly, every time. A taught phrase can only stand for a command EDITH already has, so
teaching can't give her new powers, and risky commands still ask first.
"""
import difflib
import re
import threading
import time
from datetime import datetime

from . import hindi, storage

LEARN_FILE = "learned.json"
MAX_PHRASES = 200
MAX_DECLINED = 300
OFFER_SECONDS = 180          # how long "yes" still answers "should I remember that?"

# Commands that are the same every time, so a phrase can stand for them. Ones that carry details ("timer for 7
# minutes", "remind me to call mom") aren't learnable: the phrase would always mean the same 7 minutes.
LEARNABLE = {"app", "url", "browser", "folder", "media", "volume", "brightness", "close", "lock", "screenshot",
             "battery", "status", "briefing", "study", "weather", "alarm_list", "todo"}

_FILLERS = re.compile(r"^(?:(?:please|pls|plz|yaar|yar|bhai|edith|zara|jara|ek baar|ok|okay|hey)\s+)+|"
                      r"(?:\s+(?:please|pls|plz|yaar|yar|bhai|na|naa|zara|jaldi|abhi|edith))+$")
_ACTIONY = re.compile(r"\b(?:karo|kar|kardo|kar do|krdo|de|do|dena|chala|chalao|chalu|band|khol|kholo|laga|lagao|rok|roko|"
                      r"bajao|baja|start|stop|open|close|play|pause|turn|switch|on|off|up|down|kam|zyada|jyada|badha|"
                      r"badhao|ghata|ghatao|mute|unmute|show|dikha|dikhao|next|skip|lock|chup|shuru|khatam)\b")
_QUESTION = re.compile(r"\?|^(?:what|why|how|who|when|where|which|is|are|can|could|should|do|does|kya|kyu|kyun|kyon|"
                       r"kaise|kaun|kab|kahan|kitna|kitni)\b")
_GREETING = re.compile(r"^(?:hi|hello|hey|hii+|thanks|thank you|thx|ok|okay|good (?:morning|night|evening)|bye|"
                       r"namaste|shukriya|dhanyavad)\b")
_YES = re.compile(r"^(?:yes|yeah|yep|yup|ya|haan|han|ha|haa|hanji|haanji|ji|sure|ok|okay|theek hai|thik hai|thik h|"
                  r"bilkul|of course|please do|do it|save it|remember it|yaad rakho|yaad rakhna)\b")
_NO = re.compile(r"^(?:no|nope|nah|nahi|nahin|na|mat|don'?t|do not|rehne do|chhodo|chodo|no thanks|never mind)\b")

_lock = threading.Lock()
_offer = None                # {"say":..., "means":..., "at": time}


def norm(text):
    """Lowercase, Roman script, no punctuation or polite fillers: so "Gaana rok de yaar!" == "gaana rok de"."""
    t = hindi.to_roman(text or "").lower()
    t = re.sub(r"[\"'“”‘’`]", "", t)
    t = re.sub(r"[^\w\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    for _ in range(3):
        t2 = _FILLERS.sub("", t).strip()
        if t2 == t:
            break
        t = t2
    return t


def _load():
    data = storage._read_json(storage.DATA_DIR / LEARN_FILE, {})
    if not isinstance(data, dict):
        data = {}
    data.setdefault("phrases", [])
    data.setdefault("declined", [])
    return data


def _save(data):
    data["phrases"] = data["phrases"][-MAX_PHRASES:]
    data["declined"] = data["declined"][-MAX_DECLINED:]
    storage._write_json(storage.DATA_DIR / LEARN_FILE, data)


def phrases():
    return list(_load()["phrases"])


_ENDINGS = [(r"\b(?:kar do|kardo|krdo|kr do|kar de|karde|kar dena|karna|kro|kar|kr)$", "karo"),
            (r"\b(?:de do|dedo|dena|dijiye|dijie|do)$", "de"), (r"\b(?:lo|lena|le lo)$", "le")]


def fold(key):
    """Small Hinglish differences don't matter: "rok do" / "rok dena" / "rokdo" -> "rok de"."""
    k = re.sub(r"(\w)do$", r"\1 de", key) if re.search(r"\b\w{2,}do$", key) and not key.endswith(" do") else key
    for pattern, repl in _ENDINGS:
        k = re.sub(pattern, repl, k)
    k = re.sub(r"aa+", "a", k)                    # gaana / gana
    k = re.sub(r"ee+", "i", k).replace("oo", "u")
    return re.sub(r"\s+", " ", k).strip()


def lookup(raw, fuzzy=False):
    """The command text a learned phrase stands for, or None. Exact (after folding small Hinglish differences) first;
    with fuzzy=True, also a close match for small typos ("gaana rok dee")."""
    key = norm(raw)
    if not key:
        return None
    with _lock:
        data = _load()
        hit = next((p for p in data["phrases"] if p["say"] == key), None) or \
            next((p for p in data["phrases"] if fold(p["say"]) == fold(key)), None)
        if hit is None and fuzzy and len(key) >= 5:
            best, score = None, 0.0
            for p in data["phrases"]:
                if abs(len(p["say"].split()) - len(key.split())) > 1:
                    continue
                r = difflib.SequenceMatcher(None, fold(p["say"]), fold(key)).ratio()
                if r > score:
                    best, score = p, r
            if best and score >= (0.9 if len(key) < 10 else 0.85):
                hit = best
        if hit is None:
            return None
        hit["uses"] = int(hit.get("uses", 0)) + 1
        hit["last"] = datetime.now().isoformat(timespec="seconds")
        _save(data)
        return hit["means"]


def add(say, means):
    """Learn that `say` means the command `means`. Returns the stored (say, means)."""
    key = norm(say)
    with _lock:
        data = _load()
        data["phrases"] = [p for p in data["phrases"] if p["say"] != key]
        data["phrases"].append({"say": key, "means": means.strip(), "uses": 0,
                                "added": datetime.now().isoformat(timespec="seconds")})
        data["declined"] = [d for d in data["declined"] if d != key]
        _save(data)
    return key, means.strip()


def forget(text):
    """Forget a learned phrase. Returns the phrase removed, or None."""
    key = norm(text)
    with _lock:
        data = _load()
        keep = [p for p in data["phrases"] if p["say"] != key]
        if len(keep) == len(data["phrases"]):
            return None
        data["phrases"] = keep
        data["declined"].append(key)          # and don't offer it again
        _save(data)
    return key


def declined(key):
    return key in _load()["declined"]


# ------------------------------------------------------------------ learning from a misunderstanding

def maybe_offer(prev_user, current_raw, command):
    """She just did `command` for `current_raw`, right after not understanding `prev_user`. If `prev_user` looks like
    the same request said another way, remember an offer and return the question to add to the reply."""
    global _offer
    if command is None or command.kind not in LEARNABLE or (command.extra or {}).get("learned"):
        return ""
    key = norm(prev_user)
    words = key.split()
    if not key or len(words) > 6 or len(key) < 3 or _QUESTION.search(prev_user.strip().lower()) or _GREETING.match(key):
        return ""
    if norm(current_raw) == key or declined(key) or any(p["say"] == key for p in phrases()):
        return ""
    shared = set(words) & set(norm(current_raw).split())
    if not (_ACTIONY.search(key) or shared):
        return ""
    _offer = {"say": key, "means": current_raw.strip(), "at": time.time()}
    return (f"\n\nBy the way, when you said “{key}”, did you mean this? Say “yes” and I'll remember it, "
            f"so next time it works straight away.")


def offer_understood(said, means, command):
    """The local brain understood `said` as the command `means` and it worked: offer to remember the link, so next
    time the same words work instantly, without the AI. Returns the question to add to the reply, or ""."""
    global _offer
    if command is None or command.kind not in LEARNABLE:
        return ""
    key = norm(said)
    if not key or len(key.split()) > 12 or declined(key) or any(p["say"] == key for p in phrases()):
        return ""
    _offer = {"say": key, "means": means.strip(), "at": time.time()}
    return " Say “yes” and I'll remember those words, so next time it works straight away."


def pending():
    if _offer and time.time() - _offer["at"] < OFFER_SECONDS:
        return _offer
    return None


def answer_offer(raw):
    """'yes' / 'no' right after an offer. Returns "yes", "no" or None (not an answer to the offer)."""
    if not pending():
        return None
    low = norm(raw)
    if len(low.split()) > 5:
        return None
    if _YES.match(low):
        return "yes"
    if _NO.match(low):
        return "no"
    return None


def settle_offer(answer):
    """Act on the answer. Returns (say, means) when learned, else None."""
    global _offer
    offer, _offer = pending(), None
    if not offer:
        return None
    if answer == "yes":
        return add(offer["say"], offer["means"])
    with _lock:
        data = _load()
        data["declined"].append(offer["say"])
        _save(data)
    return None


def clear_offer():
    global _offer
    _offer = None
