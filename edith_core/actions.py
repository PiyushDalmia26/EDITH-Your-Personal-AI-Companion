"""Direct commands EDITH carries out on the PC: open apps, folders and websites, YouTube and Google
searches, volume, screenshots, timers, locking the PC, remembering facts, and handing multi-step
browser jobs to the Chrome agent, alarms at a clock time, and closing app windows (a normal close, so
apps still ask to save).

Only the fixed actions below exist. EDITH never runs arbitrary shell commands, and it doesn't
shut down, delete, install or pay for anything.
"""

import difflib
import os
import random
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path

from . import alarms, finder, hindi, learning, pcinfo, planner, smart, storage, tones
from .bus import bus

WINDOWS = sys.platform == "win32"
DRY_RUN = bool(os.environ.get("EDITH_DRY_ACTIONS")) or not WINDOWS
LAST_DRY = []  # what a dry run would have done (used by tests)

SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com", "gmail": "https://mail.google.com",
    "google classroom": "https://classroom.google.com", "classroom": "https://classroom.google.com",
    "google drive": "https://drive.google.com", "drive": "https://drive.google.com",
    "google docs": "https://docs.google.com", "google slides": "https://docs.google.com/presentation",
    "google sheets": "https://docs.google.com/spreadsheets", "google calendar": "https://calendar.google.com",
    "calendar": "https://calendar.google.com", "google meet": "https://meet.google.com", "meet": "https://meet.google.com",
    "google maps": "https://maps.google.com", "maps": "https://maps.google.com",
    "whatsapp web": "https://web.whatsapp.com", "instagram": "https://www.instagram.com",
    "facebook": "https://www.facebook.com", "twitter": "https://x.com", "x": "https://x.com",
    "linkedin": "https://www.linkedin.com", "github": "https://github.com", "chatgpt": "https://chatgpt.com",
    "claude": "https://claude.ai", "gemini": "https://gemini.google.com", "wikipedia": "https://www.wikipedia.org",
    "netflix": "https://www.netflix.com", "amazon": "https://www.amazon.in", "flipkart": "https://www.flipkart.com",
    "spotify web": "https://open.spotify.com", "stack overflow": "https://stackoverflow.com",
    "leetcode": "https://leetcode.com", "w3schools": "https://www.w3schools.com",
}
SITE_LABELS = {"youtube": "YouTube", "gmail": "Gmail", "github": "GitHub", "chatgpt": "ChatGPT", "linkedin": "LinkedIn",
               "whatsapp web": "WhatsApp Web", "x": "X", "leetcode": "LeetCode", "w3schools": "W3Schools"}
FOLDERS = {"documents": "Documents", "downloads": "Downloads", "desktop": "Desktop", "pictures": "Pictures",
           "photos": "Pictures", "music": "Music", "videos": "Videos"}
BUILTIN_APPS = {
    "notepad": "notepad", "calculator": "calc", "calc": "calc", "paint": "mspaint", "task manager": "taskmgr",
    "command prompt": "cmd", "cmd": "cmd", "terminal": "wt", "windows terminal": "wt", "powershell": "powershell",
    "file explorer": "explorer", "explorer": "explorer", "this pc": "explorer", "my computer": "explorer",
    "settings": "ms-settings:", "control panel": "control", "snipping tool": "snippingtool",
    "camera": "microsoft.windows.camera:", "clock": "ms-clock:", "store": "ms-windows-store:",
    "microsoft store": "ms-windows-store:", "files": "explorer", "my files": "explorer", "file manager": "explorer",
    "wifi": "ms-settings:network-wifi", "wifi settings": "ms-settings:network-wifi", "wi-fi settings": "ms-settings:network-wifi",
    "bluetooth": "ms-settings:bluetooth", "bluetooth settings": "ms-settings:bluetooth",
    "display settings": "ms-settings:display", "sound settings": "ms-settings:sound",
    "battery": "ms-settings:batterysaver", "battery settings": "ms-settings:batterysaver",
    "windows update": "ms-settings:windowsupdate", "updates": "ms-settings:windowsupdate",
    "wallpaper": "ms-settings:personalization-background", "wallpaper settings": "ms-settings:personalization-background",
}
# Everyday names for apps whose Start menu name is longer ("chrome" is "Google Chrome").
APP_ALIASES = {
    "chrome": "google chrome", "edge": "microsoft edge", "teams": "microsoft teams", "vs code": "visual studio code",
    "vscode": "visual studio code", "code": "visual studio code", "ppt": "powerpoint", "firefox": "mozilla firefox",
    "anaconda": "anaconda navigator", "jupyter": "jupyter notebook", "vlc": "vlc media player", "zoom": "zoom workplace",
    "telegram": "telegram desktop", "arduino": "arduino ide", "pycharm": "pycharm community edition",
    "whats app": "whatsapp",
}
# Programs Windows can start by file name even if they're missing from the Start menu (App Paths).
APP_EXES = {
    "google chrome": "chrome.exe", "microsoft edge": "msedge.exe", "word": "winword.exe", "microsoft word": "winword.exe",
    "excel": "excel.exe", "microsoft excel": "excel.exe", "powerpoint": "powerpnt.exe", "microsoft powerpoint": "powerpnt.exe",
    "outlook": "outlook.exe", "mozilla firefox": "firefox.exe", "brave": "brave.exe", "visual studio code": "code",
}
BROWSER_SITES = r"(google classroom|classroom|gmail|google drive|drive|youtube|google docs|google slides|chrome|the browser|website|web)"


@dataclass
class Command:
    kind: str
    target: str = ""
    extra: dict = field(default_factory=dict)


@dataclass
class Result:
    text: str
    ok: bool = True
    task_id: str = ""


# ----------------------------------------------------------------------------- understanding commands

_PREFIX = re.compile(r"^(?:(?:hey|hi|ok|okay|yo)\s+)?(?:edith[\s,.:!]*)?(?:(?:can|could|would|will) you\s+)?(?:please\s+)?",
                     re.I)
_SUFFIX = re.compile(r"(?:\s+(?:please|for me|now|right now|quickly))+[\s.!?]*$|[\s.!?]+$", re.I)
_UNITS = {"s": 1, "sec": 1, "second": 1, "m": 60, "min": 60, "minute": 60, "h": 3600, "hr": 3600, "hour": 3600}


def _clean(text):
    text = " ".join((text or "").strip().split())
    text = _PREFIX.sub("", text, count=1)
    text = _SUFFIX.sub("", text)
    return text.strip()


# ----------------------------------------------------------------------------- everyday words and spelling slips
# Commands are matched with fixed patterns (fast, predictable, and nothing on a web page can trigger them).
# This layer first turns casual English, Hinglish and common misspellings into the plain wording below.

_TYPO_WORDS = {
    # verbs
    "opn": "open", "opne": "open", "oepn": "open", "opem": "open", "opan": "open", "opeen": "open", "0pen": "open",
    "oprn": "open", "openn": "open", "opan": "open", "oppen": "open", "lauch": "launch", "luanch": "launch",
    "lanch": "launch", "launc": "launch", "strat": "start", "satrt": "start", "statr": "start", "paly": "play",
    "plya": "play", "pley": "play", "plai": "play", "serch": "search", "saerch": "search", "seach": "search",
    "sarch": "search", "srch": "search", "seacrh": "search", "searh": "search", "serach": "search", "sreach": "search",
    "tke": "take", "tkae": "take", "teke": "take", "lok": "lock", "lck": "lock", "lokc": "lock", "lcok": "lock",
    "loack": "lock", "mut": "mute", "mutee": "mute", "unmut": "unmute", "incrase": "increase", "increse": "increase",
    "incease": "increase", "increace": "increase", "inc": "increase", "decrase": "decrease", "decrese": "decrease",
    "decreace": "decrease", "dec": "decrease", "reduse": "reduce", "redcue": "reduce", "lowr": "lower",
    "lauder": "louder", "loudr": "louder", "lowder": "louder", "louader": "louder", "louded": "louder",
    "remid": "remind", "remmind": "remind", "reminde": "remind", "rimind": "remind", "remaind": "remind",
    "rember": "remember", "remeber": "remember", "rememeber": "remember", "remembr": "remember", "rememebr": "remember",
    # things
    "volum": "volume", "voulme": "volume", "valume": "volume", "volumn": "volume", "volme": "volume",
    "volyum": "volume", "vollume": "volume", "vol": "volume", "volumne": "volume", "volue": "volume", "volumee": "volume",
    "screnshot": "screenshot", "scrnshot": "screenshot", "screeshot": "screenshot", "sreenshot": "screenshot",
    "screenshoot": "screenshot", "scrrenshot": "screenshot", "screnshoot": "screenshot", "screenshort": "screenshot",
    "sceenshot": "screenshot", "screensht": "screenshot", "screenshote": "screenshot", "scrensot": "screenshot",
    "timmer": "timer", "tmr": "timer", "timr": "timer", "tiemr": "timer", "timar": "timer", "taimer": "timer",
    "alram": "alarm", "alrm": "alarm", "allarm": "alarm", "alaram": "alarm", "alarm": "alarm",
    "min": "minutes", "mins": "minutes", "minute": "minutes", "minit": "minutes", "minits": "minutes", "mint": "minutes",
    "mints": "minutes", "mnt": "minutes", "mnts": "minutes", "minuts": "minutes", "minuites": "minutes",
    "minutue": "minutes", "minuet": "minutes", "minuets": "minutes", "minat": "minutes", "minut": "minutes",
    "sec": "seconds", "secs": "seconds", "second": "seconds", "secnd": "seconds", "secnds": "seconds",
    "sekand": "seconds", "seconds": "seconds", "hr": "hours", "hrs": "hours", "hour": "hours", "ghanta": "hours",
    "ghante": "hours", "ghnta": "hours", "ghnte": "hours",
    "wheather": "weather", "wether": "weather", "weathr": "weather", "wather": "weather", "waether": "weather",
    "weater": "weather", "temprature": "temperature", "temperture": "temperature", "tempreture": "temperature",
    "tempratur": "temperature", "temp": "temperature",
    "youtub": "youtube", "yotube": "youtube", "youtbe": "youtube", "utube": "youtube", "ytube": "youtube",
    "youtueb": "youtube", "yutube": "youtube", "youtubee": "youtube", "youtoob": "youtube", "yt": "youtube",
    "gogle": "google", "googel": "google", "googl": "google", "goggle": "google", "gooogle": "google",
    "crome": "chrome", "chorme": "chrome", "chrom": "chrome", "chromee": "chrome", "chome": "chrome",
    "crhome": "chrome", "krome": "chrome", "cheome": "chrome",
    "watsapp": "whatsapp", "whatsap": "whatsapp", "wtsapp": "whatsapp", "whatsaap": "whatsapp", "watsap": "whatsapp",
    "whatapp": "whatsapp", "whatssapp": "whatsapp", "whtsapp": "whatsapp", "whatsup": "whatsapp",
    "notpad": "notepad", "notepade": "notepad", "notepd": "notepad", "nottepad": "notepad", "notepadd": "notepad",
    "calculater": "calculator", "calculatr": "calculator", "calci": "calculator", "calcy": "calculator",
    "calcualtor": "calculator", "calulator": "calculator", "calculator": "calculator", "calcuator": "calculator",
    "spotfy": "spotify", "spotyfy": "spotify", "spotifi": "spotify", "spotifiy": "spotify", "spotiy": "spotify",
    "dowloads": "downloads", "downlods": "downloads", "donwloads": "downloads", "downlaods": "downloads",
    "download": "downloads", "dwnloads": "downloads", "documnets": "documents", "docments": "documents",
    "documets": "documents", "document": "documents", "desktp": "desktop", "dekstop": "desktop",
    "seetings": "settings", "setings": "settings", "settigns": "settings", "settngs": "settings", "setting": "settings",
    "settinga": "settings", "instagaram": "instagram", "insta": "instagram", "instagarm": "instagram",
    "gmial": "gmail", "gamil": "gmail", "gmal": "gmail", "classrom": "classroom", "clasroom": "classroom",
    "classroon": "classroom", "netflx": "netflix", "netfix": "netflix", "wifi": "wifi", "wi-fi": "wifi", "wify": "wifi",
    "bluetoth": "bluetooth", "blutooth": "bluetooth", "bluetoot": "bluetooth", "screen": "screen", "scren": "screen",
    "laptp": "laptop", "leptop": "laptop", "laptap": "laptop", "computr": "computer", "compter": "computer",
    # Hinglish spellings -> one spelling
    "kolo": "kholo", "khlo": "kholo", "kholna": "kholo", "kholiye": "kholo", "kholdo": "khol do", "kholde": "khol do",
    "khlodo": "khol do", "khool": "khol", "kol": "khol", "chlao": "chalao", "chalaao": "chalao", "chalado": "chala do",
    "bjao": "bajao", "bajaao": "bajao", "bajado": "baja do", "lgao": "lagao", "lagaao": "lagao", "lagado": "laga do",
    "lgado": "laga do", "lga": "laga", "lgaa": "laga", "awaj": "awaaz", "awaz": "awaaz", "aawaz": "awaaz",
    "aawaj": "awaaz", "awaaj": "awaaz", "aawaaz": "awaaz", "avaaz": "awaaz", "avaz": "awaaz", "awaaaz": "awaaz",
    "badao": "badhao", "bdhao": "badhao", "barhao": "badhao", "bdao": "badhao", "badhaao": "badhao",
    "badhado": "badha do", "badado": "badha do", "km": "kam", "kro": "karo", "kardo": "kar do", "krdo": "kar do",
    "karde": "kar do", "krde": "kar do", "kijiye": "karo", "kariye": "karo", "kr": "kar", "mosam": "mausam",
    "mousam": "mausam", "mausm": "mausam", "barish": "baarish", "baris": "baarish", "barsat": "baarish",
    "kesa": "kaisa", "kaisaa": "kaisa", "kaesa": "kaisa", "gana": "gaana", "gane": "gaane", "yad": "yaad",
    "dhundo": "dhundo", "dhoondo": "dhundo", "dhundho": "dhundo", "dundo": "dhundo", "khojo": "dhundo",
    "lelo": "le lo", "lo": "lo", "dikhao": "dikhao", "dikha": "dikha", "sunao": "sunao", "suna": "suna",
}
_TYPO_PHRASES = [
    # Hinglish "do it" endings, all to one form
    (r"\b(khol|chala|baja|laga|badha|suna|dikha|bata|dhund|dhoondh|hata|jala|bujha|utha|jaga|band kar|kam kar|tez kar|"
     r"on kar|off kar|open kar|start kar|chalu kar|lock kar|mute kar|search kar|google kar|set kar|close kar|dheere kar|"
     r"full kar|play kar|pause kar)\s+(?:de|dena|dijiye|dijie|dijiyega|dena|do na|de na|dena na)\b", r"\1 do"),
    (r"\bkar\s?(?:de|do|dena)\b(?!\s+(?:na|yaar))", "kar do"), (r"\bkrdo\b|\bkr do\b|\bkr de\b", "kar do"),
    (r"\b(?:le le|lele|le lena|le lo na|le liyo)\b", "le lo"), (r"\bdhoondh\b", "dhund"), (r"\bkhicho\b|\bkheech lo\b", "kheecho"),
    (r"\bkholiye\b|\bkholna\b|\bkholo na\b", "kholo"), (r"\bchalao na\b|\bchalaiye\b|\bchalana\b", "chalao"),
    (r"\bbajao na\b|\bbajaiye\b|\bbajana\b", "bajao"), (r"\bsunao na\b|\bsunaiye\b", "sunao"),
    (r"\bbadhao na\b|\bbadhaiye\b", "badhao"), (r"\bkaro na\b|\bkariye\b|\bkijiye\b|\bkarna\b", "karo"),
    (r"\byou tube\b", "youtube"), (r"\bnote pad\b", "notepad"), (r"\bscreen ?sh[o]+t\b", "screenshot"),
    (r"\bscreen shoot\b", "screenshot"), (r"\bwhat'?s app\b", "whatsapp"), (r"\bwhats app\b", "whatsapp"),
    (r"\bv ?s code\b", "vs code"), (r"\bhalf an? hours?\b", "30 minutes"), (r"\bhalf hours?\b", "30 minutes"),
    (r"\baadha ghanta\b", "30 minutes"), (r"\baadhe ghante\b", "30 minutes"), (r"\ban? (hours|minutes|seconds)\b", r"1 \1"),
    (r"\bek (hours|minutes|seconds)\b", r"1 \1"),
]
_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "twenty five": 25, "twenty-five": 25, "thirty": 30,
    "forty": 40, "forty five": 45, "forty-five": 45, "fifty": 50, "sixty": 60, "ninety": 90,
    "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "pach": 5, "chhe": 6, "che": 6, "saat": 7,
    "sat": 7, "aath": 8, "ath": 8, "nau": 9, "das": 10, "pandrah": 15, "pandra": 15, "bees": 20, "bis": 20,
    "pachees": 25, "pachchees": 25, "tees": 30, "tis": 30, "chalis": 40, "chaalis": 40, "pachaas": 50, "pachas": 50,
    "saath": 60,
}
_NUMBER_RE = re.compile(r"\b(" + "|".join(sorted(map(re.escape, _NUMBER_WORDS), key=len, reverse=True)) +
                        r")\s+(seconds|minutes|hours)\b")

