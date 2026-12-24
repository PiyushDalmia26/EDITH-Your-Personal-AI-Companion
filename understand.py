"""Any wording -> one of EDITH's own commands, with a small local brain.

EDITH's command reader (actions.detect) is instant and offline, but it only knows the wordings it was built with.
When it doesn't recognise a request, a small local model rewrites the words into ONE command from a fixed list
("can you make the sound a bit lower" -> "volume down"). The rewrite then goes back through EDITH's own command
reader, so the model can only ever pick a command EDITH already has: it can't invent an action, run a program or
reach anything new. Commands that are hard to undo (lock, closing an app, deleting from your list, remembering or
forgetting, reading your screen, hardware, an unknown website) ask "Did you mean ...?" first.

Only requests go to the model: questions, chat, code and pictures never do, so normal answers aren't slowed down.
"""
import re
import threading
import time
import urllib.parse

import difflib

from . import actions, hindi, learning, localpick, providers

MARK = "into ONE command that EDITH understands"          # the mock Ollama in the tests recognises this prompt

LIST = """open <app, website or folder>
close <app>
search <words>
play <song, singer or music> on youtube
pause music | resume music | next song | previous song
volume up | volume down | volume <0-100> | mute | unmute
brightness up | brightness down | brightness <0-100>
battery | status report | lock my laptop | take a screenshot
explain my screen | explain what i copied
find <words from the file name>
timer <number> minutes
remind me in <number> minutes to <task>
wake me at <time>
remind me at <time> to <task>
show my alarms | cancel my alarm | cancel all alarms
add <item> to my list | show my to-do list | mark <item> as done | remove <item> from my list
good morning | good night
start a <number> minute study session | stop study session | how much did i study today
what's the weather | weather in <city>
remember that <fact> | what do you remember"""

EXAMPLES = """can you make the sound a bit lower -> volume down
i wanna watch something -> open youtube
put on some arijit -> play arijit singh songs on youtube
(after "volume up") thoda aur karo -> volume up
(after "play kesariya on youtube") play that one again -> play kesariya on youtube
(after "volume up") same for brightness -> brightness up
ping me in 10 mins about the laundry -> remind me in 10 minutes to check the laundry
can you make the screen less bright -> brightness down
i love listening to arijit -> NONE
what is a black hole -> NONE
write a python program for a timer -> NONE
i'm bored, talk to me -> NONE"""


def system_prompt(settings):
    devices = [d.get("name") for d in ((settings or {}).get("hardware") or {}).get("devices") or [] if d.get("name")]
    extra = ""
    if devices and ((settings or {}).get("hardware") or {}).get("connection", "off") != "off":
        extra = ("\nturn on <device> | turn off <device> | open <device> | close <device> | read <device>"
                 f"\n(devices: {', '.join(devices[:20])})")
    return ("You turn what the user says " + MARK + " (EDITH is an assistant on a Windows laptop).\n"
            "Reply with the command only, on one line, in exactly one of these forms, with <...> filled in from the "
            "user's words. Only if the user is clearly asking EDITH to do it now. If the user is asking a question, "
            "chatting, telling you something, or wants anything not in this list, reply NONE. Use the earlier chat, "
            "when it's given, to understand words like \"again\", \"more\", \"that one\" or \"same for ...\".\n\n"
            + LIST + extra + "\n\nExamples:\n" + EXAMPLES)


# ------------------------------------------------------------------ is it worth asking?
_REQUEST = re.compile(
    r"\b(open|launch|start|play|put on|pause|stop|resume|skip|next|previous|volume|sound|audio|loud|louder|quiet|quieter|"
    r"softer|mute|unmute|brightness|bright|brighter|dim|dark|darker|screen|screenshot|battery|charge|charging|lock|timer|"
    r"alarm|wake|remind|reminder|ping|to-?do|list|study|studying|focus|pomodoro|weather|rain|umbrella|music|songs?|gaana|"
    r"video|youtube|chrome|browser|website|site|app|folder|downloads|documents|close|shut|quit|exit|search|google|look up|"
    r"find|remember|forget|add|remove|delete|cancel|mark|tick|morning|night|brief|watch|listen|hear|eyes|kholo|chalao|"
    r"bajao|lagao|laga|band|dikhao|badhao|ghatao|hatao|yaad|dhundo|uthana|uthao|sunao|karo|kar do|kardo|turn|switch|"
    r"set|make|lower|raise|increase|decrease|reduce)\b", re.I)
_NOT_REQUEST = re.compile(
    r"^\s*(?:what(?:'s| is| are| was| were| does| do)?\s+(?:a|an|the|meant|mean)\b|who\b|why\b|how (?:do|does|did|is|are|"
    r"was|to|can|could|would|should|many|much)\b|explain\b|define\b|tell me (?:about|a)\b|write\b|solve\b|prove\b|derive\b|"
    r"calculate\b|compare\b|difference\b|translate\b|summari[sz]e\b|code\b|debug\b|is it true\b|can you explain\b)", re.I)


