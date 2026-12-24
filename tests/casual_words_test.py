"""Everyday English, Hinglish and misspelled commands should trigger the right action; normal questions must not."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import itertools, sys
sys.path.insert(0, _ROOT)
from edith_core import actions as a

cases = {}
def add(kind, target, *phrases):
    for p in phrases:
        cases[p] = (kind, target)

# ---- opening apps: every mix of filler, verb spelling and app spelling
fill_start = ["", "pls ", "plz ", "please ", "can u ", "can you ", "hey edith ", "edith ", "bro ", "yaar ", "zara ", "i want to "]
fill_end = ["", " bro", " pls", " yaar", " please", " for me", " now", " jaldi", "?", " !"]
verbs = ["open", "opn", "opne", "oepn", "launch", "lauch", "start", "run"]
apps = {"chrome": ["chrome", "crome", "chorme", "chrom", "krome", "google chrome"], "notepad": ["notepad", "notpad", "note pad"],
        "calculator": ["calculator", "calci", "calculater", "calc"], "whatsapp": ["whatsapp", "watsapp", "whatsap", "whats app"],
        "spotify": ["spotify", "spotfy", "spotyfy"], "vs code": ["vs code", "vscode"], "settings": ["settings", "setings", "seetings"]}
for (want, spellings), v, fs, fe in itertools.product(apps.items(), verbs, fill_start[:6], fill_end[:5]):
    for sp in spellings:
        add("app_or_url", want, f"{fs}{v} {sp}{fe}")
hing = ["kholo", "kolo", "khlo", "khol do", "kholdo", "chalao", "chalu karo", "open karo", "open kar do", "on karo", "start karo"]
for (want, spellings), h, fs in itertools.product(apps.items(), hing, ["", "zara ", "bhai ", "pls "]):
    for sp in spellings[:3]:
        add("app_or_url", want, f"{fs}{sp} {h}", f"{fs}{sp} ko {h}", f"{fs}{sp} {h} yaar")
add("app_or_url", "youtube", "youtube kholo", "yt kholo", "you tube kholo", "youtub kholo", "open yt", "opne youtube", "utube kholo")
add("folder", "Downloads", "downloads kholo", "open my downlods", "dowloads folder kholo", "open download folder", "downloads open karo")
add("app", "files", "show me my files", "open my files", "files kholo", "file manager kholo")
add("app", "wifi settings", "open wifi settings", "wifi settings kholo")
add("app", "bluetooth", "open bluetooth", "bluetooth kholo", "open blutooth")
add("app", "chrome", "chrome open", "bring up chrome", "fire up chrome", "pull up chrome")

# ---- volume
for p in ["volume up", "volum up", "vol up", "voulme up", "increase volume", "increse the volume", "incrase volume",
          "turn up the volume", "turn up the volum", "louder", "make it louder", "lauder", "too quiet", "its too low",
          "i cant hear", "i can't hear anything", "awaaz badhao", "awaj badao", "awaz badhao", "aawaz badha do", "volume badhao",
          "volume tez karo", "sound badhao", "awaaz thoda badhao", "awaj thodi badhao", "volume up karo", "volume higher",
          "boost the sound", "pump up the volume", "raise volume a bit"]:
    add("volume", "up", p)
for p in ["volume down", "volum down", "vol down", "decrease volume", "decrese volume", "lower the volume", "reduce volume",
          "reduse the sound", "turn down the volume", "turn down the sound", "too loud", "its too loud", "it's too loud",
          "quieter", "make it quieter", "awaaz kam karo", "awaj kam karo", "awaz km kro", "volume kam karo", "awaaz dheere karo",
          "sound kam kar do", "volume down karo", "awaaz thoda kam karo", "volume lower", "lower it"]:
    add("volume", "down", p)
for p in ["mute", "mut", "mute karo", "mute kar do", "chup", "chup karo", "awaaz band karo", "awaj band karo", "sound off",
          "silence", "silent mode", "mute the sound", "mute it", "unmute", "sound on", "unmute it", "volume band karo"]:
    add("volume", "mute", p)
for p in ["volume 40", "set volume 40", "volume to 40", "volume 40 karo", "awaaz 40 karo", "full volume", "volume full",
          "volume full karo", "max volume", "volume max", "vol 50", "volum 70 percent"]:
    add("volume", "set", p)

# ---- timers and reminders
for p in ["timer 5 min", "timer 5 mins", "5 min timer", "5 minute timer", "5 minit timer", "5 mint timer", "5 mins timer",
          "timer for 5 minutes", "set timer for 5 min", "set a timer for 5 minutes", "set a 5 minute timer", "start a 5 min timer",
          "set alarm for 10 minutes", "set an alarm in 2 hours", "alarm in 10 min", "alram for 10 min", "set alram 10 mins",
          "timmer 5 min", "5 min timmer", "wake me in 10 min", "wake me up after 20 minutes", "ping me in 15 mins",
          "5 minute ka timer", "5 min ka timer lagao", "10 minute ka alarm laga do", "das minute ka timer", "paanch minit ka timer",
          "five minute timer", "ten min timer", "twenty minutes timer", "timer for five minutes", "half an hour timer",
          "timer for half an hour", "1 ghanta ka timer", "ek ghante ka alarm", "aadha ghanta ka timer", "an hour timer",
          "countdown 5 minutes", "5 minute countdown", "timer lagao 5 min", "remind me in 5 mins to call mom",
          "remind me after 5 minutes to drink water", "remind me to drink water after 10 min", "remind me in 10 minutes",
          "5 min baad yaad dilana", "10 minute baad yaad dilana ki pani peena hai", "15 min me yaad dila dena chai",
          "remid me in 5 min to study", "30 sec timer", "timer 30 seconds", "2 hrs timer"]:
    add("timer", "", p)

# ---- screenshots and lock
for p in ["take ss", "tke ss", "ss", "ss lo", "ss le lo", "ss lelo", "screenshot", "screnshot", "screeshot", "screen shot",
          "take a screenshot", "take a screnshot", "take screenshot", "capture my screen", "screenshot lo", "screenshot le lo",
          "screen ka photo lo", "take a pic of my screen", "screenshot this", "grab a screenshot", "click a screenshot"]:
    add("screenshot", "", p)
for p in ["lock", "lok", "lock it", "lock my laptop", "lock my pc", "lock the screen", "lock screen", "lock computer",
          "laptop lock karo", "pc lock kar do", "lock karo", "lock my leptop"]:
    add("lock", "", p)

# ---- YouTube and Google
for p in ["play arijit singh songs", "paly arijit songs", "play some lofi music", "play kesariya song", "play lo-fi beats",
          "search youtube for minecraft", "serch youtube for minecraft", "search minecraft on yt", "youtube pe minecraft",
          "yt pe minecraft chalao", "youtube par carryminati dikhao", "arijit ke gaane bajao", "arijit ke gaane chalao",
          "kesariya gaana bajao", "lofi music lagao", "listen to arijit singh", "watch minecraft videos", "put on some music",
          "play shape of you song", "honey singh ke gane bajao", "play bhajan", "minecraft youtube pe dikhao"]:
    add("url", "youtube", p)
for p in ["google black holes", "search black holes", "serch black holes", "black holes search karo", "black holes google karo",
          "google pe black holes dhundo", "black holes dhundo", "search for best laptops", "look up python tutorials"]:
    add("url", "google", p)

# ---- weather (needs no key to be *recognised*)
for p in ["whats the weather", "what's the wether", "wheather today", "how's the weather", "will it rain today",
          "is it raining", "mausam kaisa hai", "aaj ka mausam", "mosam batao", "aaj mausam kaisa hai", "kal ka mausam",
          "kal mausam kaisa rahega", "baarish hogi kya", "aaj barish hogi", "kya baarish hogi", "kal baarish hogi kya",
          "kitni garmi hai", "bahar kitni thand hai", "temperature kitna hai", "how hot is it outside", "pune ka mausam",
          "weather in mumbai", "mumbai me mausam kaisa hai", "do i need an umbrella"]:
    add("weather", "", p)

# ---- things she deliberately can't do: a clear note
for p in ["shutdown", "shut down my pc", "shutdown my laptop", "restart my pc", "reboot", "turn off my computer",
          "laptop band karo", "pc band kar do", "close everything", "close all apps"]:
    add("note", "", p)
for p, app in {"close chrome": "chrome", "chrome band karo": "chrome", "close notepad": "notepad", "exit spotify": "spotify"}.items():
    add("close", app, p)
add("remember", "", "remember that my exam is on 5 march", "remeber my exam is on 5 march")

SHOULD_NOT = [
    "what is the volume of a sphere", "how do I take a screenshot on windows?", "can you explain how timers work in javascript",
    "play is an important part of childhood", "i want to learn python", "lock and key mechanism explained",
    "open source software meaning", "i want to open a bakery, any tips?", "turn up the heat in this story",
    "why is my laptop too loud when gaming", "play chess with me", "my friend said open the window",
    "how do i increase the volume of my voice", "tell me about the lock screen", "Explain quantum tunnelling",
    "write a python function to open a file", "what is the capital of france", "who is the best bowler in cricket",
    "can you help me with maths homework", "run this code", "run code", "mujhe python sikhna hai", "tum kaun ho",
    "kya haal hai", "mera homework karo", "open book exam kya hota hai", "aaj ka din kaisa tha", "what is a timer in c",
    "how does a lock work", "why do songs get stuck in my head", "explain the weather cycle", "what's the weather like on mars?",
    "how to close a file in python", "how to shutdown linux from terminal", "minute hand of a clock", "5 minutes of fame meaning",
    "is youtube safe for kids", 'hi', 'hello edith', 'how are you', 'kya haal hai', 'kaise ho', 'thank you', 'thanks bro', 'ok', 'who made you', 'tell me a joke', 'ek joke sunao', 'explain photosynthesis', 'photosynthesis kya hota hai', 'mujhe physics samjhao', 'newton ka teesra niyam kya hai', "what is newton's third law", 'solve 2x + 5 = 11', '2x + 5 = 11 solve karo', 'write a python program to add two numbers', 'python me list kaise banate hain', 'what is recursion', 'debug this code', 'why is my code not working', 'help me write an essay on pollution', 'pollution par essay likho', 'summarize this pdf', 'what is the time complexity of binary search', 'how do i open a file in python', 'how to open task manager in windows', 'how to take screenshot in laptop', 'how to increase volume beyond 100 in windows', 'how to set timer on phone', 'can you open apps', 'do you have feelings', 'are you better than chatgpt', 'who is the prime minister of india', 'mera naam anuj hai', 'main kal exam dene ja raha hu', 'i am feeling sad', 'i am bored', 'suggest a movie', 'koi achhi movie batao', 'what is the weather of rajasthan like in general', 'lock screen wallpaper ideas', 'volume of cylinder formula', 'timer interrupt in arduino', 'close reading meaning', 'open ended questions examples', 'play store se app kaise download kare', 'youtube channel kaise banaye', 'how to grow on instagram', 'chrome vs edge which is faster', 'is spotify premium worth it', 'what does ss mean in chat', '5 minute crafts', 'ten minutes ago i was sleeping', 'mute swan facts', 'silent letters in english', 'lower bound in c++', 'louder than words meaning', 'remember when we talked about physics', "i don't remember the formula", 'close the door', 'close your eyes', 'youtube vs instagram which is better', 'open book exam meaning', 'close friend meaning', "which is better chrome or firefox", "tell me whether python is good",
    "what is the min of 3 and 4", "mausam vigyan kya hai", "who sang kesariya",
]

bad = 0
def ok(c, kind, target):
    if not c:
        return False
    if kind == "app_or_url":
        return (c.kind == "app" and c.target == target) or (c.kind == "url" and target in c.target.lower()) or \
               (c.kind == "app" and a.APP_ALIASES.get(c.target, c.target) == a.APP_ALIASES.get(target, target)) or \
               (c.kind == "app" and a._TYPO_WORDS.get(c.target, c.target) == target) or \
               (c.kind == "app" and c.target in a.BUILTIN_APPS and a.BUILTIN_APPS.get(c.target) == a.BUILTIN_APPS.get(target))
    if kind == "url":
        return c.kind == "url" and target in c.target
    if kind == "app" and c.kind == "app" and c.target in a.BUILTIN_APPS and a.BUILTIN_APPS.get(c.target) == a.BUILTIN_APPS.get(target):
        return True
    return c.kind == kind and (not target or target in (c.target or ""))

fails = []
for text, (kind, target) in cases.items():
    c = a.detect(text)
    if not ok(c, kind, target):
        fails.append(f"FAIL should   {text!r} -> {(c.kind, c.target) if c else None} wanted {(kind, target)}")
for text in SHOULD_NOT:
    c = a.detect(text)
    if c:
        fails.append(f"FAIL shouldn't {text!r} -> {(c.kind, c.target)}")
print("\n".join(fails[:400]))
print(f"\n{len(cases)} command phrasings and {len(SHOULD_NOT)} normal questions checked")
print("All passed" if not fails else f"{len(fails)} FAILED")