_FILLER_START = re.compile(
    r"^(?:hey|hi|hii|hello|hlo|helo|ok|okay|oye|oi|yo|sun|suno|bro|bhai|bhaiya|yaar|yr|yrr|edith|edith ji|"
    r"please|pls|plz|plss|plzz|plese|pleas|kindly|just|quickly|now|zara|jara|jra|thoda|ek baar|abhi|jaldi|jaldi se|"
    r"can u|cn u|can you|could u|could you|cud u|would you|wud u|will you|u can|you can|"
    r"go ahead and|i want to|i wanna|i need to|i would like to|i'd like to|let'?s|lets|help me|try to|"
    r"could you please|can you please|can u pls|can you pls|would you mind|do me a favou?r and|i want you to|"
    r"i need you to|hey there|acha|accha|achha|haan|han|arey|arre|are|suno na|ek kaam karo|ek kaam kar|edith ek kaam karo|"
    r"zara sa|thoda sa|ek second|yo edith|ok so|so|umm|um|uh|"
    r"mujhe|meko|mere liye|mera|mere)\b[\s,.:!]*")
_FILLER_END = re.compile(
    r"(?:[\s,]+(?:bro|bhai|yaar|yar|yr|yrr|na|ji|please|pls|plz|plss|plzz|dude|man|for me|now|right now|quickly|"
    r"asap|real quick|thanks|thank you|thx|ty|ok|okay|jaldi|jaldi se|abhi|zara|again|fast|please yaar|mere liye|"
    r"na yaar|na please|right away|for me please|thanks edith|thank u|shukriya|dhanyavaad|if you can|if possible|"
    r"abhi ke abhi|turant|bhai please|bro pls|yaar please))+[\s.!?]*$")
_UNIT = r"(seconds|minutes|hours|secs?|mins?|[smh])"
_MEDIA = r"(?:songs?|music|videos?|playlist|lo-?fi|mix|beats|album|trailer|podcast|gaana|gaane|bhajan|ghazal)"
_CASUAL = [
    # things EDITH deliberately can't do: say so clearly
    (r"^(?:shut ?down|power off|restart|reboot|log ?off|sign out|hibernate)(?:\s+(?:my|the))?(?:\s+(?:pc|computer|laptop|system))?$"
     r"|^(?:turn|switch)\s+off\s+(?:my\s+|the\s+)?(?:pc|computer|laptop|system)$"
     r"|^(?:pc|computer|laptop|system)\s+(?:band karo|band kar do|shutdown karo|off karo|restart karo)$", "__note_power"),
    # music and video controls (the play/pause, next and previous keys)
    (r"^(?:pause|stop)(?:\s+(?:the|my|this))?(?:\s+(?:music|song|songs|video|track|gaana|playback))?$"
     r"|^(?:gaana|music|song|video|gaane)\s+(?:roko|rok do|ruko|pause karo|pause kar do|pause|band karo|band kar do|band|"
     r"stop karo|stop kar do|stop)$"
     r"|^(?:pause|ruko|roko)\s+(?:karo|kar do)$", "__media pause"),
    (r"^(?:resume|unpause|continue)(?:\s+(?:the|my))?(?:\s+(?:music|song|video|playback|gaana))?$"
     r"|^(?:play|resume)\s+(?:the\s+)?(?:music|song|video)\s+again$"
     r"|^(?:gaana|music|song|gaane)\s+(?:chalao|bajao|chalu karo|resume karo|play karo|start karo|wapas chalao|phir se chalao)$",
     "__media play"),
    (r"^(?:next|skip)(?:\s+(?:this|the))?(?:\s+(?:song|track|video|gaana))?$|^(?:play\s+)?(?:the\s+)?next\s+(?:song|track|video)$"
     r"|^(?:agla|next|dusra|doosra)\s+(?:gaana|song|video|track)(?:\s+(?:chalao|lagao|bajao|play karo))?$"
     r"|^(?:gaana|song)\s+(?:badlo|change karo|skip karo|aage karo)$", "__media next"),
    (r"^(?:previous|prev|last|go back a)(?:\s+(?:song|track|video))?$|^(?:play\s+)?(?:the\s+)?previous\s+(?:song|track|video)$"
     r"|^(?:pichla|pichhla|previous|pehle wala|pehla wala)\s+(?:gaana|song|video|track)(?:\s+(?:chalao|lagao|bajao|play karo))?$",
     "__media previous"),
    # chatty volume
    (r"^(?:awaaz|volume|sound)\s+(?:bahut\s+|kaafi\s+|thodi\s+)?(?:tez|zyada|loud|high)\s+(?:hai|h|he|ho gayi hai)$"
     r"|^(?:it'?s|its|this is|that'?s)\s+(?:way\s+|so\s+|a bit\s+)?(?:too\s+)?loud$|^turn it down$|^(?:shh+|shush)$", "volume down"),
    (r"^(?:awaaz|volume|sound)\s+(?:bahut\s+|kaafi\s+)?(?:kam|dheemi|dheere|low|halki)\s+(?:hai|h|he)$"
     r"|^(?:kuch\s+)?sunai nahi (?:de raha|de rahi|aa raha|aa rahi)(?:\s+hai)?$|^turn it up$|^crank it up$|^pump it up$"
     r"|^(?:turn|put)\s+the\s+(?:volume|sound)\s+up$|^(?:volume|sound)\s+(?:a bit|thoda|little)\s+(?:up|more)$", "volume up"),
    (r"^(?:turn|put)\s+the\s+(?:volume|sound)\s+down$|^(?:volume|sound)\s+(?:a bit|thoda|little)\s+(?:down|less)$", "volume down"),
    # chatty weather
    (r"^(?:aaj\s+|bahar\s+)*(?:kitni\s+|bahut\s+|kaafi\s+)?(?:garmi|thand|sardi)(?:\s+(?:kitni|kaisi|bahut))?\s+(?:hai|h|he|ho rahi hai|lag rahi hai)"
     r"(?:\s+(?:bahar|kya|aaj))*$", "whats the temperature"),
    (r"^(?:(?:aaj|kal)\s+)?mausam\s+(?:kaisa|kya)\s+(?:rahega|hoga)(?:\s+kal)?$|^kal\s+(?:ka\s+)?mausam\s+(?:kaisa|batao)\b.*$",
     "weather tomorrow"),
    (r"^(?:is it|will it be|is it going to be|is it gonna be)\s+(?:hot|cold|sunny|cloudy|windy)(?:\s+(?:today|outside|now))?$",
     "whats the weather"),
    (r"^(?:is it|is it going to|is it gonna|will it)\s+rain(?:ing)?(?:\s+(?:today|now|later|outside))?$", "will it rain today"),
    # Hinglish media first ("arijit ke gaane bajao"), then opening things ("chrome kholo")
    (r"^(.+?\b" + _MEDIA + r"\b.*?)\s+(?:bajao|baja do|sunao|suna do|chalao|chala do|lagao|laga do|play karo|play kar do)$",
     r"play \1 on youtube"),
    (r"^youtube\s+(?:pe|par|me|mein|main)\s+(.+?)(?:\s+(?:chalao|lagao|dikhao|search karo|search kar do|dhundo|bajao))?$",
     r"youtube \1"),
    (r"^(.+?)\s+youtube\s+(?:pe|par|me|mein)\s+(?:chalao|lagao|dikhao|search karo|search kar do|dhundo|bajao)$", r"youtube \1"),
    (r"^(.+?)(?:\s+ko)?\s+(?:kholo|khol do|khol dijiye|khol|open karo|open kar do|chalao|chala do|chalu karo|chalu kar do|"
     r"start karo|start kar do|on karo|on kar do)$", r"open \1"),
    (r"^(?:mute karo|mute kar do|chup|chup karo|chup ho jao|awaaz band karo|awaaz band kar do|awaaz band|sound band karo|"
     r"volume band karo|volume band)$", "mute"),
    (r"^(?:close|exit|quit|kill)\s+(?:the\s+|my\s+)?(?!(?:\S+\s+)*(?:meaning|means|reading|call|friend|relationship|contact|door|"
     r"window|eyes|enough|to|by|up|down|out|of|in|on|game|loop|file|tab|bracket|tag)\b)([a-z0-9.+-]+(?:\s+[a-z0-9.+-]+){0,2})$"
     r"|^(.+?)\s+(?:band karo|band kar do|close karo|close kar do)$", "__close"),
    # volume
    (r"^(?:awaaz|volume|sound)\s+(?:thoda\s+|thodi\s+|aur\s+|zara\s+)?(?:badhao|badha do|tez karo|tez kar do|tez|zyada karo|"
     r"zyada|upar karo|up karo|up kar do|high karo)$", "volume up"),
    (r"^(?:awaaz|volume|sound)\s+(?:thoda\s+|thodi\s+|aur\s+|zara\s+)?(?:kam karo|kam kar do|kam|dheere karo|dheere|dhire|"
     r"dhire karo|neeche karo|down karo|down kar do|low karo|halki karo|halka karo|dheere kar do|dhire kar do|halki kar do|"
     r"low kar do|kam kar do)$", "volume down"),
    (r"^(?:full|max|maximum)\s+(?:volume|sound)$|^(?:volume|sound)\s+(?:full|max|maximum|to max|to full|full karo|max karo)$",
     "volume to 100"),
    (r"^(?:volume|awaaz|sound)\s+(\d{1,3})\s*(?:%|percent)?\s*(?:karo|kar do|par karo|pe karo|pe)?$", r"volume to \1"),
    (r"^(?:increase|raise|boost|turn up|pump up|crank up|up|bump up|put up|max out)\s+(?:the\s+|my\s+)?(?:volume|sound|audio)"
     r"(?:\s+(?:a bit|a little|little|thoda|more))?$", "volume up"),
    (r"^(?:(?:it'?s|its|it is|sound is|volume is)\s+)?too (?:quiet|low|soft)$|^i can'?t hear(?: it| anything| you)?$"
     r"|^(?:make it |a bit |little |even )?louder$|^(?:volume|sound)\s+(?:higher|more|louder)$", "volume up"),
    (r"^(?:decrease|lower|reduce|turn down|drop|down|bring down)\s+(?:the\s+|my\s+)?(?:volume|sound|audio)"
     r"(?:\s+(?:a bit|a little|little|thoda))?$", "volume down"),
    (r"^(?:(?:it'?s|its|it is|sound is|volume is)\s+)?too (?:loud|high)$|^(?:make it |a bit |little )?(?:quieter|softer)$"
     r"|^(?:volume|sound)\s+(?:lower|less|softer|quieter)$|^lower it$", "volume down"),
    (r"^(?:sound off|no sound|silence|silent|silent mode|mute (?:it|everything|the pc|the laptop|my (?:pc|laptop)))$", "mute"),
    (r"^(?:sound on|unmute (?:it|the volume|the sound|my (?:pc|laptop)))$", "unmute"),
    # timers, alarms and reminders (in so many minutes)
    (r"^(\d+(?:\.\d+)?)\s*" + _UNIT + r"\s+(?:ka|ki|ke)\s+(?:timer|alarm|reminder)(?:\s+(?:lagao|laga do|laga|set karo|"
     r"set kar do|chalu karo|start karo|start kar do))?$", r"timer for \1 \2"),
    (r"^(?:timer|alarm)\s+(?:lagao|laga do|set karo|set kar do)\s+(\d+(?:\.\d+)?)\s*" + _UNIT + r"(?:\s+(?:ka|ki|ke))?$",
     r"timer for \1 \2"),
    (r"^(\d+(?:\.\d+)?)\s*" + _UNIT + r"\s+(?:baad|bad|me|mein|main)\s+(?:yaad dilana|yaad dila dena|yaad dilao|bata dena|"
     r"batana|bolna|bol dena)(?:\s+(?:ki|ke|to|that))?\s*(.*)$", r"remind me in \1 \2 to \3"),
    (r"^(\d+(?:\.\d+)?)\s*" + _UNIT + r"\s+(?:baad|bad|me|mein|main)\s+(.+?)\s+(?:ki|ke|ka)\s+yaad\s+(?:dilana|dila dena|"
     r"dilao|dila do|dila dijiye|dila dijiyega|dila diyo|karana|kara dena)$", r"remind me in \1 \2 to \3"),
    (r"^(.+?)\s+(?:ki|ke|ka)\s+yaad\s+(?:dilana|dila dena|dilao|dila do|dila dijiye|dila dijiyega|dila diyo|karana|kara dena)"
     r"\s+(\d+(?:\.\d+)?)\s*" + _UNIT + r"\s+(?:baad|bad|me|mein|main)$", r"remind me in \2 \3 to \1"),
    (r"^(\d+(?:\.\d+)?)\s*" + _UNIT + r"\s+(?:timer|alarm|countdown)$", r"timer for \1 \2"),
    (r"^(?:set|put|start|make|keep|create)\s+(?:an?\s+|the\s+|my\s+)?(\d+(?:\.\d+)?)\s*" + _UNIT +
     r"\s+(?:timer|alarm|countdown)$", r"timer for \1 \2"),
    (r"^(?:set|put|start|make|keep|create)\s+(?:an?\s+|the\s+|my\s+)?(?:alarm|timer|reminder|countdown)\s+(?:(?:for|in|of|after)\s+)?"
     r"(\d+(?:\.\d+)?)\s*" + _UNIT + r"$", r"timer for \1 \2"),
    (r"^(?:alarm|timer|countdown|count down)\s+(?:for|in|of|after)?\s*(\d+(?:\.\d+)?)\s*" + _UNIT + r"$", r"timer for \1 \2"),
    (r"^(?:wake me|alert me|ping me|beep|call me|tell me|notify me)(?:\s+up)?\s+(?:in|after)\s+(\d+(?:\.\d+)?)\s*" + _UNIT + r"$",
     r"timer for \1 \2"),
    (r"^remind me (?:to\s+)?(.+?)\s+after\s+(\d+(?:\.\d+)?)\s*" + _UNIT + r"$", r"remind me to \1 in \2 \3"),
    (r"^remind me after\s+", "remind me in "),
    # screenshots and locking
    (r"^(?:ek\s+)?(?:ss|screenshot|screen ka photo|screen ki photo|screen ki pic)\s+(?:lo|le lo|le|lena|le do|kheecho|kheencho|khicho|"
     r"khich lo|nikalo|lo na)$", "screenshot"),
    (r"^(?:take|capture|grab|get|click|make|snap)\s+(?:an?\s+)?(?:ss|screenshot|screen capture|pic of (?:my|the) screen|"
     r"picture of (?:my|the) screen|photo of (?:my|the) screen|snap of (?:my|the) screen)$", "screenshot"),
    (r"^(?:ss|screenshot|capture (?:my|the) screen|screenshot this|screenshot it|screenshot please)$", "screenshot"),
    (r"^(?:laptop|pc|computer|system|screen)(?:\s+ko)?\s+(?:lock karo|lock kar do|lock)$|^lock\s+(?:karo|kar do)$", "lock my pc"),
    (r"^lock(?:\s+(?:it|up|it up|my screen|the screen|screen|computer|system|my system|my computer|the laptop|the computer))?$",
     "lock my pc"),
    # YouTube and Google
    (r"^(?:search|find|look up|look for)\s+(?:on\s+)?youtube\s+(?:for\s+)?(.+)$", r"search \1 on youtube"),
    (r"^(?:listen to|put on|watch)\s+(.+?)(?:\s+on youtube)?$", r"play \1 on youtube"),
    (r"^(.+?)\s+(?:search karo|search kar do|google karo|google kar do|dhundo|dhund do)$", r"search \1"),
    (r"^google\s+(?:pe|par|me|mein)\s+(.+?)(?:\s+(?:search karo|dhundo|dekho))?$", r"search \1"),
    # weather in Hinglish and casual English
    (r"^(?:aaj\s+)?(?:ka\s+)?mausam(?:\s+(?:kaisa hai|kaisa h|kaisa he|kya hai|batao|bata do|kaisa))?$"
     r"|^aaj\s+(?:ka\s+)?mausam.*$|^aaj\s+(?:ka\s+)?weather.*$", "whats the weather"),
    (r"^kal\s+(?:ka\s+)?(?:mausam|weather).*$", "weather tomorrow"),
    (r"^(?:aaj\s+)?(?:kya\s+)?baarish\s+(?:hogi|hoga|ho rahi hai|aayegi|ayegi|hone wali hai)(?:\s+kya)?(?:\s+aaj)?$",
     "will it rain today"),
    (r"^kal\s+(?:kya\s+)?baarish\s+(?:hogi|hoga|aayegi|ayegi)(?:\s+kya)?$", "will it rain tomorrow"),
    (r"^(?:bahar\s+)?(?:kitni\s+)?(?:garmi|thand|sardi)\s+(?:hai|h|he)(?:\s+(?:bahar|kya|aaj))*$"
     r"|^temperature\s+(?:kitna|kya)\s+(?:hai|h)$|^temperature\s+batao$|^how (?:hot|cold) is it(?: outside| today)?$",
     "whats the temperature"),
    (r"^(.+?)\s+(?:ka|me|mein|main)\s+mausam(?:\s+kaisa hai)?$", r"weather in \1"),
    # other ways to say "open"
    (r"^(?:open up|bring up|fire up|pull up|boot up|load up)\s+(.+)$", r"open \1"),
    (r"^([a-z0-9][a-z0-9 .+-]{1,30}?)\s+open$", r"open \1"),
]
_CASUAL = [(re.compile(a), b) for a, b in _CASUAL]
_PLAY_MEDIA = re.compile(r"\b" + _MEDIA + r"\b")
NOTES = {
    "__note_power": "I can't shut down, restart or sign out of your PC. That's on purpose, so nothing can switch it off "
                    "by surprise. Use Start → Power when you're ready.",
    "__note_close_all": "I won't close everything at once, in case something has unsaved work. Tell me one app, "
                        "like “close chrome”.",
}