# ...and it has to be you asking her to do something now: "can you", "please", "i want", "karo", or a sentence that
# starts with an action. "I love listening to music" is chat, so it goes to EDITH herself and never to this step.
_ASKING = re.compile(
    r"^(?:(?:please|pls|plz|kindly|hey|hi|ok|okay|yo|bhai|yaar|edith)[\s,!]+)*(?:open|launch|start|play|put|pause|stop|"
    r"resume|skip|turn|switch|set|make|lower|raise|increase|decrease|reduce|mute|unmute|take|lock|close|shut|quit|exit|"
    r"search|google|look|find|remember|forget|add|remove|delete|cancel|mark|tick|show|give|check|remind|wake|ping|dim|"
    r"brighten|go|bring|get|note)\b"
    r"|\b(?:can you|could you|would you|will you|can u|could u|pls|please|plz|i want|i wanna|i need|i'd like|let'?s|"
    r"mujhe|chahiye|karo|kar do|kardo|kar de|karde|kar dena|do na|de do|dena|lagao|laga do|chalao|bajao|kholo|dikhao|"
    r"batao|sunao|hatao|badhao|ghatao|band karo|band kar)\b", re.I)


# A short follow-up to a command you just gave: "thoda aur karo", "do it again", "same for brightness", "play that one".
_FOLLOW_UP = re.compile(
    r"\b(?:again|more|less|even|also|same|that|this|it|one more|once more|dobara|phir se|fir se|firse|aur|thoda|"
    r"zyada|jyada|kam|wahi|wohi|wo|woh|vo|isko|usko|ise|use|bhi|back|instead|undo)\b", re.I)


def follow_up(text, earlier):
    """A short follow-up to a command (her reply to it is the last thing she said)."""
    t = (text or "").strip()
    if re.match(r"^\s*(?:what|who|why|how|when|where|which|kyu|kyun|kaise|kab|kahan)\b", t, re.I) or t.endswith("?"):
        return False                                  # a question about it: that's for EDITH herself
    return bool(earlier) and len(t.split()) <= 10 and bool(_FOLLOW_UP.search(t)) and not _NOT_REQUEST.search(t)


def context(messages, keep=6, each=160):
    """The last few messages before this one, short, for words like "again" or "that one". Pictures, files and
    long answers are cut down; nothing else of the chat goes to this step."""
    lines = []
    for m in list(messages)[-keep:]:
        text = re.sub(r"<picture_text[^>]*>.*?</picture_text>|<file[^>]*>.*?</file>", " ", m.get("content") or "", flags=re.S)
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            continue
        who = "You" if m.get("role") == "user" else "EDITH"
        lines.append(f"{who}: {text[:each]}{'…' if len(text) > each else ''}")
    return "\n".join(lines)


def ask_text(said, earlier):
    return f"Earlier in this chat:\n{earlier}\n\nNow the user says: {said}" if earlier else said


# Things you ask EDITH herself to do are chat, not PC commands: "motivate kar do", "roast me", "joke sunao".
# Asking her to tell or write something: a recipe, a meaning, a list of ideas. Never a command, whatever words it has.
_INFO_ASK = re.compile(
    r"\b(?:recipes?|dish|dishes|khana|nashta|breakfast|lunch|dinner|tarika|tareeka|vidhi|banate|banaye|banaen|banau|"
    r"banana|banane|kaise bane|meaning|matlab|definition|fact|facts|history|itihas|summary|essay|paragraph|letter|"
    r"application|caption|bio|names|naam batao|translate|anuvad|formula|difference|fark|farak|kya hai|kya hota|"
    r"kya hoti|kya hote|kaun hai|kaun tha|kisne|kab hua|kaha hai|kahan hai)\b", re.I)


_FOR_HER = re.compile(
    r"\b(?:motivate|motivated|motivation|inspire|roast|roaster|roasting|joke|jokes|mazak|mazaak|tease|compliment|praise|"
    r"cheer (?:me )?up|console|advice|advise|suggest|suggestion|suggestions|tips?|ideas?|opinion|explain|samjhao|"
    r"samjha do|samjhaiye|kuch bolo|baat karo|story|kahani|shayari|poem|poetry|rap|daanto|daant do|scold|guide|teach|"
    r"sikhao|sikha do|pep talk|hug|miss me|love me|flirt|sarcasm|sarcastic|lol|haha+)\b|😂|🤣|😅|😜|😭|🥲|🙏|❤️")


