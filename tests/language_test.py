"""Lots of everyday Hinglish, Hindi (Devanagari) and English: commands must be understood, normal chat must not
turn into commands. Generated combinations of fillers x verbs x endings, plus hand-written real-life lines."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import itertools, sys
sys.path.insert(0, _ROOT)
from edith_core import actions as a
from edith_core import assistant, storage

cases, fails = {}, []
def add(kind, target, *phrases):
    for p in phrases:
        cases[p] = (kind, target)

# ---- Hinglish "do it" endings on every kind of command
starts = ["", "bhai ", "yaar ", "zara ", "edith ", "acha ", "arey ", "please ", "ek kaam karo ", "sun "]
ends = ["", " na", " yaar", " please", " jaldi", " bhai", " abhi"]
open_forms = ["kholo", "khol do", "khol de", "khol dena", "khol dijiye", "kholiye", "kholna", "chalao", "chala de", "chala do",
              "chalu kar do", "chalu kar de", "open karo", "open kar do", "open kar de", "open kardo", "open krdo", "start kar do"]
for s, f, e in itertools.product(starts, open_forms, ends):
    add("app_or_url", "chrome", f"{s}chrome {f}{e}")
    add("app_or_url", "youtube", f"{s}youtube {f}{e}")
for f in ["kholo", "khol de", "khol dijiye", "ko khol do"]:
    add("app_or_url", "notepad", f"notepad {f}")
    add("app_or_url", "whatsapp", f"whatsapp {f}")
    add("folder", "Downloads", f"downloads {f}")

vol_up = ["awaaz badhao", "awaaz badha do", "awaaz badha de", "awaaz badha dena", "awaj badao", "volume badha de", "awaaz tez kar do",
          "awaaz tez kar de", "volume thoda badhao", "awaaz kam hai", "awaaz bahut kam hai", "sunai nahi de raha", "kuch sunai nahi de raha",
          "turn it up", "crank it up", "turn the volume up", "volume a bit up", "make it louder please", "can you make it louder",
          "louder bro", "i can't hear it"]
vol_down = ["awaaz kam karo", "awaaz kam kar do", "awaaz kam kar de", "awaaz kam kardo", "awaz km kro", "awaaz dheere kar do",
            "awaaz bahut tez hai", "volume bahut zyada hai", "sound bahut loud hai", "turn it down", "its way too loud",
            "turn the volume down", "volume a bit down", "shh", "shhh", "too loud yaar"]
mute = ["mute kar do", "mute kar de", "awaaz band kar do", "awaaz band kar de", "chup karo", "chup", "sound off please"]
for p in vol_up: add("volume", "up", p)
for p in vol_down: add("volume", "down", p)
for p in mute: add("volume", "mute", p)

media = {
    "pause": ["pause", "pause the music", "pause the song", "pause this video", "stop the music", "gaana roko", "gaana rok do",
              "music roko", "song pause karo", "pause karo", "music band karo", "gaana band kar do"],
    "play": ["resume", "resume the music", "continue the song", "unpause", "gaana chalao", "music chalao", "gaana wapas chalao",
             "song resume karo", "music phir se chalao"],
    "next": ["next song", "next", "skip this song", "skip", "play the next song", "agla gaana", "agla gaana chalao", "next gaana lagao",
             "gaana badlo", "song change karo", "dusra gaana bajao"],
    "previous": ["previous song", "go back a song", "previous", "pichla gaana", "pichla gaana chalao", "pehle wala gaana lagao"],
}
for want, phrases in media.items():
    for p in phrases:
        add("media", want, p)

shots = ["ss le lo", "ss le le", "screenshot le le", "screenshot le lena", "screen ki photo le lo", "ek ss le lo", "ss lo na"]
for p in shots: add("screenshot", "", p)
for p in ["laptop lock kar do", "laptop ko lock kar do", "pc lock kar de", "computer lock karo", "lock kar do"]:
    add("lock", "", p)
for p in ["5 min ka timer laga do", "5 minute ka timer laga de", "das minute ka alarm laga dena", "10 min baad yaad dila dena",
          "ek ghante baad yaad dilana ki chai banani hai", "timer laga do 5 min", "aadha ghanta ka timer laga de",
          "set a 5 min timer real quick", "can you set a timer for 20 minutes", "could you please set a 10 minute timer"]:
    add("timer", "", p)
for p in ["subah 7 baje utha dena", "subah 6 baje alarm laga do", "kal subah saat baje uthana", "shaam 5 baje yaad dila dena ki call karna hai",
          "raat 10 baje yaad dilana ki dawai leni hai", "wake me up at 6:30 tomorrow please", "set an alarm for 7 am bro"]:
    add("alarm", "", p)
for p in ["arijit ke gaane bajao", "arijit ke gaane baja de", "arijit ke gaane suna do", "koi accha gaana bajao", "lofi music laga do",
          "kesariya gaana chala de", "yt pe carryminati chalao", "youtube pe minecraft dikha do", "i wanna listen to arijit",
          "put on some lofi music", "play some songs", "i want to watch minecraft videos"]:
    add("url", "youtube", p)
for p in ["black holes search kar do", "black holes google kar de", "google pe black holes dhund do", "black holes dhoondh do",
          "search for black holes real quick"]:
    add("url", "google", p)
for p in ["take me to youtube", "go to youtube", "navigate to gmail", "head to google classroom", "go to github.com",
          "take me to my downloads"]:
    add("url_or_folder", "", p)
for p in ["aaj garmi kitni hai", "bahar bahut thand hai kya", "kitni garmi hai aaj", "mausam kaisa rahega kal", "kal ka mausam batao",
          "is it going to rain today", "is it gonna rain", "will it be hot today", "is it cold outside", "baarish hogi kya aaj"]:
    add("weather", "", p)
for p in ["chrome band kar de", "chrome band kardo", "spotify band kar dena", "close chrome please", "whatsapp band kar do yaar"]:
    add("close", "", p)

# ---- Hindi in Devanagari
for p, kind in {"क्रोम खोल दो": "app_or_url", "यूट्यूब खोल दीजिए": "app_or_url", "आवाज़ बढ़ा दो": "volume", "आवाज़ कम कर दो": "volume",
                "गाना रोको": "media", "अगला गाना": "media", "स्क्रीनशॉट ले लो": "screenshot", "लैपटॉप लॉक कर दो": "lock",
                "पांच मिनट का टाइमर लगा दो": "timer", "सुबह 7 बजे उठा देना": "alarm", "आज मौसम कैसा है": "weather",
                "अरिजीत के गाने बजाओ": "url", "क्रोम बंद कर दो": "close"}.items():
    add(kind, "", p)

SHOULD_NOT = [
    # Hinglish chat
    "kya haal hai", "kaise ho bhai", "mujhe python sikhna hai", "mera exam kal hai", "mujhe neend aa rahi hai", "aaj bahut thak gaya",
    "physics samjha do", "ye question solve kar do", "is code me error kyu aa raha hai", "mujhe ek essay likh do pollution par",
    "chrome kya hai", "youtube channel kaise banaye", "volume of cylinder ka formula batao", "gaana kaise likhte hain",
    "kal ka din kaisa tha", "tum kaun ho", "mujhe motivate karo", "ek joke sunao",
    "lock and key model samjhao", "alarm clock ka invention kisne kiya", "next week ka plan banao", "pichle saal ka paper dikhao",
    "mausam vigyan kya hai", "garmi me kya khana chahiye", "awaaz ki speed kitni hoti hai", "sound waves kya hoti hain",
    "band kya hota hai music me", "ye wala gaana kisne gaya", "mujhe next chapter padhna hai", "mujhe ek kahani sunao",
    # English chat
    "what is the speed of sound", "how do i pause a thread in java", "next question please", "skip to the main point",
    "what's next in the syllabus", "go to sleep early tips", "go to the next step", "take me through recursion",
    "explain how alarms work", "play is important for kids", "what is a media query", "previous year papers for jee",
    "pause and reflect meaning", "turn it into a table", "is it raining cats and dogs an idiom",
    # Devanagari chat
    "तुम कैसे हो", "मुझे गणित पढ़ाओ", "आज का दिन अच्छा था", "मौसम विज्ञान क्या है", "गाना किसने गाया",
]

def ok(c, kind, target):
    if not c:
        return False
    if kind == "app_or_url":
        return (c.kind == "app" and target in (a.APP_ALIASES.get(c.target, c.target) + " " + c.target)) or \
               (c.kind == "url" and target in c.target.lower()) or (c.kind == "app" and not target)
    if kind == "url_or_folder":
        return c.kind in ("url", "folder")
    if kind == "url":
        return c.kind == "url" and target in c.target
    if kind == "media":
        return c.kind == "media" and (not target or c.target == target)
    if kind == "volume":
        return c.kind == "volume" and (not target or c.target == target or c.extra.get("level") == target)
    return c.kind == kind and (not target or target in (c.target or ""))

for text, (kind, target) in cases.items():
    c = a.detect(text)
    if not ok(c, kind, target):
        fails.append(f"FAIL should    {text!r} -> {(c.kind, c.target) if c else None} wanted {(kind, target)}")
for text in SHOULD_NOT:
    c = a.detect(text)
    if c:
        fails.append(f"FAIL shouldn't {text!r} -> {(c.kind, c.target)}")

# ---- replies follow the user's language
prompt = assistant.build_system_prompt(storage.load_settings(), "ollama", "llama3.2:3b")
if "Hinglish" not in prompt or "Devanagari" not in prompt:
    fails.append("FAIL the AI isn't told to reply in the user's language")

print("\n".join(sorted(set(fails))[:120]))
print(f"\n{len(cases)} command phrasings and {len(SHOULD_NOT)} normal messages checked")
print("All passed" if not fails else f"{len(fails)} FAILED")