_NUMBER_CLOCK_RE = re.compile(r"\b(" + "|".join(sorted(map(re.escape, _NUMBER_WORDS), key=len, reverse=True)) +
                              r")\s+(baje|bje|am|pm|o'?clock)\b")


def _fix_spelling(low):
    for pattern, repl in _TYPO_PHRASES:
        low = re.sub(pattern, repl, low)
    words = [_TYPO_WORDS.get(w, w) for w in low.split(" ")]
    low = " ".join(words)
    low = _NUMBER_RE.sub(lambda m: f"{_NUMBER_WORDS[m.group(1)]} {m.group(2)}", low)
    low = _NUMBER_CLOCK_RE.sub(lambda m: f"{_NUMBER_WORDS[m.group(1)]} {m.group(2)}", low)
    return low


def _strip_fillers(low):
    before = None
    while before != low:
        before = low
        low = _FILLER_START.sub("", low).strip()
        low = _FILLER_END.sub("", low).strip()
    return low


def prepare(raw):
    """The cleaned-up, lower-case wording other modules (like hardware) match commands against."""
    if not raw or len(raw) > 220:
        return ""
    low = _clean(hindi.to_roman(raw)).lower()
    return _fix_spelling(_strip_fillers(_fix_spelling(low)))


def _casual(low):
    """Turn everyday words, Hinglish and spelling slips into the plain commands EDITH knows:
    "pls opne crome bro" -> "open chrome", "awaj badao" -> "volume up", "paanch minit ka timer" -> "timer for 5 minutes"."""
    low = _fix_spelling(_strip_fillers(_fix_spelling(low)))
    for pattern, repl in _CASUAL:
        m = pattern.search(low)
        if m:
            if repl == "__close":
                return "__close " + (m.group(1) or m.group(2) or "").strip()
            if repl.startswith("__note"):
                return repl
            low = pattern.sub(repl, low, count=1).strip()
            low = re.sub(r"\s+to\s*$", "", low)  # "remind me in 5 minutes to" with nothing after it
            break
    if low.startswith("play ") and " on youtube" not in low and _PLAY_MEDIA.search(low):
        low += " on youtube"
    m = re.match(r"^(?:take me to|go to|navigate to|head to|get me to|bring me to|visit|jump to|switch to)\s+(?:the\s+|my\s+)?(.+)$", low)
    if m:
        target = re.sub(r"\s+(?:website|site|page|app|folder)$", "", m.group(1)).strip()
        if target in SITES or target in FOLDERS or re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", target):
            low = "open " + target
    return low


def _seconds(num, unit):
    unit = unit.lower().rstrip("s") or "s"
    return int(float(num) * _UNITS.get(unit, 60))


_ALARM_SET = re.compile(r"\b(alarm|wake me|wake up|uthana|utha dena|utha do|jagana|jaga dena|jaga do|remind me|reminder|"
                        r"yaad dilana|yaad dila dena|yaad dilao|yaad dila do)\b")
_ALARM_NOUN = re.compile(r"\b(alarms?|timers?|reminders?)\b")
_DURATION = re.compile(r"\b(?:in|after)\s+\d+(?:\.\d+)?\s*(?:seconds|minutes|hours|secs?|mins?)\b|"
                       r"\b\d+(?:\.\d+)?\s*(?:seconds|minutes|hours|secs?|mins?)\s+(?:baad|bad|me|mein|main|ka|ki|ke)\b|"
                       r"\b\d+(?:\.\d+)?\s*(?:seconds|minutes|hours|secs?|mins?)\s+(?:timer|alarm|countdown)\b")


_STATEMENT = re.compile(r"\b(?:i|we|he|she|they|you|my \w+)\s+(?:usually\s+|always\s+|normally\s+|generally\s+|daily\s+)?"
                        r"(?:wake|wakes|get|gets|woke)\s+up\b|\b(?:main|mai|hum)\s+(?:roz\s+)?(?:\d+\s+baje\s+)?uthta\b")


def _alarm_command(low):
    """Alarms at a clock time, plus listing and cancelling timers and alarms."""
    words = low.split()
    if not words or len(words) > 16:
        return None
    if _STATEMENT.search(low) and not re.search(r"\b(?:wake me|remind me|set|alarm|lagao|laga do)\b", low):
        return None
    noun = _ALARM_NOUN.search(low)
    m = re.match(r"^(?:stop|don'?t|do not|no more)\s+(?:reminding me|remind me)\s+(?:to|about|of)\s+(.+)$", low) or \
        re.match(r"^(.+?)\s+(?:ki|ke liye|ka)\s+yaad\s+(?:mat dilana|mat dilao|mat dila|dilana band karo|dilana band kar do|band karo)$", low)
    if m:
        return Command("alarm_cancel", "reminder", {"label": m.group(1)})
    if noun and len(words) <= 9 and re.search(r"\b(cancel|delete|remove|clear|hatao|hata do|stop|band|off|nahi chahiye)\b", low):
        if re.search(r"\b(all|every|sab|saare|sare|sabhi)\b", low) and not re.search(r"\bevery\s+(?:\d|hours|minutes|day|morning)", low):
            which = "all"
        else:
            due = alarms.parse_clock(low)
            which = f"at:{due}" if due else ("timer" if "timer" in low and "alarm" not in low else
                                             "alarm" if "alarm" in low and "timer" not in low else
                                             "reminder" if "remind" in low else "next")
        label = re.sub(r"\b(?:cancel|delete|remove|clear|hatao|hata do|stop|band|off|nahi chahiye|karo|kar do|the|my|a|an|"
                       r"alarms?|timers?|reminders?|wala|wali|wale|ka|ki|ke|for|to|about|please|repeating|daily|hourly|"
                       r"every|hours?|minutes?|day|at|\d+(?::\d+)?|am|pm|baje|today|tomorrow|kal|aaj)\b", " ", low)
        label = re.sub(r"\s+", " ", label).strip()
        return Command("alarm_cancel", which, {"label": label} if len(label) >= 3 else {})
    if noun and len(words) <= 8 and not re.match(r"^(?:why|how|kyu|kyun|kaise)\b", low) and \
            re.search(r"\b(my|mere|meri|do i have|have i set|any|show|list|dikhao|batao|kitne|"
                                              r"kya hain|kaun se|active|upcoming|pending|are set|set hain)\b"
                                              r"|^(?:alarms?|timers?|reminders?)$", low):
        return Command("alarm_list", "")
    rep = _repeat_command(low)
    if rep:
        return rep
    if _ALARM_SET.search(low) and not _DURATION.search(low):
        if re.search(r"\b(how|what is|what's|explain|why|kaise|kya hota)\b", low):
            return None
        kind = "reminder" if re.search(r"\b(remind|reminder|yaad)\b", low) else "alarm"
        due = alarms.parse_clock(low, prefer_pm=kind == "reminder")
        if not due:
            return None
        due = _morning_if_waking(low, due)
        label = ""
        m = re.search(r"\b(?:to|ki|ke liye|that|about|for)\s+(?!\d)(.+)$", low)
        if kind == "reminder" and m:
            label = m.group(1)
        elif kind == "reminder":
            m = re.match(r"^(?:remind me\s+)?(?:to\s+)?(.+?)\s+(?:at|@)\s", low)
            label = m.group(1) if m and not re.match(r"^(?:remind me|at)\b", m.group(1)) else ""
        label = re.sub(r"\b(?:at|@)?\s*\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.|baje|bje|o'?clock)?\b", " ", label)
        label = re.sub(r"\b(?:subah|shaam|sham|raat|dopahar|tomorrow|kal|today|aaj|tonight|in the morning|in the evening|"
                       r"at night|yaad dilana|yaad dila dena|remind me|please|alarm|lagao|laga do|set)\b", " ", label)
        label = re.sub(r"\s+", " ", label).strip(" ,.")
        return Command("alarm", "", {"due": due, "label": label or ("Alarm" if kind == "alarm" else "Reminder"),
                                    "kind": kind})
    return None


_EVERY_DAY = r"(?:every\s*day|everyday|daily|roz|rozana|roj|har din|har roz|each day|every morning|every evening|every night|" \
             r"har subah|har shaam|har raat|roz subah|roz shaam|roz raat)"
_WEEKDAY_NAMES = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
                  "somvar": 0, "mangalvar": 1, "budhvar": 2, "guruvar": 3, "shukravar": 4, "shanivar": 5, "ravivar": 6}


def _morning_if_waking(low, due):
    """ "wake me at 7" means 7 in the morning, even when it's the afternoon now."""
    if not re.search(r"\b(wake|uthana|utha dena|utha do|jagana|jaga dena|jaga do)\b", low) or \
            re.search(r"\b(am|pm|a\.m\.|p\.m\.|evening|night|shaam|sham|raat|dopahar|afternoon|tonight|noon)\b", low):
        return due
    from datetime import datetime, timedelta
    dt = datetime.fromtimestamp(due)
    if dt.hour >= 12 and dt.hour != 12:
        dt -= timedelta(hours=12)
        while dt <= datetime.now():
            dt += timedelta(days=1)
    return dt.timestamp()