def worth_trying(text, settings, after_command=False):
    """You asked EDITH to do something she didn't recognise (not a question, chat, code or a long text), or followed
    up a command you just gave ("thoda aur karo")."""
    if not (settings or {}).get("ai_commands", True):
        return False
    t = (text or "").strip()
    if not t or "```" in t or "\n" in t or "<picture_text" in t or len(t) > 240:
        return False
    words = t.split()
    if len(words) < 2 or len(words) > 40:
        return False
    if _NOT_REQUEST.search(t) or _FOR_HER.search(t) or re.search(r"[{};=]|def |import |#include", t):
        return False
    if actions.ADVICE.search(t):
        return False                                   # "timer lagana chahiye ya 25?": advice, not a command
    if _INFO_ASK.search(t):
        return False                                   # "chai ki recipe batao": she answers it, nothing to run
    parts = actions.split_parts(t)
    if any(actions._dont(p) for p in parts):
        return False                                   # "chrome mat kholna, ...": never guess a command from that
    if len(parts) > 1 and any(len(p.split()) >= 3 and actions._QUESTION.search(p) and not actions.detect(p) for p in parts):
        return False                                   # "close chrome, laptop hang kyun ...": a question, so EDITH answers
    return bool(_REQUEST.search(t) and _ASKING.search(t)) or (after_command and follow_up(t, True))


def model_for(settings):
    """The quickest local text brain for this: your chat brain if it answers without thinking first, else any
    other text model that doesn't think first. None if there isn't one (then this step is skipped)."""
    try:
        models = providers.ollama_models()
    except providers.ProviderError:
        return None
    if not models:
        return None
    ids = [m["id"] for m in models]
    chat = (localpick.roles(settings, models).get("chat") or {}).get("model")
    size = {m["id"]: localpick.params_of(m) for m in models}
    ordered = ([chat] if chat in ids else []) + sorted(ids, key=lambda m: size.get(m, 99))   # then the smallest
    for m in ordered:
        caps = providers.ollama_capabilities(m) or []
        name = m.lower()
        if "thinking" in caps or localpick._EMBED.search(name) or localpick._SEE_ONLY.search(name):
            continue
        return m
    return None


def clean(reply):
    """The model's reply -> a command line, or None."""
    for line in (reply or "").splitlines():
        line = line.strip().strip("`*\"'“”").strip()
        line = re.sub(r"^(?:command|edith|answer|output|reply)\s*[:\-]\s*", "", line, flags=re.I)
        line = re.sub(r"^(?:->|→)\s*", "", line).strip().rstrip(".").strip("`\"'“” ")
        if not line:
            continue
        if re.match(r"^none\b", line, re.I) or "<" in line or ">" in line or len(line) > 120:
            return None
        return line
    return None


# ------------------------------------------------------------------ what it may do
# Never through the AI: teaching phrases, Chrome jobs (several steps on the web), refusals, instant answers.
ALLOWED = {"app", "url", "folder", "media", "volume", "brightness", "battery", "status", "screenshot", "timer",
           "alarm", "alarm_list", "alarm_cancel", "todo", "briefing", "study", "weather", "memory", "find_files",
           "close", "lock", "remember", "forget", "ask", "hardware"}
_KNOWN_HOSTS = {urllib.parse.urlparse(u).netloc for u in actions.SITES.values()} | {"www.google.com", "www.youtube.com"}


# An understood command must come from what you said: it can't invent a number ("10 minutes") or a kind of job
# (a study session, a timer) that nothing in your words or the last few messages points to.
_TIME_WORDS = re.compile(r"\b(?:\d+|sec|secs|second|seconds|min|mins|minute|minutes|hour|hours|hr|hrs|ghanta|ghante|"
                         r"baje|am|pm|o'?clock|aadha|half|quarter|der|subah|shaam|raat|kal|tomorrow|tonight|morning|"
                         r"evening|noon|dopahar)\b", re.I)
_CUES = {
    "study": r"study|studying|padh\w*|parh\w*|focus|pomodoro|session|exam|revise|revision|concentrat\w*",
    "timer": r"timer|remind\w*|reminder|yaad|alarm|ping|notify|alert|wake|utha\w*|jaga\w*|countdown",
    "alarm": r"timer|remind\w*|reminder|yaad|alarm|ping|notify|alert|wake|utha\w*|jaga\w*",
    "todo": r"list|to-?do|todos|task|tasks|kaam|add|likh\w*|note",
    "remember": r"remember|yaad|note|save|bhool\w*|mat bhoolna",
    "forget": r"forget|bhool\w*|delete|hata\w*|remove|mita\w*",
    "volume": r"volume|sound|awa+z|aawaz|loud|louder|quiet|quieter|mute|unmute|tez|dheer\w*|dheem\w*|soft\w*|"
              r"hear|sunai|speaker|audio",
    "brightness": r"bright\w*|roshni|light|dim|dark\w*|andher\w*|chamak|aankh\w*|eyes|screen",
    "media": r"play|pause|resume|song|songs|gaana|gaane|music|next|skip|previous|video|bajao|chala\w*|stop|track",
    "weather": r"weather|mausam|rain|baarish|barish|umbrella|chhata|garmi|thand|temperature|dhoop|forecast",
    "battery": r"battery|charge|charging|charger|power",
    "briefing": r"brief\w*|briefing|plan|schedule|agenda|updates?|summary",
}


