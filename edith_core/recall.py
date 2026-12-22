"""Memory across chats: in a new chat EDITH can use what you said, or what she answered, in your other chats.

A small word index of the saved chats (data/chats) is kept in memory and refreshed only for chats that changed.
For each question, past messages are scored by the meaningful words they share with it (rare words count more), and
only a few short, clearly matching pieces are added to what the AI sees, so small models stay quick and unrelated
chats never leak in. By default this happens only with local brains: nothing from old chats goes to the cloud.
"""
import math
import re
import threading
from collections import Counter
from datetime import datetime

from . import hindi, storage

MAX_PIECES = 3
BUDGET = 1200                   # characters of old chats added at most
CHOICES = ("local", "all", "off")

_STOP = set("""a an the is are was were be been being am do does did done to of in on at by for with from and or but if
then so as it its this that these those there here i me my mine we us our you your yours he she him her they them their
what which who whom whose when where why how can could would should will shall may might must not no yes ok okay please
thanks thank just also very really too more most some any all about into over than like get got give tell told say said
know want need make let lets edith hey hi hello hai hain ka ki ke ko se mein me main mera meri mere tum tumhe tumne aap
aur ya kya kyu kaise kab kahan kaun yeh ye woh wo bhi to toh na nahi haan bas abhi phir kuch thoda sab bata batao do de
karo kar karna hoga tha thi the raha rahi rahe hota hoti gaya gayi""".split())
_RECENT = re.compile(r"\b(?:yesterday|last time|last chat|previous chat|earlier|before|other chat|kal|pichli baar|"
                     r"pichhli baar|pehle|us din|that day|we (?:talked|discussed|spoke)|did we|did i (?:tell|say|ask))\b")

_lock = threading.Lock()
_index = {}                     # path -> {"mtime", "title", "updated", "entries": [...]}


def _words(text):
    t = hindi.to_roman(text or "").lower()
    words = re.findall(r"[a-z0-9\u0900-\u097f]+", t)
    out = []
    for w in words:
        if w in _STOP or len(w) < 2:
            continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]                                   # notes / note
        out.append(w)
    return out


def _plain(text, limit):
    t = re.sub(r"<think>.*?</think>", " ", text or "", flags=re.S)
    t = re.sub(r"^.*?</think>", " ", t, flags=re.S)
    t = re.sub(r"```.*?```", " [code] ", t, flags=re.S)
    t = re.sub(r"<(file|clipboard|picture_text)\b[^>]*>.*?</\1>", " ", t, flags=re.S)
    t = re.sub(r"[*_#>`]+", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= limit else t[:limit].rsplit(" ", 1)[0] + "…"


def _entries(chat):
    msgs = [m for m in chat.get("messages") or [] if isinstance(m, dict)]
    out = []
    for i, m in enumerate(msgs):
        if m.get("role") != "user":
            continue
        said = m.get("display") or m.get("content") or ""
        reply = next((r for r in msgs[i + 1:i + 2] if r.get("role") == "assistant"), {})
        if reply.get("provider") == "edith":            # a command's reply ("Opening YouTube.") isn't worth recalling
            continue
        answer = reply.get("content") or ""
        terms = Counter(_words(said) * 2 + _words(_plain(answer, 1500)))
        if not terms:
            continue
        out.append({"said": _plain(said, 220), "answer": _plain(answer, 320), "terms": terms,
                    "when": m.get("ts") or chat.get("updated") or 0, "chat": chat.get("id")})
    return out


def _refresh():
    storage.ensure_dirs()
    seen = set()
    for path in storage.CHATS_DIR.glob("*.json"):
        seen.add(path)
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        old = _index.get(path)
        if old and old["mtime"] == mtime:
            continue
        chat = storage._read_json(path, None)
        if not isinstance(chat, dict):
            continue
        chat.setdefault("id", path.stem)
        _index[path] = {"mtime": mtime, "title": chat.get("title") or "New chat", "updated": chat.get("updated") or 0,
                        "id": chat["id"], "entries": _entries(chat)}
    for gone in set(_index) - seen:
        del _index[gone]


def _date(ms):
    try:
        return datetime.fromtimestamp(ms / 1000).strftime("%d %b")
    except (OverflowError, OSError, ValueError, TypeError):
        return ""


def search(question, current=(), k=MAX_PIECES, budget=BUDGET):
    """Short pieces of other chats that clearly match `question`, as text for the AI ("" when nothing does).
    `current` is the conversation being answered: its own messages are never repeated back."""
    q = list(dict.fromkeys(_words(question)))
    recent = bool(_RECENT.search(hindi.to_roman(question or "").lower()))
    if not q and not recent:
        return ""
    here = {_plain(m.get("content") or "", 220) for m in current if isinstance(m, dict)}
    here_ids = {m.get("chat") for m in current if isinstance(m, dict) and m.get("chat")}
    with _lock:
        _refresh()
        chats = list(_index.values())
    entries = [e for c in chats for e in c["entries"] if e["said"] not in here and e["chat"] not in here_ids]
    pieces = []
    if q and entries:
        n = len(entries)
        df = Counter(t for e in entries for t in set(e["terms"]) & set(q))
        idf = {t: math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5)) for t in q}
        total = sum(idf.values()) or 1.0
        scored = []
        for e in entries:
            hit = [t for t in q if t in e["terms"]]
            if not hit:
                continue
            weight = sum(idf[t] for t in hit)
            coverage = weight / total
            # clearly about the same thing: most of what was asked, or two or more rare words
            if coverage < 0.5 and not (len(hit) >= 2 and weight >= 2.5):
                continue
            score = sum(idf[t] * (1 + math.log(e["terms"][t])) for t in hit)
            scored.append((score + (0.5 if recent else 0) * (e["when"] / 1e13), e))
        scored.sort(key=lambda x: x[0], reverse=True)
        used = 0
        for _, e in scored[:k]:
            line = f"- ({_date(e['when'])}) You said: “{e['said']}”" + (f" → EDITH answered: “{e['answer']}”" if e["answer"] else "")
            if used + len(line) > budget:
                break
            pieces.append(line)
            used += len(line)
    if recent:
        latest = sorted((c for c in chats if c["entries"] and c["id"] not in here_ids), key=lambda c: c["updated"], reverse=True)[:4]
        titles = "; ".join(f"“{c['title']}” ({_date(c['updated'])})" for c in latest)
        if titles:
            pieces.append(f"- Your recent chats: {titles}")
    return "\n".join(pieces)


def allowed(settings, provider):
    """Whether old chats may be used with this brain: local brains only (default), every brain, or never."""
    how = settings.get("chat_recall", "local")
    if how == "off":
        return False
    return how == "all" or provider == "ollama"