def _repeat_label(low):
    m = re.search(r"\b(?:to|that|about)\s+(?!\d)(.+)$", low)
    label = m.group(1) if m else ""
    if not label:
        m = re.search(r"^(?:.*?\b(?:hours|minutes|din|roz|rozana|daily|subah|shaam|raat|baje|\d)\s+)?(?:mujhe\s+)?(.+?)\s+(?:ki|ke liye|ka)?\s*"
                      r"yaad\s+(?:dilana|dila dena|dilao|dila do)", low)
        label = m.group(1) if m else ""
    if not label:
        m = re.search(r"\byaad\s+(?:dilana|dila dena|dilao|dila do)\s+(?:ki|ke|that|to)\s+(.+)$", low)
        label = m.group(1) if m else ""
    label = re.sub(r"\b(?:every|har)\s+(?:\d+(?:\.\d+)?\s*)?(?:minutes|hours|seconds|day|days|morning|evening|night|week|"
                   + "|".join(_WEEKDAY_NAMES) + r")\b", " ", label)
    label = re.sub(r"\b(?:" + _EVERY_DAY + r"|hourly|at|@)\b", " ", label)
    label = re.sub(r"\b\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.|baje|bje|o'?clock)?\b", " ", label)
    label = re.sub(r"\b(?:subah|shaam|sham|raat|dopahar|in the morning|in the evening|at night|tonight|mein|me|ki|ke liye|"
                   r"yaad dilana|remind me|please|alarm|reminder|lagao|laga do|set|mujhe)\b", " ", label)
    label = re.sub(r"\s+", " ", label).strip(" ,.")
    return re.sub(r"^(?:the|a|an|my)\s+", "", label)


def _repeat_command(low):
    """Reminders and alarms that come back: "remind me every hour to drink water", "wake me up every day at 7 am",
    "har ghante paani peene ki yaad dilana", "remind me every monday at 9 am about the lab"."""
    if not _ALARM_SET.search(low) or re.search(r"\b(how|what is|what's|explain|why|kaise|kya hota)\b", low):
        return None
    kind = "reminder" if re.search(r"\b(remind|reminder|yaad)\b", low) else "alarm"
    m = re.search(r"\b(?:every|har)\s+(?:(\d+(?:\.\d+)?)\s*)?(minutes|hours)\b", low) or \
        re.search(r"\b(hourly)\b", low)
    if m:
        if m.group(1) == "hourly":
            secs, every = 3600, "every hour"
        else:
            n = float(m.group(1) or 1)
            secs = int(n * (3600 if m.group(2) == "hours" else 60))
            unit = "hour" if m.group(2) == "hours" else "minute"
            every = f"every {unit}" if n == 1 else f"every {n:g} {unit}s"
        if secs < 60:
            return Command("note", "Repeating reminders need to be at least a minute apart.")
        label = _repeat_label(low) or ("Reminder" if kind == "reminder" else "Alarm")
        return Command("alarm", "", {"due": time.time() + secs, "label": label, "kind": "reminder", "repeat": secs, "every": every})
    day = re.search(r"\b(?:every|har)\s+(" + "|".join(_WEEKDAY_NAMES) + r")\b", low)
    daily = re.search(r"\b" + _EVERY_DAY + r"\b", low)
    if not day and not daily:
        return None
    due = alarms.parse_clock(re.sub(r"\b(?:kal|tomorrow)\b", "", low), prefer_pm=kind == "reminder")
    if not due:
        return Command("note", "At what time? Say something like “remind me every day at 9 pm to revise”.")
    from datetime import datetime, timedelta
    dt = datetime.fromtimestamp(due)
    want = "am" if re.search(r"\b(?:every morning|har subah|roz subah|wake|uthana|utha dena|utha do|jagana|jaga dena|jaga do)\b", low) and \
        not re.search(r"\b(?:pm|p\.m\.|evening|night|shaam|raat|dopahar|afternoon|tonight)\b", low) else \
        "pm" if re.search(r"\b(?:every evening|every night|har shaam|har raat|roz shaam|roz raat)\b", low) else ""
    if not re.search(r"\b(am|pm|a\.m\.|p\.m\.)\b", low):
        if want == "am" and dt.hour >= 12:
            dt -= timedelta(hours=12)
        elif want == "pm" and dt.hour < 12:
            dt += timedelta(hours=12)
    now = datetime.now()
    if day:
        target = _WEEKDAY_NAMES[day.group(1)]
        dt = now.replace(hour=dt.hour, minute=dt.minute, second=0, microsecond=0) + timedelta(days=(target - now.weekday()) % 7)
        repeat, every = 7 * 86400, f"every {day.group(1).capitalize()}"
    else:
        dt = now.replace(hour=dt.hour, minute=dt.minute, second=0, microsecond=0)
        repeat, every = 86400, "every day"
    while dt <= now:
        dt += timedelta(seconds=repeat)
    label = _repeat_label(low) or ("Reminder" if kind == "reminder" else "Alarm")
    return Command("alarm", "", {"due": dt.timestamp(), "label": label, "kind": kind, "repeat": repeat, "every": every})


def _light(raw):
    """(lower-case text, the same text in the user's own case) after cleaning: no spelling fixes."""
    cased = _clean(hindi.to_roman(raw))
    low = cased.lower()
    light = _strip_fillers(low)
    start = low.find(light) if light else -1
    return light, (cased[start:start + len(light)] if start >= 0 else light)


def _helpers(raw, low):
    """EDITH's own helpers: planner (to-dos, study, briefing), the laptop, files/screen/clipboard, instant answers."""
    light, cased = _light(raw)
    prepared = _fix_spelling(_strip_fillers(_fix_spelling(low)))
    said = _clean(hindi.to_roman(raw)).lower()
    return (planner.detect(light, cased, prepared, said) or pcinfo.detect(prepared) or finder.detect(prepared, light)
            or _instant(light, raw))


def _instant(light, raw):
    text = smart.answer(light, raw)
    return Command("instant", "", {"text": text}) if text else None


# Helpers that only read or write EDITH's own data (or just work something out) still work when
# "Let EDITH carry out commands" is switched off.
ALWAYS_OK = {"remember", "instant", "todo", "study", "briefing", "battery", "status", "ring", "learn", "forget", "memory"}


_RING_STOP = re.compile(r"^(?:stop|stop it|stop that|stop the (?:alarm|ringing|sound|reminder|timer)|stop alarm|turn (?:it |the alarm )?off|"
                        r"turn off the alarm|alarm off|dismiss|dismiss (?:it|the alarm)|enough|ok|okay|ok i'?m up|i'?m up|i'?m awake|"
                        r"band karo|band kar do|alarm band karo|alarm band kar do|alarm band|bas|bas karo|chup|uth gaya|uth gayi|"
                        r"utha gaya|jag gaya|jag gayi|shut up|be quiet)$")
_RING_SNOOZE = re.compile(r"^(?:snooze|snooze it|snooze (?:the )?alarm|snooze for (\d+) minutes?|(\d+) more minutes?|five more minutes|"
                          r"5 minutes? (?:more|aur)|(\d+) minutes? (?:aur|baad mein|baad)|thodi der aur|thoda aur sone do|"
                          r"let me sleep|sone do|aur sone do)$")


def _ring_command(raw):
    if not tones.ringing() or not raw or len(raw) > 60:
        return None
    low = _strip_fillers(_clean(hindi.to_roman(raw)).lower()).strip(" .!")
    m = _RING_SNOOZE.match(low)
    if m:
        n = next((int(g) for g in m.groups() if g), 5)
        return Command("ring", "snooze", {"minutes": n})
    if _RING_STOP.match(low):
        return Command("ring", "stop")
    return None


# ------------------------------------------------------------------ memory and learning

_THIS = r"(?:this|that|it|ye|yeh|ise|isko|isse|is baat ko|ye baat|yeh baat)"
_YAAD = r"(?:yaad|yad)\s*rakh(?:\s?(?:lo|lena|le|na hai|na|o|iyo|en))?"
_REMEMBER_PATTERNS = [
    # "remember this" / "yaad rakh lo" / "isko yaad rakhna": what was just said in the chat
    (re.compile(rf"^(?:please |pls |ok |okay )?(?:remember|save|note|memorise|memorize)(?: down)? {_THIS}(?: (?:please|for me|in (?:your )?memory|to (?:your )?memory))?$"), "chat"),
    (re.compile(rf"^(?:{_THIS} )?(?:{_YAAD}|note kar(?: ?lo| ?lena| ?le|o)|save kar(?: ?lo| ?do|o))(?: please| na| yaar)?$"), "chat"),
    (re.compile(r"^(?:save|add) (?:this|that|it) (?:to|in) (?:your |my )?memory$"), "chat"),
    # "yaad rakhna ki ...", "note kar lo ki ...", "remember: ..."
    (re.compile(rf"^(?:{_YAAD}|note kar(?: ?lo| ?lena| ?le|o))\s*(?:ki|ke|k|:)\s+(?P<fact>.{{3,}})$"), "fact"),
    (re.compile(r"^(?:remember|don'?t forget|do not forget|never forget)\s*(?::|that)\s*(?P<fact>.{3,})$"), "fact"),
    (re.compile(rf"^(?P<fact>.{{3,}}?)[,.]?\s+(?:{_YAAD})(?: please| na| yaar)?$"), "fact"),
]
_FORGET = re.compile(r"^(?:please |pls )?(?:forget|bhool ja(?:o|na)?|bhul ja(?:o|na)?|bhula do)(?: about| ki| the fact that| that| the phrase)?\s+(?P<what>.+?)\s*$"
                     r"|^(?:delete|remove|erase|clear) (?P<what2>.+?) from (?:your |my )?memory$"
                     r"|^(?P<what3>.+?)\s+(?:bhool ja(?:o|na)?|bhul ja(?:o|na)?|bhula do|mat yaad rakhna|yaad mat rakhna)$")
# "forget that" / "bhool jao" right after saving something undoes it. "forget it" usually just means "never mind".
_THAT = r"(?:this|that|ye|yeh|ise|isko|ye baat|yeh baat)"
_FORGET_THIS = re.compile(rf"^(?:please )?(?:forget|bhool ja(?:o)?|bhul ja(?:o)?)(?: {_THAT})?(?: please)?$|^{_THAT} (?:bhool ja(?:o)?|bhul ja(?:o)?)$")
_SHOW_MEMORY = re.compile(r"^(?:what do you (?:remember|know)(?: about me)?|what have you remembered|what all do you remember|"
                          r"what'?s in your memory|(?:show|list|tell)(?: me)? (?:your |my |the )?memor(?:y|ies)|"
                          r"(?:meri |apni |tumhari )?memory (?:dikhao|batao|dikha|bata)|tumhe(?: mere baare mein| mere bare me)? kya(?: kya)? yaad hai|"
                          r"kya kya yaad hai|mere baare mein kya jaanti ho|what do you know about me)\s*\??$")
_SHOW_LEARNED = re.compile(r"^(?:what (?:phrases|words|commands) (?:have you|did you) learn(?:ed|t)|(?:show|list)(?: me)?(?: the| my)? "
                           r"(?:learn(?:ed|t)|taught) (?:phrases|words|commands)|learn(?:ed|t) phrases|tumne kya(?: kya)? seekha|"
                           r"kya kya seekha)\s*\??$")
_TEACH = [
    re.compile(r"^(?:when|whenever|if) i (?:say|type|write|tell you)\s+[\"“'‘](?P<say>[^\"”'’]{2,60})[\"”'’]\s*,?\s*"
               r"(?:(?:that|it|this)\s+)?(?:means?|then|you should|do|=|->|i mean|it means)?\s*(?P<means>.{2,120})$"),
    re.compile(r"^(?:when|whenever|if) i (?:say|type|write|tell you)\s+(?P<say>.{2,60}?)\s*(?:,|\bthen\b|\bit means\b|\bthat means\b|"
               r"\bi mean\b|\bmeans\b|\byou should\b|=|->)\s*(?P<means>.{2,120})$"),
    re.compile(r"^jab(?: bhi)? (?:main|mai|me|mein|mai) (?:bolu|bolun|boloon|bolu|kahu|kahun|bolta hu|bolta hoon|bolunga|bolti hu|"
               r"likhu|likhun|type karu)\s+[\"“'‘]?(?P<say>.{2,60}?)[\"”'’]?\s*,?\s+(?:to|toh|tab|tab tum|toh tum|to tum)\s+"
               r"(?:(?:uska |iska )?matlab(?: hai)?\s+)?(?P<means>.{2,120}?)(?:\s+(?:karna|kar dena|kar do|karo|hai|samajhna|samjhna))?$"),
    re.compile(r"^learn(?: that)?\s+[\"“'‘]?(?P<say>.{2,60}?)[\"”'’]?\s+(?:means|=)\s+(?P<means>.{2,120})$"),
]


def _memory_command(raw, low, text):
    """Memory and teaching commands, checked before everything else. Returns a Command or None."""
    ans = learning.answer_offer(raw)
    if ans:
        return Command("learn", ans)
    for rx in _TEACH:
        m = rx.match(low)
        if m:
            off = len(text) - len(low)
            say = text[m.start("say") + off:m.end("say") + off].strip(" \"“”'‘’,")
            means = text[m.start("means") + off:m.end("means") + off].strip(" \"“”'‘’.")
            return Command("learn", "teach", extra={"say": say, "means": means})
    if _SHOW_LEARNED.match(low):
        return Command("memory", "phrases")
    if _SHOW_MEMORY.match(low):
        return Command("memory", "list")
    if _FORGET_THIS.match(low):
        return Command("forget", "that")
    m = _FORGET.match(low)
    if m:
        what = (m.group("what") or m.group("what2") or m.group("what3") or "").strip(" \"“”'‘’.?")
        if what and not re.match(r"^(?:it|about it|it please|kuch nahi|nothing|everything|all|sab|sab kuch|everything about me)$", what):
            return Command("forget", what)
        if re.match(r"^(?:everything|all|sab|sab kuch|everything about me)$", what or ""):
            return Command("note", "I'd rather not wipe my whole memory from one sentence. To clear it, open Memory and "
                                   "empty the “About you” box, or tell me one thing at a time to forget.")
        return None
    for rx, how in _REMEMBER_PATTERNS:
        m = rx.match(low)
        if m:
            if how == "chat":
                return Command("remember", "", extra={"from_chat": True})
            fact = m.group("fact").strip()
            if re.fullmatch(_THIS, fact):
                return Command("remember", "", extra={"from_chat": True})
            off = len(text) - len(low)
            return Command("remember", text[m.start("fact") + off:m.end("fact") + off].strip())
    return None


# ------------------------------------------------------------------ long, polite English

_EN_QUESTION = re.compile(r"^(?:how|why|what|when|where|who|which|whose|explain|describe|define|teach me|write|compose|"
                          r"translate|summari[sz]e|calculate|solve|is|are|was|were|does|do|did|should|shall|tell me about|"
                          r"tell me a|give me an? (?:example|idea|summary|explanation))\b")