_ALIASES = {"chrome": r"browser|internet|net", "msedge": r"edge|browser", "explorer": r"files?|file manager|my computer|this pc",
            "notepad": r"notes?|likhne", "calc": r"calculator|hisab|hisaab", "calculator": r"calc|hisab|hisaab",
            "youtube": r"yt|you tube", "whatsapp": r"wa|whats app", "instagram": r"insta|ig", "spotify": r"gaana|gaane|music|songs?",
            "settings": r"setting|control panel", "vscode": r"vs code|visual studio code|code editor", "winword": r"word",
            "powerpnt": r"powerpoint|ppt", "excel": r"sheet|spreadsheet", "classroom": r"class"}


def _names_it(target, words):
    """Does what you said name this app, site or folder (allowing typos, short names like "yt", and plain words)?"""
    t = re.sub(r"^https?://(?:www\.)?", "", (target or "").lower())
    t = re.sub(r"\.(?:com|org|net|in|co|io|app|ai)\b.*$", "", t)
    names = [n for n in re.split(r"[^a-z0-9]+", t) if len(n) >= 3 and n not in ("exe", "google", "www", "the", "open")]
    if not names:
        return True
    said_words = [w for w in re.findall(r"[a-z0-9]+", words) if len(w) >= 2]
    joined = words.replace(" ", "")
    for n in names:
        if n in joined or any(len(w) >= 3 and (n.startswith(w) or difflib.SequenceMatcher(None, n, w).ratio() >= 0.8)
                              for w in said_words):
            return True
        alias = _ALIASES.get(n)
        if alias and re.search(rf"\b(?:{alias})\b", words):
            return True
    return False


def grounded(said, earlier, rewrite, command):
    """Does the understood command come from your words (or the last few messages, for "thoda aur")?"""
    said_low = (said or "").lower()
    if hindi.has_devanagari(said_low):
        said_low = hindi.to_roman(said_low).lower()
    words = f"{said_low}\n{earlier or ''}".lower()
    cue = _CUES.get(command.kind)
    if cue and not re.search(rf"\b(?:{cue})\b", words):
        return False                                   # "motivate kar do" never mentioned studying
    if command.kind in ("app", "close", "url", "folder"):
        # "chai ki recipe batao" read as "open notepad": the app has to be one you named (a follow-up like
        # "isko band karo" may name it in the last few messages)
        where = words if follow_up(said, True) else said_low
        if not _names_it(command.target, where):
            return False
    if re.search(r"\d", rewrite or "") and command.kind in ("timer", "alarm", "study") and not _TIME_WORDS.search(words):
        return False                                   # "10 minutes" out of nowhere
    return True


def needs_yes(command):
    """Hard to undo, private, or not one of EDITH's own sites: ask "Did you mean ...?" first."""
    k = command.kind
    if k in ("lock", "close", "alarm_cancel", "remember", "forget", "ask", "hardware"):
        return True
    if k == "todo" and command.target in ("done", "remove", "clear_done", "clear_all"):
        return True
    if k == "url" and urllib.parse.urlparse(command.target or "").netloc not in _KNOWN_HOSTS:
        return True
    return False


# ------------------------------------------------------------------ "Did you mean ...?"
CONFIRM_SECONDS = 120
_waiting = None                       # {"command": Command, "said": rewrite, "words": what you said, "at": time}
_lock = threading.Lock()


def ask_first(command, rewrite, words):
    global _waiting
    with _lock:
        _waiting = {"command": command, "said": rewrite, "words": words, "at": time.time()}
    learning.clear_offer()
    return f"Did you mean “{rewrite}”? Say “yes” and I'll do it."


def waiting():
    with _lock:
        if _waiting and time.time() - _waiting["at"] < CONFIRM_SECONDS:
            return _waiting
    return None


def answer(raw):
    """'yes' / 'no' to "Did you mean ...?", or None if it isn't an answer to it."""
    if not waiting():
        return None
    low = learning.norm(raw)
    if not low or len(low.split()) > 5:
        return None
    if learning._YES.match(low):
        return "yes"
    if learning._NO.match(low):
        return "no"
    return None


def take():
    global _waiting
    with _lock:
        w, _waiting = _waiting, None
    return w


def clear():
    global _waiting
    with _lock:
        _waiting = None