_EN_POLITE = re.compile(r"^(?:can|could|would|will|wo)(?:n'?t)? (?:you|u)\b|^(?:would|do) you mind\b|^is it possible\b|"
                        r"^(?:are|would) you (?:be )?able to\b")
_EN_GREETING = re.compile(r"^(?:(?:hey|hi|hello|ok|okay|so|um+|uh+|well|yo|oh|alright|right)\b[,!.]?\s*|(?:edith|jarvis)\b[,!.]?\s*)+")
_EN_WRAPPER = re.compile(r"^(?:please|pls|kindly|just|go ahead and|quickly|now|then|also|actually|"
                         r"(?:would|do) you mind(?: please)?|(?:would|will) you be able to|are you able to|mind|be able to|"
                         r"(?:can|could|would|will)(?:n'?t)? (?:you|u)(?: please| kindly| just| maybe| quickly)?|"
                         r"(?:show|tell) me(?= (?:how|what|if|whether|when))|let me know(?= (?:how|what|if|whether))|"
                         r"is it possible(?: for you)? to|i (?:want|need|would like|'d like) you to|i'?d like you to|"
                         r"i (?:want|need|would like|'d like) to|i'?d like to|help me|let'?s|try (?:to|and)|"
                         r"you (?:can|should|could) (?:please )?|please (?:can|could) you)\s+")
_EN_TAIL = re.compile(r"\s+(?:for me|please|pls|right now|now|real quick|quickly|asap|as soon as possible|"
                      r"for a (?:bit|second|sec|moment|while|minute|little while)|for a few (?:minutes|seconds)|"
                      r"a (?:little|little bit|bit|tiny bit)|(?:a )?little bit|a lot|if you can|if possible|if you don'?t mind|"
                      r"when you (?:can|get a chance)|okay|ok|thanks|thank you|on my (?:laptop|computer|pc|system)|"
                      r"for today|today|tonight|again|will you|would you|yeah|then|too|"
                      r"of (?:my|the|this) (?:screen|desktop|display|whole screen))\s*[?.!]*$")
_EN_REASON = re.compile(r"\s*[,;]?\s+(?:because|cause|'?cuz|since|as i(?:'m| am)?|so that|so i can|so i|"
                        r"i'?m (?:done|going|leaving|out|awake|up|busy|back|finished)|i am (?:done|going|leaving)|"
                        r"i don'?t (?:like|want|need)|someone is|somebody is|my (?:mom|dad|friend) is)\b.*$")
_GERUND = {"opening": "open", "turning": "turn", "pausing": "pause", "taking": "take", "closing": "close", "setting": "set",
           "locking": "lock", "playing": "play", "muting": "mute", "unmuting": "unmute", "starting": "start",
           "stopping": "stop", "showing": "show", "checking": "check", "making": "make", "giving": "give",
           "telling": "tell", "adding": "add", "reminding": "remind", "searching": "search", "finding": "find",
           "increasing": "increase", "decreasing": "decrease", "lowering": "lower", "raising": "raise", "reducing": "reduce",
           "putting": "put", "switching": "switch", "launching": "launch", "skipping": "skip", "resuming": "resume",
           "running": "run", "booting": "boot", "bringing": "bring", "dimming": "dim"}
_EN_REWRITES = [
    (r"^(?:it'?s|its|it is|this is|the (?:music|sound|volume|audio|song) is)\s+(?:way |so |really |very |a bit |kinda )?too loud(?: here)?$", "volume down"),
    (r"^(?:i can'?t hear(?: anything| it| you| a thing)?|i can barely hear(?: anything| it)?|"
     r"(?:it'?s|its|it is|the (?:music|sound|volume|audio) is) (?:way |so |really |very )?too (?:quiet|low|soft))$", "volume up"),
    (r"^(?:the )?(?:screen|display) is (?:way |so |really |very )?too bright$|^it'?s (?:way |so )?too bright(?: here)?$", "brightness down"),
    (r"^(?:the )?(?:screen|display) is (?:way |so |really |very )?too (?:dark|dim)$|^it'?s (?:way |so )?too dark$|"
     r"^i can'?t see(?: properly| anything| clearly)?$", "brightness up"),
    (r"^(?:play|go to|skip to|put on) (?:the )?next (?:song|track|one|video)$", "next song"),
    (r"^(?:play|go back to|put on) (?:the )?(?:previous|last) (?:song|track|one)$", "previous song"),
    (r"^pause (?:whatever(?:'s| is) playing|what(?:'s| is) playing|everything|it all)$", "pause music"),
    (r"^(?:tell me |let me know |show me )?how much (?:battery|charge)(?: (?:is|do i have))?(?: (?:left|remaining))?(?: (?:on|in) (?:my |the )?(?:laptop|computer|pc))?$", "battery"),
    (r"^take (?:a |one )?(?:quick |fast )?(?:screenshot|screen shot|snapshot of the screen)$", "take a screenshot"),
    (r"^(?:check|show|give me|tell me|get)(?: me)? (?:my |the )?(?:laptop|pc|computer|system) (?:status|health|report)$", "laptop status"),
]
_EN_REWRITES = [(re.compile(p), r) for p, r in _EN_REWRITES]


_EN_VERBS = {"open", "close", "play", "pause", "resume", "turn", "set", "start", "stop", "lock", "take", "mute", "unmute",
             "show", "add", "remind", "search", "find", "check", "make", "increase", "decrease", "lower", "raise",
             "launch", "put", "skip", "switch", "volume", "brightness", "next", "previous", "dim"}


def _english_cores(low):
    """Long, polite English reduced to the command inside it, most likely first:
    "hey edith, could you please turn the volume down a little bit because it's too loud" -> "turn the volume down".
    Questions ("how do I take a screenshot?", "explain recursion") are left alone for the AI."""
    s = _EN_GREETING.sub("", low.strip()).strip()
    if not s:
        return []
    if not _EN_POLITE.match(s) and (_EN_QUESTION.match(s) or "?" in s):
        # a question: only trim the edges ("hey edith what's on my to do list for today"); the normal check then
        # decides, so "how do I take a screenshot?" stays a question for the AI
        c = s.rstrip("?.! ")
        for _ in range(4):
            c = _EN_TAIL.sub("", c).strip()
        return [c] if c and c != low else []
    s = s.rstrip("?.! ")
    clauses = [c for c in re.split(r"\s*(?:[,;:]|\s-\s|\band then\b|\bthen\b|\bbut\b|\. )\s*", s) if c.strip()]
    out, asked = [], []
    for clause in clauses:
        c = _EN_REASON.sub("", clause).strip()
        polite = bool(_EN_WRAPPER.match(c)) or bool(_EN_POLITE.match(c))
        for _ in range(6):                               # peel the polite layers off both ends
            before = c
            c = _EN_GREETING.sub("", c).strip()
            c = _EN_WRAPPER.sub("", c).strip()
            c = _EN_TAIL.sub("", c).strip()
            if c == before:
                break
        first, _, rest = c.partition(" ")
        if first in _GERUND:
            c = (_GERUND[first] + " " + rest).strip()
        for rx, repl in _EN_REWRITES:
            if rx.match(c):
                c = repl
                break
        m = re.match(r"^(open|launch|go to)\s+(.+?)\s+(?:in|on|using) (?:the |my )?(?:chrome|browser|google chrome|edge|web)$", c)
        if m:
            c = f"open {m.group(2)}"
        if c and c != low and c not in out + asked:
            (asked if polite or c.split()[0] in _EN_VERBS else out).append(c)
    return asked + out                                    # the requests before the statements around them


def _from_english(low, depth):
    """Try the command inside a long English sentence. Only plain commands count: not chat, and "open X in chrome"
    only when X is a site I know (otherwise the Chrome helper handles it)."""
    for core in _english_cores(low):
        if len(core.split()) > 14:
            continue
        cmd = detect(core, _depth=depth + 1)
        if cmd and cmd.kind not in ("ask", "remember", "forget", "memory", "learn", "note", "browser"):
            return cmd
    return None


def detect(raw, _depth=0):
    """Return a Command if the message is a direct command, else None (it's a normal chat message)."""
    raw = _unquote(raw)
    dont = _dont(raw)
    if dont:
        return dont
    if _depth == 0 and any(_dont(p) for p in split_parts(raw)):
        return None                                    # a "don't" with more after it: detect_many sorts it out
    ring = _ring_command(raw)
    if ring:
        return ring
    if raw and len(raw) <= 300 and "\n" not in raw.strip() and _depth == 0:
        t = _clean(hindi.to_roman(raw))
        mem = _memory_command(raw, t.lower().strip(), t.strip())
        if mem:
            return mem
        means = learning.lookup(raw)                  # a phrase you taught me
        if means:
            cmd = detect(means, _depth=1)
            if cmd:
                cmd.extra = dict(cmd.extra or {}, learned=raw)
                return cmd
        long_low = re.sub(r"\s+", " ", hindi.to_roman(raw).lower()).strip()    # the wording as said, not pre-trimmed
        if len(long_low.split()) >= 7 and (re.search(r"[,;]|\b(?:because|since|so that|so i can|i'?m|i don'?t)\b", long_low)
                                           or _EN_POLITE.match(_EN_GREETING.sub("", long_low))):
            cmd = _from_english(long_low, _depth)
            if cmd:
                return cmd
        cmd = _not_advice(_sane_target(_detect_plain(raw)), raw)
        if cmd is None or cmd.kind == "browser":
            better = _from_english(long_low, _depth)
            if better:
                return better
        if cmd is None:                                   # a taught phrase with a small typo ("gaana rok dee")
            means = learning.lookup(raw, fuzzy=True)
            if means:
                learned = detect(means, _depth=1)
                if learned:
                    learned.extra = dict(learned.extra or {}, learned=raw)
                    return learned
        return cmd
    return _not_advice(_sane_target(_detect_plain(raw)), raw)



# ----------------------------------------------------------------------------- several commands in one message
_JOINS = re.compile(r"\s*,?\s+(?:and then|and also|and after that|and|aur phir|aur fir|aur saath mein|aur|phir|fir|then|"
                    r"uske baad|iske baad|after that|plus|but|lekin|magar|bas|और|फिर|और फिर|लेकिन|बस)\s+|\s*[,;]\s+|"
                    r"(?<=[.!?])\s+", re.I)
_QUESTION = re.compile(r"\?|\b(?:kyun|kyu|kyon|why|how|kaise|kaisa|kya|what|when|kab|kahan|where|kaun|who|which|kitna|kitni|"
                       r"kitne|batao|bata do|bataiye|tell me|explain|samjhao)\b", re.I)
_GRABBY = {"app", "close", "browser", "folder", "url", "volume", "brightness", "media", "lock", "screenshot", "hardware"}
# Things that change something on the laptop or in EDITH (as opposed to answers like sums, GST, time or battery)
ACTION_KINDS = {"volume", "brightness", "media", "app", "url", "browser", "close", "folder", "lock", "screenshot", "timer",
                "alarm", "alarm_cancel", "todo", "study", "remember", "forget", "learn", "hardware", "type", "clipboard"}
# Asking for advice or how to do something is a question, even when it names a command: "15 minute ka timer lagana
# chahiye ya 25?", "should I close chrome?", "how do I take a screenshot?", "alarm kab lagau, 6 ya 7?"
ADVICE = re.compile(
    r"\b(?:\w+(?:na|ni|ne)\s+chahiye|chahiye\s+(?:ya|kya)|chahiye\s*\?|should (?:i|we)|shall i|do i need|how (?:do|can|should) (?:i|we|you)|"
    r"how to|kaise|kab (?:lagau|lagaun|lagaon|karu|karun|rakhu|rakhun|kholu|kholun)|kitna rakhu|kitni rakhu|kitne baje|"
    r"kaun sa|kaunsa|konsa|which (?:one|is)|is it (?:good|bad|better|okay|ok|safe)|better hai|sahi hai|zaroori hai|"
    r"accha hai kya|theek hai kya)\b|\b(?:ya|or)\s+\d+(?:\s*(?:baje|min|minute|minutes))?\s*\??\s*$", re.I)


def _not_advice(cmd, raw):
    """An action only for a request, never for a question about it."""
    if cmd is not None and cmd.kind in ACTION_KINDS and ADVICE.search(_unquote(raw)):
        return None
    return cmd
# kinds whose own text can contain "and" ("add eggs and milk to my list"): a split must add a different kind of command
_FREE_TEXT = {"todo", "remember", "alarm", "timer", "url", "type", "note", "study", "instant", "memory"}
_NOT_IN_A_ROW = {"ask", "learn", "forget"}        # these change what happens next, so they stay alone
_OPEN_CLOSE = re.compile(r"^(open|launch|start|close|quit|exit)\s+|\s+(kholo|khol do|chalu karo|band karo|band kar do)$", re.I)
MAX_IN_A_ROW = 4
_NOT_A_NAME = {"my", "me", "mera", "meri", "mere", "your", "the", "a", "an", "this", "that", "it", "send", "delete",
               "remove", "share", "pay", "post", "submit", "data", "all", "everything", "sab", "kuch", "to", "for",
               "with", "and", "please", "bhejo", "bhej", "hatao", "mitao", "play", "search", "set", "start", "stop",
               "add", "remind", "call", "turn", "make", "find", "show", "tell", "write", "type", "read", "lock", "go",
               "watch", "listen", "karo", "kar", "chalao", "bajao", "lagao", "laga", "band", "do", "de", "dena"}


def split_parts(raw):
    """The pieces of a message joined with "and", "aur", "phir", "then" or a comma. One piece if there's no join."""
    text = (raw or "").strip()
    if not text or "\n" in text or len(text) > 300:
        return [text] if text else []
    parts = [p.strip(" ,;.") for p in _JOINS.split(text)]
    return [p for p in parts if p]


def _carry_verb(part, neighbours, one):
    """"open youtube and spotify": the bare "spotify" borrows the verb from its neighbour."""
    words = part.lower().split()
    if len(words) > 2 or _NOT_A_NAME.intersection(words):
        return None                                   # only a short app or site name: "spotify", "google classroom"
    for n in neighbours:
        m = _OPEN_CLOSE.search(n or "")
        if not m:
            continue
        tried = f"{m.group(1)} {part}" if m.group(1) else f"{part} {m.group(2)}"
        cmd = one(tried)
        if cmd and cmd.kind in ("app", "url", "close", "folder"):
            return cmd
    return None


def detect_many(raw, one=None):
    """Every command in a message, in order: "awaz kam karo aur youtube kholo" gives two. A message is only split
    when every piece is a command by itself, so "remind me to buy bread and milk" stays one reminder.
    `one` reads a single piece (the hardware check, then detect); returns [] when it isn't a command at all."""
    one = one or detect
    parts = split_parts(raw)
    negated = [p for p in parts if _dont(p)]
    if negated:                                        # "chrome mat kholna, bas ye batao ...": that part never runs
        rest = [p for p in parts if p not in negated]
        if not rest:
            return [_dont(raw) or _dont(negated[0])]
        found = [one(p) for p in rest]
        if all(found) and not any(c.kind in _NOT_IN_A_ROW for c in found):
            return found
        return []                                      # the rest is a question or chat: the brain answers it
    whole = one(raw)
    if len(parts) < 2 or len(parts) > 8:
        return [whole] if whole else []
    found = []
    for i, p in enumerate(parts):                      # "open youtube and spotify", "youtube aur spotify kholo"
        near = [parts[j] for j in (i - 1, i + 1) if 0 <= j < len(parts)]
        own = one(p)
        misread = own is not None and own.kind == "url" and p.lower().startswith("google ") and \
            own.target.startswith("https://www.google.com/search")
        if own is None or misread:                     # next to "open ...", "google classroom" is the site, not a search
            own = _carry_verb(p, near, one) or own
        found.append(own)
    if any(c is None for c in found):
        asking = [p for p, c in zip(parts, found) if c is None and len(p.split()) >= 3 and _QUESTION.search(p)]
        if asking and (whole is None or whole.kind in _GRABBY):
            return []                                  # "close chrome, laptop hang kyun ho raha hai?": the brain answers
        # pieces that aren't commands alone may still join into one ("set an alarm for 7, and call it gym")
        return [whole] if whole else []
    if len(found) > MAX_IN_A_ROW or any(c.kind in _NOT_IN_A_ROW for c in found):
        return [whole] if whole else []
    if whole and whole.kind in _FREE_TEXT and all(c.kind in _FREE_TEXT for c in found) and \
            len({c.kind for c in found}) == 1 and whole.kind == found[0].kind:
        return [whole]                                 # "add eggs and milk to my list": one to-do, not two
    return found


# "chrome mat kholo", "don't open youtube", "abhi chrome nahi kholna": you're asking her NOT to do it
_DONT_EN = re.compile(r"^(?:(?:please|plz|pls|edith|hey)[\s,]+)*(?:don'?t|dont|do not|never)\s+(?:open|close|play|start|stop|"
                      r"turn|set|lock|delete|remove|send|shut|mute|unmute|change|increase|decrease|raise|lower|launch|run|"
                      r"search|remind|add|wake|take)\b", re.I)
_DONT_HI = re.compile(r"(?<!yaad )(?<!yad )\b(?:mat|nahi|nahin|nai)\s+(?:kholo|khol|kholna|kholiye|khol do|chalao|chalana|chala|chalaao|band|"
                      r"lagao|lagana|laga|badhao|badhana|ghatao|ghatana|karo|karna|kar|bajao|bajana|bhejo|bhejna|hatao|"
                      r"hatana|mitao|mitana|dikhao|uthana|jagana|dilana|dila|lena|lo)\b", re.I)


def _dont(raw):
    t = (raw or "").strip().lower()
    t = hindi.to_roman(t).lower() if hindi.has_devanagari(t) else t
    if not t or "?" in t or len(t.split()) > 8 or re.match(r"^(?:kyun|kyu|kya|kaise|why|how|what|when)\b", t):
        return None
    if _DONT_HI.search(t):
        return Command("note", "Theek hai, nahi karti.")
    if _DONT_EN.match(t):
        return Command("note", "Okay, I won't.")
    return None


_NOT_IN_A_NAME = {"mat", "nahi", "nahin", "nai", "kyun", "kyu", "kyon", "kya", "kaise", "bas", "batao", "bata", "hai",
                  "hain", "ho", "raha", "rahi", "tha", "thi", "aur", "ya", "ko", "se", "why", "how", "what", "not", "dont",
                  "don't", "never", "but", "then", "phir", "lekin", "hang", "slow", "kuch", "mujhe", "tum", "please"}


def _sane_target(cmd):
    """"open chrome mat" is not an app called "chrome mat"."""
    if cmd is None or cmd.kind not in ("app", "close", "folder"):
        return cmd
    words = (cmd.target or "").lower().replace("’", "'").split()
    if len(words) > 4 or _NOT_IN_A_NAME.intersection(words):
        return None
    return cmd


_QUOTES = "\"'“”‘’`«»"


def _unquote(raw):
    """A stray quote or bracket around the message ("18% gst on 2450 kitna hoga?\"") doesn't change what you asked."""
    t = (raw or "").strip()
    for _ in range(2):
        if len(t) >= 2 and t[0] in _QUOTES and t[-1] in _QUOTES:
            t = t[1:-1].strip()                        # the whole message in quotes
        if t and t[-1] in _QUOTES and sum(t.count(q) for q in _QUOTES) % 2:
            t = t[:-1].rstrip()                        # one quote left over at the end
        if t and t[0] in _QUOTES and sum(t.count(q) for q in _QUOTES) % 2:
            t = t[1:].lstrip()                         # or at the start
    return t


def _detect_plain(raw):
    """The ordinary command check (no memory, taught phrases or long-English handling)."""
    if not raw or len(raw) > 220 or "\n" in raw.strip():
        return None
    text = _clean(hindi.to_roman(raw))
    low = text.lower()
    if not low:
        return None

    fixed = re.sub(r"^(?:remeber|rember|rememeber|remembr|rememebr|remmember|rmember)\b", "remember", low)
    if fixed != low:
        text, low = "remember" + text[len(low) - len(fixed) + len("remember"):], fixed
    m = re.match(r"^remember(?: that)?\s+(?!(?:when|how|what|why|where|who|me|us|our|the time|that time|this|it)\b)(.{3,})$", low)
    if m:
        return Command("remember", text[len(text) - len(m.group(1)):])
    alarm = _alarm_command(_fix_spelling(_strip_fillers(_fix_spelling(low))))
    if alarm:
        return alarm
    helper = _helpers(raw, low)
    if helper:
        helper.extra.setdefault("said", raw)
        return helper
    casual = _casual(low)
    if casual.startswith("__media "):
        return Command("media", casual.split()[1])
    if casual in NOTES:
        return Command("note", NOTES[casual])
    if casual.startswith("__close"):
        target = re.sub(r"^(?:the|my)\s+", "", casual[len("__close "):]).strip()
        if not target or target in ("it", "this", "that", "app", "the app", "window", "this window"):
            return Command("note", "Which app should I close? Say something like “close chrome”.")
        if re.search(r"\b(all|everything|every|sab|saare|sare|sabhi)\b", target):
            return Command("note", NOTES["__note_close_all"])
        if target in ("edith", "yourself", "you"):
            return Command("note", "To quit me, click the ^ arrow near the clock, right-click my icon and choose Quit EDITH.")
        if re.search(r"\w\s+(?:is|are|was|were)\s+\w", target):       # "close friends are rare" is chat, not a command
            return None
        return Command("close", target)
    if casual != low:
        text = low = casual
        if not low:
            return None

    weather = _weather_command(low)
    if weather:
        return weather

    m = re.match(r"^(?:(?:set|start)\s+(?:a\s+)?)?timer\s+(?:for\s+)?(\d+(?:\.\d+)?)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?|[smh])\b", low)
    if m:
        return Command("timer", "", {"seconds": _seconds(m.group(1), m.group(2)), "label": "Timer"})
    m = re.match(r"^remind me (?:to\s+)?(.+?)\s+in\s+(\d+(?:\.\d+)?)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?)$", low) \
        or re.match(r"^remind me in\s+(\d+(?:\.\d+)?)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?)\s+(?:to\s+)?(.+)$", low)
    if m:
        g = m.groups()
        what, num, unit = (g[0], g[1], g[2]) if not g[0][0].isdigit() else (g[2], g[0], g[1])
        return Command("timer", "", {"seconds": _seconds(num, unit), "label": what.strip()})
    m = re.match(r"^remind me in\s+(\d+(?:\.\d+)?)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?)$", low)
    if m:
        return Command("timer", "", {"seconds": _seconds(m.group(1), m.group(2)), "label": "Reminder"})

    if re.match(r"^(?:take|capture|grab)\s+(?:a\s+)?(?:screen ?shot|screen capture)$", low) or low == "screenshot":
        return Command("screenshot")
    if re.match(r"^(?:lock|lock up)\s+(?:my\s+|the\s+)?(?:pc|computer|laptop|screen)$", low):
        return Command("lock")
    if re.match(r"^(?:mute|silence)(?:\s+(?:the\s+)?(?:volume|sound|audio))?$", low) or low in ("unmute", "unmute the sound"):
        return Command("volume", "mute")
    m = re.match(r"^(?:turn|make)?\s*(?:the\s+)?(?:volume|sound)\s+(up|down|louder|lower|higher|quieter)(?:\s+a bit)?$", low) \
        or re.match(r"^(?:turn|make)\s+(?:it|the volume|the sound)\s+(up|down|louder|quieter|lower)$", low) \
        or re.match(r"^(louder|quieter)$", low)
    if m:
        return Command("volume", "up" if m.group(1) in ("up", "louder", "higher") else "down")
    m = re.match(r"^(?:set\s+)?(?:the\s+)?volume\s+(?:to\s+)?(\d{1,3})\s*(?:%|percent)?$", low)
    if m:
        return Command("volume", "set", {"level": max(0, min(100, int(m.group(1))))})

    m = re.match(r"^(?:play|search(?: for)?|find|look up)\s+(.+?)\s+on\s+youtube$", low) or re.match(r"^youtube\s+(.+)$", low)
    if m and re.search(r"\b(kaise|kya|kyu|kyun|kyon|how|what|why|when|where|which|banaye|banate|banana|hota|hoti|hai|is|are|"
                       r"safe|better|worth|vs)\b", m.group(1)):
        m = None
    if m:
        return Command("url", "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(m.group(1)),
                       {"label": f"YouTube results for “{m.group(1)}”"})
    if re.match(r"^search\s+(?:engines?|results?|history|bars?|warrants?|part(?:y|ies))\b.*\s(?:is|are|was|were)\s+\w", low):
        return None                                       # "search engines are biased" is chat, not a search
    m = re.match(r"^(?:search|google|look up)\s+(?:for\s+)?(.+?)(?:\s+on\s+google)?$", low)
    if m and not re.search(r"\b(in|on|from)\s+" + BROWSER_SITES + r"\b", low):
        return Command("url", "https://www.google.com/search?q=" + urllib.parse.quote_plus(m.group(1)),
                       {"label": f"Google results for “{m.group(1)}”"})

    # multi-step browser jobs go to the Chrome agent
    simple = re.sub(r"^(?:open|go to|show)\s+(?:my\s+|the\s+)?", "", low)
    if simple not in SITES and re.match(r"^(?:in chrome|using chrome|browser)[,:]?\s+.+", low) or simple not in SITES and (
            re.match(r"^(?:open|find|show|go to|check|get|look for|search|read)\b", low)
            and re.search(r"\b" + BROWSER_SITES + r"\b", low)
            and len(low.split()) >= 4):
        return Command("browser", text)

    m = re.match(r"^(?:open|launch|start|run|show me|show)\s+(?:the\s+|my\s+)?(.+)$", low)
    if m:
        target = m.group(1).strip()
        target = re.sub(r"\s+(?:app|application|website|site|page|folder)$", "", target)
        if target in SITES:
            return Command("url", SITES[target], {"label": SITE_LABELS.get(target, target.title())})
        if re.match(r"^[\w-]+(\.[\w-]+)+(/\S*)?$", target):
            return Command("url", "https://" + target if not target.startswith("http") else target, {"label": target})
        if target in FOLDERS:
            return Command("folder", FOLDERS[target], {"label": target.title()})
        if target in BUILTIN_APPS or (target in APP_ALIASES and target != "code") or target in APP_ALIASES.values():
            return Command("app", target)
        if len(target.split()) <= 4 and not re.search(r"\b(the|a|an|is|are|what|how|why|source|minded|questions?|up to|this|that|it|"
                                                      r"code|program|script|function|tests?|me|again|away|out|apps|anything|"
                                                      r"something|everything|stuff|things|examples?|meaning|means|ended|book|"
                                                      r"ideas|tips|definition|kaise|kya|kyu|kyun|hai|hota|hoti|karna|karte)\b", target):
            return Command("app", target)
    return None


_WEATHER_START = re.compile(r"^(?:what'?s|what is|how'?s|how is|hows|tell me|show me|check|get|give me|weather|temperature|"
                            r"forecast|will it|is it|is there|any chance|do i need)\b")
_WEATHER_WORDS = re.compile(r"\b(weather|temperature|forecast|rain|raining|umbrella|hot outside|cold outside|sunny)\b")
_NOT_WEATHER = re.compile(r"\b(explain|why|how does|how do|code|app|program|python|javascript|write|make|create|build|api|"
                          r"project|essay|poem|story|climate change|climate|in general|generally|usually|typically|idiom|meaning|means|phrase|"
                          r"mars|moon|venus|jupiter|saturn|planet|space|vigyan)\b")


def site_in(text):
    """The best-known website named in a sentence, as (label, url), e.g. Google Classroom."""
    low = text.lower()
    for key in sorted(SITES, key=len, reverse=True):
        if re.search(r"\b" + re.escape(key) + r"\b", low) and key not in ("x", "google", "maps", "meet", "drive"):
            return SITE_LABELS.get(key, key.title()), SITES[key]
    return None


def _weather_command(low):
    if len(low.split()) > 12 or not _WEATHER_START.match(low) or not _WEATHER_WORDS.search(low) or _NOT_WEATHER.search(low):
        return None
    if re.search(r"\b(rain|raining|umbrella)\b", low) and re.match(r"^(will|is|is there|any chance|do i need)", low):
        when = "rain" if "tomorrow" in low else "now"
    else:
        when = "tomorrow" if ("tomorrow" in low or "forecast" in low) else "now"
    m = re.search(r"\b(?:in|at|for)\s+([a-z][a-z .,'-]{1,40}?)(?:\s+(?:today|tomorrow|now|right now|outside|this week))?$", low)
    city = m.group(1).strip(" ,.") if m else ""
    if city in ("today", "tomorrow", "now", "outside", "here", "my city", "my area"):
        city = ""
    return Command("weather", city.title(), {"when": when})


# ----------------------------------------------------------------------------- doing commands

def _dry(what):
    LAST_DRY.append(what)
    del LAST_DRY[:-20]


def _open(target):
    if DRY_RUN:
        _dry(("open", target))
        return
    os.startfile(target)  # type: ignore[attr-defined]


_app_index = {"built": 0.0, "lnk": {}, "uwp": {}}
_index_lock = threading.Lock()


def _build_app_index():
    """Find installed apps from the Start menu (shortcuts) and Store apps (via PowerShell)."""
    lnk = {}
    roots = [Path(os.environ.get("ProgramData", r"C:\ProgramData")) / r"Microsoft\Windows\Start Menu\Programs",
             Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs"]
    for root in roots:
        if root.exists():
            for p in root.rglob("*.lnk"):
                name = p.stem.lower()
                if not re.search(r"uninstall|readme|help|documentation|website", name):
                    lnk.setdefault(name, str(p))
    uwp = {}
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "Get-StartApps | ForEach-Object { $_.Name + '|' + $_.AppID }"],
                             capture_output=True, text=True, timeout=20, creationflags=0x08000000)
        for line in out.stdout.splitlines():
            if "|" in line:
                name, app_id = line.rsplit("|", 1)
                uwp.setdefault(name.strip().lower(), app_id.strip())
    except Exception:
        pass
    with _index_lock:
        _app_index.update(built=time.time(), lnk=lnk, uwp=uwp)
    print(f"App list: {len(lnk)} Start menu shortcuts, {len(uwp)} Store apps", flush=True)


def warm_up():
    alarms.start(_alarm_fire)
    planner.start_watch(_timer_fire)
    pcinfo.start_monitor(_timer_fire)
    if WINDOWS and not DRY_RUN:
        threading.Thread(target=_build_app_index, daemon=True).start()


_GENERIC = {"microsoft", "google", "windows", "app", "application", "program", "the", "my"}


def _words(name):
    return re.findall(r"[a-z0-9+#]+", name.lower())


def _core(name):
    """The words that identify an app: "microsoft word" -> ["word"]."""
    words = _words(name)
    return [w for w in words if w not in _GENERIC] or words


def _find_app(name):
    """Match what was said to an installed app: exact name, then the same words inside a longer
    Start menu name ("chrome" -> "Google Chrome"), then small spelling slips ("spotfy")."""
    if time.time() - _app_index["built"] > 600:
        _build_app_index()
    with _index_lock:
        pools = [("lnk", dict(_app_index["lnk"])), ("uwp", dict(_app_index["uwp"]))]
    wanted = ([APP_ALIASES[name]] if name in APP_ALIASES else []) + [name]
    for w in wanted:
        for kind, pool in pools:
            if w in pool:
                return kind, pool[w], w
    for w in wanted:
        q = _core(w)
        hits = []
        for rank, (kind, pool) in enumerate(pools):
            for n in pool:
                words = _core(n)
                if all(x in words for x in q):
                    # prefer names that start with what was said, then shorter names, then Start menu shortcuts
                    hits.append((words[:len(q)] != q, len(n), rank, n, kind))
        if hits:
            _, _, _, n, kind = min(hits)
            return kind, dict(pools)[kind][n], n
    # spelling slips: every word said must closely match a word of the app's name
    q = _core(name)
    best = None
    for rank, (kind, pool) in enumerate(pools):
        for n in pool:
            words = _core(n)
            scores = []
            for x in q:
                close = difflib.get_close_matches(x, words, n=1, cutoff=0.8)
                if not close or len(x) < 4:
                    break
                scores.append(difflib.SequenceMatcher(None, x, close[0]).ratio())
            else:
                cand = (-sum(scores) / len(scores), len(n), rank, n, kind)
                best = min(best, cand) if best else cand
    if best:
        return best[4], dict(pools)[best[4]][best[3]], best[3]
    return None


def _allow_foreground():
    """Let the app we start come to the front instead of opening behind EDITH's window."""
    try:
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY
    except Exception:
        pass


def _launch(kind, target):
    _allow_foreground()
    if kind == "lnk":
        os.startfile(target)  # type: ignore[attr-defined]
    elif kind == "uwp":
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{target}"])
    elif kind == "exe" and target.endswith(".exe"):
        os.startfile(target)  # type: ignore[attr-defined]  # Windows finds it through App Paths
    else:
        subprocess.Popen(["cmd", "/c", "start", "", target], creationflags=0x08000000)


def _press(vk, times=1):
    import ctypes
    for _ in range(times):
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
        time.sleep(0.01)


def _speak_later(text):
    try:
        from . import voice
        voice.manager.say(text, interrupt=True)
    except Exception:
        pass


def _alarm_fire(item, late=0):
    label, kind = item["label"], item["kind"]
    if kind == "alarm":
        clock = time.strftime("%I:%M %p", time.localtime(item["due"])).lstrip("0").lower()
        text = f"It's {clock}. Time to get up!" if label == "Alarm" else f"It's {clock}. Alarm: {label}."
    elif kind == "reminder":
        text = f"Reminder: {label}." if label not in ("Reminder", "Timer") else "Here's your reminder."
    else:
        text = f"Time's up! {label}." if label != "Timer" else "Time's up! Your timer just finished."
    if late > 120:
        text += " Sorry I'm late, the laptop was asleep or I wasn't running."
    try:
        sound = tones.sound_for("alarm" if kind == "alarm" else "reminder")
    except Exception as e:
        print("ringtone:", e, flush=True)
        sound = None
    if not sound or late > 120:
        _timer_fire(text)
        return
    storage.log_activity("system", text)
    try:
        from . import desktop
        desktop.notify("EDITH", text)
    except Exception:
        pass
    info = {"id": item["id"], "label": label, "kind": kind, "text": text, "snooze": kind == "alarm"}
    if kind == "alarm":
        bus.publish("ringing", alarm_id=item["id"], label=label, text=text, snooze=True)   # the window shows Stop and Snooze
    else:
        bus.publish("timer", text=text)

    def done(reason):
        ring = info
        bus.publish("ring_end", id=item["id"])
        if ring.get("snoozed"):
            _speak_later(f"Okay, snoozing for {ring['snoozed']} minutes.")
        else:
            _speak_later(text)                  # then say what it was for
        if reason == "timeout":
            storage.log_activity("system", f"The alarm rang for a minute and nobody stopped it: {label}.")

    tones.player.play(sound, loop=kind == "alarm", max_seconds=tones.ALARM_MAX_SECONDS if kind == "alarm" else 10,
                      info=info, on_end=done)


def stop_ringing():
    info = tones.stop()
    return info


def snooze_ringing(minutes=5):
    """Ring again in a few minutes. Returns the new item, or None if nothing was ringing."""
    info = tones.ringing()
    if not info or info.get("kind") not in ("alarm", "reminder", "timer"):
        return None
    minutes = max(1, min(int(minutes or 5), 60))
    label = info.get("label") or "Alarm"
    item = alarms.add(time.time() + minutes * 60, label, "alarm" if info["kind"] == "alarm" else "reminder")
    info["snoozed"] = minutes
    tones.stop()
    storage.log_activity("action", f"Snoozed {label} for {minutes} minutes.")
    return item


def _timer_fire(text):
    bus.publish("timer", text=text)
    storage.log_activity("system", text)
    _speak_later(text)
    try:
        from . import desktop
        desktop.notify("EDITH", text)
    except Exception:
        pass


_NEVER_CLOSE = {"explorer", "dwm", "csrss", "winlogon", "lsass", "services", "svchost", "taskmgr", "searchhost",
                "startmenuexperiencehost", "shellexperiencehost", "textinputhost", "systemsettings_backup"}


_SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Windows.UI.Core.CoreWindow",
                  "NotifyIconOverflowWindow", "TopLevelWindowForOverflowXamlIsland"}


def _list_windows():
    """Visible top-level windows on Windows: [{"hwnd", "title", "exe", "pid"}]."""
    import ctypes
    from ctypes import wintypes
    import psutil
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):  # skip hidden and owned windows
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if not length:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        if cls.value in _SHELL_CLASSES:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            exe = psutil.Process(pid.value).name()
        except Exception:
            exe = ""
        found.append({"hwnd": hwnd, "title": buf.value, "exe": exe, "pid": pid.value})
        return True

    user32.EnumWindows(each, 0)
    return found


def _match_windows(name, windows, own_pid=None):
    """Which open windows belong to the app the user named ("chrome" -> every chrome.exe window)."""
    own_pid = own_pid or os.getpid()
    full = APP_ALIASES.get(name, name)
    exe_hint = (APP_EXES.get(full) or "").lower().replace(".exe", "")
    q = _core(full)
    by_exe, by_title = [], []
    for w in windows:
        stem = (w.get("exe") or "").lower().replace(".exe", "")
        if w.get("pid") == own_pid or stem in _NEVER_CLOSE and stem not in q:
            continue
        if stem in ("python", "pythonw") and "edith" in w.get("title", "").lower():
            continue
        if w.get("title") in ("Program Manager", "Start", "Search") or w.get("cls") in _SHELL_CLASSES:
            continue
        if stem and (stem == exe_hint or stem in q or stem == "".join(q) or (len(q) == 1 and stem.startswith(q[0]))):
            by_exe.append(w)
        elif q and all(x in _words(w.get("title", "")) for x in q):
            by_title.append(w)
    return by_exe or by_title


def _close_app(name):
    label = APP_ALIASES.get(name, name).title()
    if DRY_RUN:
        _dry(("close", name))
        return Result(f"Closing {label}.")
    hits = _match_windows(name, _list_windows())
    if not hits:
        return Result(f"{label} doesn't seem to be open.", ok=False)
    import ctypes
    for w in hits:
        ctypes.windll.user32.PostMessageW(w["hwnd"], 0x0010, 0, 0)  # WM_CLOSE: same as clicking the X
    storage.log_activity("action", f"Closed {label}.")
    n = len(hits)
    return Result(f"Closing {label}{f' ({n} windows)' if n > 1 else ''}. If anything isn't saved, it'll ask you first.")


def _say(en, hi, said):
    return smart.say(en, hi, said)


def _todo(cmd, said):
    op = cmd.target
    if op == "add":
        try:
            item, new = planner.add_todo(cmd.extra["text"])
        except ValueError as e:
            return Result(str(e), ok=False)
        n = len(planner.open_todos())
        if not new:
            return Result(_say(f"“{item['text']}” is already on your list.", f"“{item['text']}” pehle se list mein hai.", said))
        storage.log_activity("action", f"Added “{item['text'][:60]}” to your to-do list.")
        return Result(_say(f"Added “{item['text']}” to your list. That's {n} thing{'s' if n != 1 else ''} to do.",
                           f"List mein “{item['text']}” daal diya. Ab {n} kaam hain.", said))
    if op == "list":
        return Result(planner.todo_list_text(said))
    if op == "clear_done":
        n = planner.clear_done()
        if not n:
            return Result(_say("There's nothing ticked off to clear. To delete everything, say “delete everything from my list”.",
                               "Koi bhi kaam tick nahi hua hai. Sab hatana hai toh bolo “puri list delete karo”.", said))
        return Result(_say(f"Cleared {n} finished item{'s' if n != 1 else ''}.", f"{n} khatam hue kaam hata diye.", said))
    if op == "clear_all":
        n = planner.clear_all()
        return Result(_say(f"Deleted all {n} item{'s' if n != 1 else ''} from your list.", f"Puri list saaf: {n} kaam hata diye.", said)
                      if n else _say("Your list is already empty.", "List pehle se khaali hai.", said))
    hits = planner.find_todos(cmd.extra.get("text", ""))
    if not hits:
        return Result(_say(f"I couldn't find “{cmd.extra.get('text', '')}” on your list. Say “show my list” to see it.",
                           f"List mein “{cmd.extra.get('text', '')}” nahi mila. “meri list dikhao” bolo.", said), ok=False)
    if len(hits) > 1:
        opened = planner.open_todos()
        lines = [f"{opened.index(t) + 1}. {t['text']}" for t in hits[:6] if t in opened]
        return Result(_say("Which one?\n", "Kaunsa wala?\n", said) + "\n".join(lines) +
                      _say("\n\nSay “mark 2 as done” with its number.", "\n\nNumber ke saath bolo, jaise “2 done”.", said), ok=False)
    item = hits[0]
    if op == "remove":
        planner.remove_todo(item["id"])
        storage.log_activity("action", f"Removed “{item['text'][:60]}” from your to-do list.")
        return Result(_say(f"Removed “{item['text']}” from your list.", f"“{item['text']}” list se hata diya.", said))
    planner.set_done(item["id"], True)
    left = len(planner.open_todos())
    storage.log_activity("action", f"Ticked off “{item['text'][:60]}”.")
    cheer = random.choice(["Nice!", "Done and dusted.", "Look at you go.", "One less thing."])
    if left:
        return Result(_say(f"{cheer} Ticked off “{item['text']}”. {left} left.", f"Badhiya! “{item['text']}” ho gaya. {left} baaki hain.", said))
    return Result(_say(f"{cheer} Ticked off “{item['text']}”. That was the last one, your list is clear!",
                       f"Shabaash! “{item['text']}” bhi ho gaya. List poori khaali!", said))


def _study(cmd, said):
    op = cmd.target
    if op == "start":
        try:
            cur = planner.start_study(cmd.extra.get("minutes"), cmd.extra.get("topic", ""))
        except ValueError as e:
            return Result(str(e), ok=False)
        span = planner.mins_text(cur["minutes"])
        topic = cur.get("topic") or ""
        storage.log_activity("action", f"Started a {span} study session{' (' + topic + ')' if topic else ''}.")
        return Result(_say(f"Study session started: {span}{' of ' + topic if topic else ''}. I'll tell you when it's break time. "
                           "Phone away, you've got this.",
                           f"{span} ka {topic + ' ' if topic else ''}padhai session shuru! Break ka time hote hi bata dungi. "
                           "Phone side mein rakho.", said))
    if op == "stop":
        cur = planner.current_session()
        studied = planner.stop_study()
        if studied is None:
            return Result(_say("No study session is running. Say “start study session” to begin one.",
                               "Abhi koi padhai session nahi chal raha. “padhai mode on” bolo.", said), ok=False)
        today = planner.study_stats()["today"]
        if cur and cur["phase"] == "break":
            return Result(_say("Break ended. Good work today.", "Break khatam. Aaj achha kaam kiya.", said))
        storage.log_activity("action", f"Ended a study session ({studied} min).")
        return Result(_say(f"Session stopped. You studied {planner.mins_text(studied)}, and {planner.mins_text(today)} today in total.",
                           f"Session band. Is baar {planner.mins_text(studied)} padhai hui, aaj kul {planner.mins_text(today)}.", said))
    if op == "break":
        r = planner.take_break()
        if not r:
            return Result(_say("You're not in a study session right now.", "Abhi koi padhai session nahi chal raha.", said), ok=False)
        studied, brk = r
        return Result(_say(f"Break time: {brk} minutes. You studied {planner.mins_text(studied)} in that session.",
                           f"Break time: {brk} minute. Is session mein {planner.mins_text(studied)} padhai hui.", said))
    if op == "left":
        cur = planner.current_session()
        if cur:
            left = max(0, cur["end"] - time.time())
            span = f"{int(left // 60)} min {int(left % 60)} sec" if left < 600 else planner.mins_text(round(left / 60))
            what = "break" if cur["phase"] == "break" else "study session"
            return Result(_say(f"{span} left in your {what}.", f"{what.replace('study session', 'padhai session')} mein {span} baaki hain.", said))
        items = alarms.active()
        if items:
            i = items[0]
            return Result(_say(f"Your next {i['kind']} is {alarms.describe(i)}.", f"Agla {i['kind']} {alarms.describe(i)} hai.", said))
        return Result(_say("Nothing's running right now: no study session or timer.", "Abhi kuch nahi chal raha, na session na timer.", said))
    return Result(planner.study_stats_text(said, cmd.extra.get("when", "today")))


def _nice(options):
    return random.choice(options)


def execute(cmd, mode="auto", settings=None):
    try:
        return _execute(cmd, mode, settings or storage.load_settings())
    except Exception as e:  # an action should never crash EDITH
        return Result(f"I tried, but that didn't work: {e}", ok=False)


def _execute(cmd, mode, settings):
    k = cmd.kind
    if k == "url":
        if DRY_RUN:
            _dry(("url", cmd.target))
        else:
            webbrowser.open(cmd.target)
        storage.log_activity("action", f"Opened {cmd.extra.get('label', cmd.target)}.")
        return Result(_nice([f"Opening {cmd.extra.get('label')}.", f"On it, opening {cmd.extra.get('label')}."]))
    if k == "folder":
        path = Path.home() / cmd.target
        if not DRY_RUN:
            try:
                from ctypes import windll, create_unicode_buffer  # resolve moved folders (e.g. OneDrive)
                ids = {"Documents": 5, "Pictures": 39, "Music": 13, "Videos": 14, "Desktop": 16}
                if cmd.target in ids:
                    buf = create_unicode_buffer(260)
                    if windll.shell32.SHGetFolderPathW(None, ids[cmd.target], None, 0, buf) == 0:
                        path = Path(buf.value)
            except Exception:
                pass
        _open(str(path))
        storage.log_activity("action", f"Opened your {cmd.extra['label']} folder.")
        return Result(f"Opening your {cmd.extra['label']} folder.")
    if k == "app":
        name = cmd.target.lower()
        if name not in BUILTIN_APPS and " ".join(_core(name)) in BUILTIN_APPS:  # "microsoft paint" -> paint
            name = " ".join(_core(name))
        if name in BUILTIN_APPS:
            target = BUILTIN_APPS[name]
            if DRY_RUN:
                _dry(("app", target))
            else:
                _launch("cmd", target)
            storage.log_activity("action", f"Opened {cmd.target}.")
            return Result(_nice([f"Opening {cmd.target}.", f"{cmd.target.title()}, coming right up."]))
        if DRY_RUN:
            _dry(("app-search", name))
            return Result(f"Opening {cmd.target}.")
        found = _find_app(name)
        if not found:
            full = APP_ALIASES.get(name, name)
            exe = APP_EXES.get(full)
            if exe:
                try:
                    _launch("exe", exe)
                    storage.log_activity("action", f"Opened {full.title()}.")
                    return Result(f"Opening {full.title()}.")
                except OSError:
                    pass
            storage.log_activity("action", f"Couldn't find an app called {cmd.target}.")
            return Result(f"I couldn't find an app called “{cmd.target}” on this laptop. "
                          "Try the exact name from your Start menu, like “open Google Chrome”.", ok=False)
        kind, target, label = found
        _launch(kind, target)
        storage.log_activity("action", f"Opened {label.title()}.")
        return Result(f"Opening {label.title()}.")
    if k == "volume":
        if DRY_RUN:
            _dry(("volume", cmd.target, cmd.extra.get("level")))
        elif cmd.target == "mute":
            _press(0xAD)
        elif cmd.target == "up":
            _press(0xAF, 5)
        elif cmd.target == "down":
            _press(0xAE, 5)
        else:
            _press(0xAE, 50)
            _press(0xAF, round(cmd.extra["level"] / 2))
        return Result({"mute": "Sound muted (say it again to unmute).", "up": "Turning it up.",
                       "down": "Turning it down."}.get(cmd.target, f"Volume set to about {cmd.extra.get('level')}%."))
    if k == "screenshot":
        folder = Path.home() / "Pictures" / "EDITH Screenshots"
        name = time.strftime("Screenshot %Y-%m-%d %H-%M-%S.png")
        if DRY_RUN:
            _dry(("screenshot", str(folder / name)))
        else:
            from PIL import ImageGrab
            folder.mkdir(parents=True, exist_ok=True)
            ImageGrab.grab(all_screens=True).save(folder / name)
        storage.log_activity("action", "Saved a screenshot to Pictures\\EDITH Screenshots.")
        return Result("Got it. Screenshot saved in Pictures, in the EDITH Screenshots folder.")
    if k == "lock":
        if DRY_RUN:
            _dry(("lock",))
        else:
            import ctypes
            ctypes.windll.user32.LockWorkStation()
        return Result("Locking your PC. See you in a bit.")
    if k == "timer":
        secs, label = cmd.extra["seconds"], cmd.extra["label"]
        if secs < 1 or secs > 24 * 3600:
            return Result("I can set timers from 1 second up to 24 hours.", ok=False)
        alarms.add(time.time() + secs, label, "timer" if label == "Timer" else "reminder")
        mins = secs / 60
        span = f"{secs} seconds" if secs < 90 else (f"{mins:g} minutes" if mins < 90 else f"{mins / 60:g} hours")
        storage.log_activity("action", f"Set a {span} {'reminder: ' + label if label != 'Timer' else 'timer'}.")
        if label != "Timer":
            return Result(f"Okay, I'll remind you to {label} in {span}.")
        return Result(_nice([f"Timer set for {span}. I'll shout when it's done.", f"{span.capitalize()}, starting now."]))
    if k == "weather":
        from . import weather
        try:
            text = weather.answer(cmd.target, cmd.extra.get("when", "now"), settings)
        except weather.WeatherError as e:
            return Result(str(e), ok=False)
        storage.log_activity("action", f"Checked the weather{' for ' + cmd.target if cmd.target else ''}.")
        return Result(text)
    if k == "note":
        return Result(cmd.target, ok=False)
    if k == "alarm":
        due, label, kind = cmd.extra["due"], cmd.extra["label"], cmd.extra["kind"]
        repeat, every = cmd.extra.get("repeat", 0), cmd.extra.get("every", "")
        try:
            item = alarms.add(due, label, kind, repeat=repeat, every=every)
        except ValueError as e:
            return Result(str(e), ok=False)
        if repeat:
            first = alarms.describe(dict(item, repeat=0))
            storage.log_activity("action", f"Set a repeating {kind} ({every}): {label}.")
            what = f"to {label} " if label not in ("Reminder", "Alarm") else ""
            if kind == "reminder":
                return Result(f"Okay, I'll remind you {what}{every}. The first one is {first}. "
                              "Say “stop reminding me to …” or cancel it in Tasks when you're done.")
            return Result(f"Alarm set {every}, starting {first}{f' ({label})' if label != 'Alarm' else ''}. "
                          "Keep me running and the laptop awake, and I'll ring right on time.")
        when = alarms.when_text(due)
        storage.log_activity("action", f"Set {'an alarm' if kind == 'alarm' else 'a reminder'} for {when}.")
        if kind == "reminder":
            return Result(f"Okay, I'll remind you {('to ' + label + ' ') if label != 'Reminder' else ''}at {when}.")
        extra = f" ({label})" if label != "Alarm" else ""
        return Result(_nice([f"Alarm set for {when}{extra}.", f"Done. I'll wake you at {when}{extra}."]) +
                      " Keep me running and the laptop awake, and I'll ring right on time.")
    if k == "alarm_list":
        items = alarms.active()
        if not items:
            return Result("You don't have any timers, alarms or reminders right now.")
        lines = [f"{i['kind'].capitalize()}{': ' + i['label'] if i['label'] not in ('Timer', 'Alarm', 'Reminder') else ''}"
                 f", {alarms.describe(i)}" for i in items[:8]]
        more = f" And {len(items) - 8} more." if len(items) > 8 else ""
        return Result("Here's what's coming up:\n" + "\n".join("• " + l for l in lines) + more)
    if k == "alarm_cancel":
        gone = alarms.cancel(cmd.extra["label"]) if cmd.extra.get("label") else []
        if not gone:
            gone = alarms.cancel(cmd.target)
        if not gone:
            return Result("There's nothing like that to cancel.", ok=False)
        storage.log_activity("action", f"Cancelled {len(gone)} timer{'s' if len(gone) > 1 else ''} or alarm{'s' if len(gone) > 1 else ''}.")
        if len(gone) == 1:
            i = gone[0]
            what = i["kind"] + (f" ({i['label']})" if i["label"] not in ("Timer", "Alarm", "Reminder") else "")
            return Result(f"Cancelled your {what}, {alarms.describe(i)}.")
        return Result(f"Cancelled {len(gone)} timers and alarms.")
    if k == "close":
        return _close_app(cmd.target)
    if k == "media":
        vk = {"pause": 0xB3, "play": 0xB3, "next": 0xB0, "previous": 0xB1}[cmd.target]   # play/pause, next, previous keys
        if DRY_RUN:
            _dry(("media", cmd.target))
        else:
            _press(vk)
        return Result({"pause": "Paused.", "play": "Playing.", "next": "Next one.", "previous": "Going back one."}[cmd.target])
    if k == "hardware":
        from . import hardware
        return hardware.execute(cmd, settings)
    said = cmd.extra.get("said", "")
    if k == "ring":
        if cmd.target == "snooze":
            item = snooze_ringing(cmd.extra.get("minutes", 5))
            if not item:
                return Result("Nothing is ringing.", ok=False)
            return Result(f"Snoozed. I'll ring again {alarms.describe(item)}.")
        return Result("Alarm stopped." if stop_ringing() else "Nothing is ringing.")
    if k == "instant":
        return Result(cmd.extra["text"])
    if k == "battery":
        return Result(pcinfo.battery_text(said))
    if k == "status":
        return Result(pcinfo.status_report(said, settings))
    if k == "brightness":
        ok, text = pcinfo.brightness(cmd, said)
        return Result(text, ok=ok)
    if k == "todo":
        return _todo(cmd, said)
    if k == "study":
        return _study(cmd, said)
    if k == "briefing":
        if cmd.target == "night":
            return Result(planner.good_night(said, settings))
        return Result(planner.briefing(said, settings))
    if k == "find_files":
        ok, text = finder.find_text(cmd.target, said)
        return Result(text, ok=ok)
    if k == "file_result":
        ok, text = finder.open_result(cmd.extra["index"], cmd.extra["op"], said)
        return Result(text, ok=ok)
    if k == "remember":
        if not cmd.target.strip():
            return Result("What should I remember? Tell me something first, or say it like “remember that my lab is on Thursday”.")
        status = storage.remember(cmd.target)
        if status == "known":
            return Result("I already remember that.")
        storage.log_activity("action", "Saved something new to memory." if status == "added" else "Updated something in memory.")
        if status == "updated":
            return Result("Updated. I've replaced the old version with this.")
        return Result(_nice(["Noted. I won't forget that.", "Got it, saved to my memory."]))
    if k == "forget":
        name = learning.forget(cmd.target) if cmd.target != "that" else None
        if name:
            storage.log_activity("action", f"Forgot the phrase “{name}”.")
            return Result(f"Forgotten. “{name}” is just normal words again.")
        gone, close = storage.forget_fact(cmd.target)
        if gone:
            storage.log_activity("action", "Forgot something from memory.")
            return Result(f"Done, I've forgotten: {gone[0]}")
        if close:
            lines = "\n".join(f"- {f}" for f in close[:5])
            return Result(f"A few things match that. Which one should I forget?\n\n{lines}\n\nSay a bit more of it, "
                          "like “forget my lab timing”.")
        if cmd.target == "that":
            return Result("Okay, never mind.")
        return Result("I don't have anything like that in my memory. Say “what do you remember” to see the list.")
    if k == "memory":
        if cmd.target == "phrases":
            items = learning.phrases()
            if not items:
                return Result("You haven't taught me any phrases yet. Try: “when I say ‘gaana rok de’, pause music”.")
            lines = "\n".join(f"- “{p['say']}” → {p['means']}" for p in items[-30:])
            return Result(f"Phrases you've taught me:\n\n{lines}\n\nSay “forget …” with a phrase to remove it.")
        facts = storage.memory_facts(settings)
        taught = len(learning.phrases())
        extra = f"\n\nI've also learned {taught} of your phrases (say “show learned phrases”)." if taught else ""
        if not facts:
            return Result("I don't remember anything about you yet. Tell me something, then say “remember this”." + extra)
        lines = "\n".join(f"{i}. {f}" for i, f in enumerate(facts, 1))
        return Result(f"Here's what I remember about you:\n\n{lines}\n\nTo remove one, say “forget …”, or edit the list in Memory.{extra}")
    if k == "learn":
        if cmd.target in ("yes", "no"):
            got = learning.settle_offer(cmd.target)
            if got:
                storage.log_activity("action", f"Learned that “{got[0]}” means “{got[1]}”.")
                return Result(f"Learned! Next time “{got[0]}” works straight away.")
            return Result("Okay, I won't remember that one." if cmd.target == "no" else "Okay.")
        say, means = cmd.extra.get("say", ""), cmd.extra.get("means", "")
        target = detect(means, _depth=1)
        if not target:                                    # Hinglish order: "study session start (karna)"
            for tail in (" karo", " kar do"):
                target = detect(means + tail, _depth=1)
                if target:
                    means += tail
                    break
        if target and target.kind in learning.LEARNABLE:
            key, _ = learning.add(say, means)
            storage.log_activity("action", f"Learned that “{key}” means “{means}”.")
            return Result(f"Learned! Now “{key}” means “{means}”. Say “forget {key}” to undo it.")
        if target:
            return Result("I can't tie a phrase to that one, because it changes each time (like a timer's length or what "
                          "to remind you about). I can learn phrases for opening apps and sites, music, volume, "
                          "brightness, closing apps, locking, screenshots, battery, briefing and study sessions.")
        storage.remember(f"When I say “{say}”, I mean {means}")
        storage.log_activity("action", "Saved a word meaning to memory.")
        return Result(f"Got it. I'll remember that “{say}” means {means}.")
    if k == "browser":
        if not settings.get("chrome_tasks", True):
            site = site_in(cmd.target)
            if site:
                _execute(Command("url", site[1], {"label": site[0]}), mode, settings)
                return Result(f"Chrome tasks are switched off, so I just opened {site[0]} for you. "
                              "Turn them on in Voice & control if you want me to click through it.")
            return Result("Chrome tasks are switched off. Turn on “Let EDITH do tasks in Chrome” in "
                          "Voice & control if you want me to do this.", ok=False)
        from . import agent
        task = agent.start(cmd.target, mode=mode)
        return Result("On it. I'm working on that in my Chrome window. You can watch each step in Tasks, "
                      "and I'll ask before I submit, send or delete anything.", task_id=task["id"])
    return Result("I don't know how to do that yet.", ok=False)
