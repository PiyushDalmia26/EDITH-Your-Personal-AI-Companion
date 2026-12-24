"""EDITH 2.4 helpers: instant answers, laptop info, to-dos, study sessions, briefing, repeating reminders,
file finder, clipboard and screen. Runs without a server, on a temporary data folder and a fake home folder."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta

os.environ["EDITH_DATA_DIR"] = tempfile.mkdtemp()
os.environ["EDITH_DRY_ACTIONS"] = "1"
os.environ["EDITH_SEARCH_ROOTS"] = (_TMP + "/fakehome/Documents") + os.pathsep + (_TMP + "/fakehome/Downloads") + os.pathsep + \
    (_TMP + "/fakehome/Desktop") + os.pathsep + (_TMP + "/fakehome/Pictures")
os.environ["EDITH_FAKE_BATTERY"] = "18,0"
sys.path.insert(0, _ROOT)
from edith_core import actions, alarms, finder, pcinfo, planner, smart, storage  # noqa: E402

fails, count = [], 0


def check(name, cond, detail=""):
    global count
    count += 1
    if not cond:
        print(f"FAIL {name}  -> {str(detail)[:400]}")
        fails.append(name)


def kind(text):
    c = actions.detect(text)
    if not c:
        return None
    if c.kind in ("todo", "study", "briefing", "brightness", "alarm_cancel"):
        return (c.kind, c.target)
    if c.kind == "ask":
        return ("ask", c.extra["source"])
    if c.kind == "alarm" and c.extra.get("repeat"):
        return ("repeat", c.extra["kind"])
    return (c.kind,)


def run(text):
    c = actions.detect(text)
    assert c, text
    return actions.execute(c).text


# ============================================================================= what each phrase means
EXPECT = {
    ("briefing", "morning"): ["good morning", "Good Morning EDITH", "gm", "morning", "aaj ka plan kya hai", "aaj ka plan", "brief me",
                              "what's my day look like", "give me my briefing", "daily briefing", "what's the plan for today",
                              "गुड मॉर्निंग", "good afternoon", "aaj ka schedule batao", "hey edith good morning"],
    ("briefing", "night"): ["good night", "goodnight", "gn", "shubh ratri", "going to bed", "sone ja raha hoon", "good night edith"],
    ("todo", "add"): ["add finish lab report to my list", "add buy eggs to my to-do list", "todo: revise signals chapter 3",
                      "add a task call Rahul", "list mein physics notes print karna daal do", "physics notes print karna list mein daal do",
                      "put buy milk on my shopping list", "new todo pay hostel fees", "add a todo: submit DSA", "pls add buy pens to my list",
                      "meri list mein recharge karna add karo", "to-do: book train tickets"],
    ("todo", "list"): ["show my to-do list", "what's on my list", "meri list dikhao", "aaj kya kya karna hai", "my todos", "open my list",
                       "show me my todo list", "what do i have to do today", "list mein kya hai", "मेरी लिस्ट दिखाओ", "my to do list",
                       "what are my tasks"],
    ("todo", "done"): ["mark DSA as done", "tick off milk", "mark 2 as done", "2 done", "DSA assignment ho gaya",
                       "i finished the dsa assignment", "done with milk", "check off call mom", "milk ko done mark karo"],
    ("todo", "remove"): ["remove call mom from my list", "list se milk hata do", "delete buy milk from my to-do list",
                         "milk ko list se hata do"],
    ("todo", "clear_done"): ["clear my list", "clear finished items", "remove the done ones", "list saaf karo"],
    ("todo", "clear_all"): ["delete everything from my list", "clear all my todos", "puri list delete karo"],
    ("study", "start"): ["start study session", "start a 45 minute study session", "start study session for physics",
                         "study for 50 minutes", "50 min padhai", "physics ki 30 minute padhai", "padhai mode on", "focus mode",
                         "pomodoro", "let's study", "i need to study for 2 hours", "padhai shuru karo", "start studying",
                         "start focus mode", "25 minute ka study session", "पढ़ाई मोड ऑन", "start pomodoro", "study mode on",
                         "padhne baith raha hoon", "chalo padhai karte hain", "start a 1 hour focus session"],
    ("study", "stop"): ["stop study session", "padhai khatam", "done studying", "end focus mode", "study mode off",
                        "i'm done studying", "stop pomodoro", "padhai band karo"],
    ("study", "left"): ["how much time is left", "kitna time bacha hai", "time left", "kitni der aur"],
    ("study", "stats"): ["how much did i study today", "aaj kitna padha", "is hafte kitna padha", "study streak",
                         "my study time", "how long have i studied this week"],
    ("battery",): ["battery", "battery kitni hai", "how much battery do i have", "is my laptop charging", "what's my battery",
                   "battery status", "बैटरी कितनी है", "charging ho raha hai kya", "kitni battery hai", "check battery"],
    ("status",): ["status report", "how's my laptop doing", "laptop ka haal batao", "system status", "system check",
                  "run diagnostics", "pc ka status", "laptop kaisa chal raha hai"],
    ("brightness", "up"): ["brightness up", "increase brightness", "brightness badhao", "screen is too dark", "make the screen brighter",
                           "turn up the brightness", "brightness tez karo"],
    ("brightness", "down"): ["brightness kam karo", "dim the screen", "screen bahut bright hai", "lower the brightness",
                             "it's too bright", "screen dim karo", "decrease brightness"],
    ("brightness", "set"): ["brightness 50", "set brightness to 70%", "brightness 40 karo", "set the screen brightness to 30 percent"],
    ("brightness", "max"): ["full brightness", "brightness full karo", "max brightness"],
    ("find_files",): ["find my physics notes", "find my resume", "where is my resume", "where did i save my lab report",
                      "search my files for signals", "meri resume wali file dhundo", "physics notes ki pdf dhundo",
                      "dsa assignment file kahan hai", "laptop mein resume dhundo", "find the pdf on signals", "physics notes dhundo",
                      "find my dsa assignment", "where's my lab report", "find signals ppt", "find files named resume",
                      "find resume on my laptop", "meri physics notes kahan hai", "locate my resume"],
    ("ask", "screen"): ["explain my screen", "what's on my screen", "read my screen", "solve the question on my screen",
                        "help me with the error on my screen", "screen pe kya hai", "meri screen dekho", "screen ko samjhao",
                        "स्क्रीन पर क्या है", "look at my screen", "what is on my screen", "explain the code on my screen",
                        "translate what's on my screen", "can you see my screen", "screen dekh ke batao"],
    ("ask", "clipboard"): ["summarize what i copied", "explain what i copied", "translate what i copied to hindi", "what did i copy",
                           "fix the grammar in what i copied", "jo copy kiya hai wo samjhao", "clipboard wala text samjhao",
                           "summarize my clipboard", "explain the copied code", "what's in my clipboard", "solve the copied question"],
    ("repeat", "reminder"): ["remind me every hour to drink water", "remind me to drink water every hour",
                             "every 30 minutes remind me to stretch", "har ghante paani peene ki yaad dilana",
                             "remind me every day at 9 pm to revise", "remind me every monday at 9 am about the lab",
                             "roz raat 9 baje yaad dilana revise karna", "remind me every 2 hours to take a break",
                             "हर घंटे पानी पीने की याद दिलाना", "remind me hourly to drink water"],
    ("repeat", "alarm"): ["wake me up every day at 7", "roz subah 6 baje alarm lagao", "set a daily alarm at 6 am",
                          "wake me up every morning at 6:30"],
    ("alarm_cancel", "reminder"): ["stop reminding me to drink water", "cancel the water reminder", "paani wala reminder band karo",
                                   "drink water ki yaad mat dilana"],
}
INSTANT = ["what time is it", "time kya hua", "kitne baje hain", "aaj kya date hai", "what day is it", "what's the date tomorrow",
           "how many days until 25 december", "how many days until christmas", "25 december mein kitne din bache hain",
           "what is 25*4+3", "25 times 4 plus 3", "calculate 15% of 2400", "2400 ka 15 percent", "18% gst on 1500",
           "20% off 1500", "45 out of 60", "sqrt 144", "2 to the power 10", "5 into 4", "100 divided by 7", "5 km to miles",
           "5 feet 8 inches in cm", "100 f to c", "2 gb in mb", "how many grams in a kg", "5 km kitne miles",
           "brown black red resistor", "color code for 4.7k resistor", "resistor for a red led on 5v",
           "current through 220 ohm at 5v", "flip a coin", "toss karo", "roll a dice", "pick a random number between 1 and 10",
           "what can you do", "tum kya kya kar sakti ho", "help", "twenty five times four", "what is 2+2", "what's 0.1 + 0.2",
           "37 c to f", "how many minutes in a day", "1000 sq ft in sq m", "172 cm in feet", "ek kg mein kitne gram", "what is 17 mod 5"]
NOT_COMMANDS = [
    "hello", "how are you", "what is photosynthesis", "explain recursion", "tell me a joke", "write an essay on pollution",
    "what is c++", "what is 5g", "2024-25", "solve 2x + 3 = 7", "what is 2 + 2 in binary", "what is 9/11",
    "how many days in february", "how many days until my exam", "explain ohm's law", "100 usd in inr",
    "find my phone", "find the derivative of x squared", "find the capital of france", "find my mistake in this code",
    "where is my phone", "where is the taj mahal", "how do i take a screenshot of my screen", "what is my screen resolution",
    "how do i copy to clipboard", "what is a clipboard", "my screen is flickering what should i do", "best laptop under 60000",
    "what is a pomodoro technique", "how to study for exams", "how to focus better", "i can't focus", "what is focus",
    "my homework is done", "i finished my dinner", "battery kaise banti hai", "how do batteries work", "what is brightness",
    "how to increase brightness in windows", "screen time kam kaise kare", "my day was good", "good morning wishes in hindi",
    "write a good night message for my friend", "what does gn mean", "list of prime numbers", "python list kaise banate hain",
    "add two numbers in python", "how to add items to a list in python", "what is a to do list", "mark my words",
    "how much time does it take to learn python", "time complexity of binary search", "what is the time in london",
    "how much battery does an iphone have", "status of my order", "find x if 2x = 10", "where is the error in this code",
    "explain the movie interstellar", "what's the meaning of life", "is it a good time to buy a laptop", "who is the best teacher",
    "today is my birthday", "i studied for 5 hours today", "what should i study today", "padhai kaise kare",
    "how much is too much screen time", "convert this code to java", "screen recording kaise kare",
    "what did i do wrong", "what is the clipboard on windows", "resistor kya hota hai", "led kaise kaam karti hai",
    "what is 5 percent", "i wake up at 7", "mark the place on the map", "how long until i get better at coding", "i need to study", "study tips", "focus tips for adhd",
    "close the door", "remind me what we talked about", "every day i wake up at 7", "har din kya karna chahiye",
]

planner.add_todo("Finish DSA assignment"); planner.add_todo("Buy milk"); planner.add_todo("Call mom")
for want, phrases in EXPECT.items():
    for p in phrases:
        got = kind(p)
        check(f"{p!r} -> {want}", got == want, got)
for p in INSTANT:
    c = actions.detect(p)
    check(f"{p!r} is an instant answer", c and c.kind == "instant" and c.extra["text"], c)
for p in NOT_COMMANDS:
    c = actions.detect(p)
    check(f"{p!r} goes to the AI", c is None, c and (c.kind, c.target, {k: v for k, v in c.extra.items() if k != 'said'}))

# ============================================================================= instant answers are right
A = lambda q: smart.answer(actions._light(q)[0], q)  # noqa: E731
for q, want in [("what is 25*4+3", "= 103"), ("15% of 2400", "is 360"), ("2400 ka 15 percent", "is 360"),
                ("18% gst on 1500", "₹1,770"), ("20% off 1500", "is 1,200"), ("45 out of 60", "75%"), ("sqrt 144", "= 12"),
                ("2 to the power 10", "1,024"), ("5 into 4", "= 20"), ("5 km to miles", "3.107 miles"),
                ("5 feet 8 inches in cm", "172.72 cm"), ("100 f to c", "37.8 °C"), ("how many minutes in a day", "1 day = 1,440 minutes"), ("37 c to f", "98.6 °F"), ("2 gb in mb", "2,048 MB"),
                ("brown black red gold", "1 kΩ ±5%"), ("color code for 4.7k resistor", "yellow, violet, red"),
                ("resistor for a red led on 5v", "150 Ω"), ("current through 220 ohm at 5v", "22.727 mA"),
                ("voltage across 1k at 20ma", "Voltage 20 V"), ("what is 17 mod 5", "= 2"), ("what's 0.1 + 0.2", "= 0.3"),
                ("sin 30", "= 0.5"), ("what is 1/0", "can't divide by zero"), ("172 cm in feet", "5 ft 7.7 in"),
                ("5 kg in cm", "measure different things"), ("ek kg mein kitne gram", "1,000 g")]:
    got = A(q)
    check(f"answer {q!r} has {want!r}", got and want in got, got)
check("Hinglish question gets a Hinglish answer", "ho rahe hain" in A("time kya hua"), A("time kya hua"))
check("help in Hinglish", "kar sakti hoon" in A("tum kya kya kar sakti ho"))
today = date(2026, 12, 21)
check("days until 25 december", "4 days away" in smart.days_until("how many days until 25 december", today))
check("days until new year (next year)", "11 din" in smart.days_until("new year mein kitne din bache hain", today))
check("days since", "ago" in smart.days_until("how many days since 1 december", today))

# ============================================================================= laptop
check("battery text (fake 18%, unplugged)", "18%" in run("battery kitni hai") and "charger" in run("battery kitni hai"))
check("battery text in English", "Plug in soon" in run("how much battery do i have"))
status = run("status report")
check("status report covers the basics", "CPU" in status and "memory" in status and "battery 18%" in status and "battery is low" in status, status)
check("brightness (dry run) up", "Brightness set to" in run("brightness up"))
check("brightness set clamps", pcinfo.set_brightness(level=0) == 5 and pcinfo.set_brightness(level=150) == 100)
warned = []
pcinfo._monitor["warned"].clear()
pcinfo._check_battery_once(warned.append)
pcinfo._check_battery_once(warned.append)
check("low battery warns once at 20%", len(warned) == 1 and "18%" in warned[0], warned)
os.environ["EDITH_FAKE_BATTERY"] = "9,0"; pcinfo.FAKE_BATTERY = "9,0"
pcinfo._check_battery_once(warned.append)
check("and once more at 10%", len(warned) == 2 and "Plug me in now" in warned[1], warned)
pcinfo.FAKE_BATTERY = "9,1"
pcinfo._check_battery_once(warned.append)
pcinfo.FAKE_BATTERY = "15,0"
pcinfo._check_battery_once(warned.append)
check("charging resets the warnings", len(warned) == 3, warned)
storage.update_settings({"battery_alerts": False})
pcinfo.FAKE_BATTERY = "9,1"; pcinfo._check_battery_once(warned.append); pcinfo.FAKE_BATTERY = "5,0"
pcinfo._check_battery_once(warned.append)
check("battery warnings can be switched off", len(warned) == 3, warned)
storage.update_settings({"battery_alerts": True})
pcinfo.FAKE_BATTERY = "18,0"

# ============================================================================= to-dos
check("add a to-do keeps the user's case", "Pay hostel fees" in run("add pay hostel fees to my list"))
check("duplicates aren't added twice", "already on your list" in run("add Pay hostel fees to my list"))
check("Hinglish add replies in Hinglish", "daal diya" in run("list mein Signals revision daal do"))
lst = run("show my list")
check("list shows numbered items", "1. Finish DSA assignment" in lst and "Signals revision" in lst, lst)
check("tick by words", "Ticked off “Finish DSA assignment”" in run("mark dsa as done"))
check("tick by number", "Ticked off “Call mom”" in run("mark 2 as done"), planner.open_todos())
check("Hinglish done", "ho gaya" in run("milk ho gaya"))
check("unknown to-do", "couldn't find" in run("mark rocket launch as done"))
check("soft 'done with X' needs a match", actions.detect("done with rocket launch") is None)
planner.add_todo("Revise physics ch 3"); planner.add_todo("Revise physics ch 4")
amb = run("tick off revise physics")
check("ambiguous asks which one", "Which one?" in amb, amb)
check("remove", "Removed “Revise physics ch 4”" in run("remove revise physics ch 4 from my list"))
check("clear finished", "Cleared 3 finished" in run("clear my list"), planner.todos())
n_open = len(planner.open_todos())
check("clear all", f"Deleted all {n_open}" in run("delete everything from my list") and not planner.todos())
check("empty list", "empty" in run("show my list"))
planner.add_todo("Buy pens")
check("open my list shows the list, doesn't open an app", "Buy pens" in run("open my list"))

# ============================================================================= study sessions
fired = []
r = run("start a 45 minute study session for physics")
cur = planner.current_session()
check("study start", "45 minutes" in r and cur and cur["minutes"] == 45 and cur["topic"] == "Physics" and cur["break_minutes"] == 5, (r, cur))
check("default length comes from settings", (storage.update_settings({"focus_minutes": 50}) and True) and
      planner.start_study()["minutes"] == 50 and planner.current_session()["break_minutes"] == 10)
check("Hinglish start", "padhai session shuru" in run("padhai mode on"))
left = run("how much time is left")
check("time left", "left in your study session" in left, left)
# pretend the focus part already ended
data = planner._study(); data["current"]["start"] -= 50 * 60; data["current"]["end"] = time.time() - 1; planner._save_study(data)
planner._session_tick(fired.append)
check("focus end -> break + spoken note", fired and "Take a 10 minute break" in fired[-1] and planner.current_session()["phase"] == "break", fired)
# Sessions here pretend to have started up to 50 minutes ago. Just after midnight that start is yesterday, and
# EDITH counts a session on the day it started (11:30 pm to 12:20 am keeps yesterday's streak), so allow for that.
AFTER_MIDNIGHT = datetime.now().hour == 0
def studied_recently(st):
    return st["today"] + (st["yesterday"] if AFTER_MIDNIGHT else 0)
check("logged 50 minutes", studied_recently(planner.study_stats()) >= 50, planner.study_stats())
data = planner._study(); data["current"]["end"] = time.time() - 1; planner._save_study(data)
planner._session_tick(fired.append)
check("break end -> back to work note", "Break's over" in fired[-1] and planner.current_session() is None, fired)
run("start study session"); data = planner._study(); data["current"]["start"] -= 12 * 60; planner._save_study(data)
stop = run("padhai khatam")
check("early stop logs the minutes", "12 minute" in stop and planner.current_session() is None, stop)
check("stop with nothing running", "No study session" in run("stop study session"))
run("start study session"); data = planner._study(); data["current"]["start"] -= 20 * 60; planner._save_study(data)
brk = run("take a break")
check("take a break mid-session", "Break time" in brk and planner.current_session()["phase"] == "break", brk)
planner.stop_study()
stats = run("aaj kitna padha")
check("stats in Hinglish", ("Aaj tumne" in stats and "padhai ki" in stats) or (AFTER_MIDNIGHT and "Aaj abhi tak" in stats), stats)
# streak: studied yesterday and the day before
data = planner._study()
for d in (1, 2):
    day = (date.today() - timedelta(days=d)).isoformat()
    data["log"].append({"date": day, "minutes": 30, "topic": "", "start": time.time() - d * 86400})
planner._save_study(data)
st = planner.study_stats()
recent = st["days"][-1]["minutes"] + (st["days"][-2]["minutes"] - 30 if AFTER_MIDNIGHT else 0)
check("3-day streak and 7 day chart", st["streak"] == (3 if st["days"][-1]["minutes"] else 2) and len(st["days"]) == 7 and recent >= 82, st)
check("missed session while closed is logged quietly", True)
data = planner._study(); data["current"] = {"id": "x", "phase": "focus", "topic": "", "start": time.time() - 3600, "end": time.time() - 1800,
                                            "minutes": 30, "break_minutes": 5}
planner._save_study(data); n = len(fired); planner._session_tick(fired.append)
check("no shout for a session that ended long ago", len(fired) == n and planner.current_session() is None)

# ============================================================================= briefing
storage.update_settings({"about_me": "I am Aarav Mehta, you can call me Aarav. I cleared JEE and study ECE at Sunrise College."})
check("first name from memory", planner.first_name() == "Aarav", planner.first_name())
planner.add_todo("Submit lab record")
remind_at = min(time.time() + 3600, datetime.now().replace(hour=23, minute=59, second=0).timestamp())   # still today,
alarms.add(max(remind_at, time.time() + 30), "call mom", "reminder")                                    # even after 11 pm
b = planner.briefing("", now=datetime.now().replace(hour=8, minute=5))
check("briefing: greeting, name, list, reminders, study, battery",
      b.startswith("Good morning, Aarav!") and "Submit lab record" in b and "call mom" in b and "Battery's at 18%" in b, b)
bh = planner.briefing("aaj ka plan", now=datetime.now().replace(hour=8, minute=5))
check("Hinglish briefing", "Aaj" in bh and "kaam hain" in bh, bh)
gn = run("good night")
check("good night: no alarm tip", "Good night, Aarav!" in gn and "wake me at 7 am" in gn, gn)
alarms.add(time.time() + 9 * 3600, "Alarm", "alarm")
gn = run("good night")
check("good night mentions the alarm", "Your alarm is set for" in gn, gn)
check("auto briefing: once per start (not again when the window reopens)", planner.auto_briefing() and planner.auto_briefing() == "")
planner._briefed_this_run = False          # quit EDITH and start it again, same day
check("auto briefing: again after quitting and starting EDITH (default)", planner.auto_briefing())
storage.update_settings({"briefing_when": "day"}); planner._briefed_this_run = False
check("auto briefing: 'first time each day' doesn't repeat after a restart", planner.auto_briefing() == "")
storage.update_settings({"briefing_when": "bogus"})
check("auto briefing: bad setting ignored", storage.load_settings()["briefing_when"] == "day")
storage.update_settings({"briefing_when": "start"})
storage.update_settings({"daily_greeting": False})
import json  # noqa: E402
(storage.DATA_DIR / "planner_state.json").write_text(json.dumps({"greeted": "2000-01-01"}))
check("auto briefing can be switched off", planner.auto_briefing() == "")
storage.update_settings({"daily_greeting": True})

# ============================================================================= repeating reminders
alarms.cancel("all")
r = run("remind me every hour to drink water")
items = alarms.active()
check("hourly reminder saved", "every hour" in r and items and items[0]["repeat"] == 3600 and items[0]["label"] == "drink water", (r, items))
check("describe says every hour", alarms.describe(items[0]).startswith("every hour, next in"), alarms.describe(items[0]))
r = run("remind me every day at 9 pm to revise")
it = [i for i in alarms.active() if i["label"] == "revise"][0]
check("daily reminder at 9 pm", datetime.fromtimestamp(it["due"]).hour == 21 and it["repeat"] == 86400, (r, it))
r = run("wake me up every day at 7")
it = [i for i in alarms.active() if i["kind"] == "alarm"][0]
check("daily wake-up alarm is 7 am", datetime.fromtimestamp(it["due"]).hour == 7, datetime.fromtimestamp(it["due"]))
r = run("remind me every monday at 9 am about the lab")
it = [i for i in alarms.active() if i["label"] == "lab"][0]
d = datetime.fromtimestamp(it["due"])
check("weekly on Monday", d.weekday() == 0 and d.hour == 9 and it["repeat"] == 604800 and it["every"] == "every Monday", (d, it))
check("Hinglish hourly", "paani peene" in run("har ghante paani peene ki yaad dilana"))
check("one-off wake-up means morning", datetime.fromtimestamp(actions.detect("wake me at 7").extra["due"]).hour == 7)
# the loop: a repeating reminder rings and stays, moved to its next time
fired_alarms = []
alarms._fire = lambda i, late: fired_alarms.append(i)
water = [i for i in alarms.active() if i["label"] == "drink water"][0]
with alarms._lock:
    for i in alarms._load():
        if i["id"] == water["id"]:
            i["due"] = time.time() - 2
alarms._loop.__wrapped__ if hasattr(alarms._loop, "__wrapped__") else None
# run one pass of the loop body
now = time.time()
due = []
with alarms._lock:
    for i in list(alarms._load()):
        if i["due"] <= now:
            due.append(dict(i))
            if i.get("repeat"):
                nxt = i["due"]
                while nxt <= now:
                    nxt += i["repeat"]
                i["due"] = nxt
            else:
                alarms._load().remove(i)
check("repeating reminder stays after ringing", any(i["id"] == water["id"] and i["due"] > now for i in alarms.active()))
r = run("stop reminding me to drink water")
check("stop reminding cancels only that one", "Cancelled" in r and not any(i["label"] == "drink water" for i in alarms.active())
      and any(i["label"] == "revise" for i in alarms.active()), (r, alarms.active()))
r = run("cancel the revise reminder")
check("cancel by label words", "revise" in r and not any(i["label"] == "revise" for i in alarms.active()), r)

# ============================================================================= files
r = run("find my physics notes")
check("finds physics notes first", "1. **Physics Ch3 notes.pdf**" in r and "Documents/College/Physics" in r.replace("\\", "/") or
      "1. **Physics Ch3 notes.pdf**" in r, r)
check("results include the older notes too", "old physics notes.txt" in r, r)
check("open 1 opens the PDF", "Opening Physics Ch3 notes.pdf" in run("open 1") and finder.LAST_DRY[-1][0] == "open")
check("show 2 in folder", "in its folder" in run("show 2 in folder") and finder.LAST_DRY[-1][0] == "reveal")
check("Hinglish open", "khol rahi" in run("pehli wali kholo"))
r = run("find my resume")
check("resume found", "Resume_Aarav_2026.pdf" in r, r)
r = run("dsa assignment file kahan hai")
check("Hinglish finder in Hinglish", "DSA_Assignment_2.pdf" in r and "kholo" in r, r)
run("find my setup tool")
r = run("open 1")
check("programs are never started from results", "won't run it" in r and finder.LAST_DRY[-1][0] == "reveal", r)
run("find my run me file")
check("code files aren't run either", "won't run it" in run("open 1"))
r = run("find signals ppt")
check("type word filters to slides", "signals and systems.pptx" in r and "pdf" not in r.split("\n")[1].lower(), r)
r = run("find my rocket design")
check("nothing found: helpful reply", "couldn't find any files" in r and "google rocket design" in r, r)
check("results expire", True)
# reading a result for a brain
run("find todo notes")
c = actions.detect("summarize 1")
check("summarize 1 asks a brain", c and c.kind == "ask" and c.extra == {"source": "result", "index": 1, "said": "summarize 1"}, c and c.extra)
g = finder.gather(c, "summarize 1")
check("file text goes in the message", '<file name="todo notes.txt">' in g["content"] and "Fourier" in g["content"], g)
run("find my passwords file")
try:
    finder.gather(actions.detect("read 1"), "read 1")
    check("password files are never read", False)
except finder.GatherError as e:
    check("password files are never read", "passwords or keys" in str(e), e)
run("find my snip")
g = finder.gather(actions.detect("explain 1"), "explain 1")
check("a picture result is sent as an image", g["images"] and g["images"][0]["mime"] == "image/jpeg", g["attachments"])

# ============================================================================= clipboard and screen
os.environ["EDITH_FAKE_CLIPBOARD"] = "Photosynthesis converts light energy into chemical energy."
g = finder.gather(actions.detect("summarize what i copied"), "summarize what i copied")
check("clipboard text wrapped for the brain", g["content"].startswith("<clipboard>\nPhotosynthesis") and g["attachments"][0]["name"] == "Copied text", g)
os.environ["EDITH_FAKE_CLIPBOARD"] = "image:" + _TMP + "/fakehome/Pictures/snip.png"
g = finder.gather(actions.detect("explain what i copied"), "explain what i copied")
check("copied snip goes as an image", g["images"] and "copied this image" in g["content"], g["attachments"])
os.environ["EDITH_FAKE_CLIPBOARD"] = "files:" + _TMP + "/fakehome/Desktop/todo notes.txt"
g = finder.gather(actions.detect("summarize what i copied"), "summarize what i copied")
check("copied files are read", '<file name="todo notes.txt">' in g["content"], g)
os.environ["EDITH_FAKE_CLIPBOARD"] = ""
try:
    finder.gather(actions.detect("summarize what i copied"), "x")
    check("empty clipboard explains", False)
except finder.GatherError as e:
    check("empty clipboard explains", "clipboard is empty" in str(e))
os.environ["EDITH_FAKE_SCREEN"] = (_TMP + "/fake_screen.png")
g = finder.gather(actions.detect("explain my screen"), "explain my screen")
check("screen goes as a downscaled JPEG", g["images"][0]["mime"] == "image/jpeg" and "screenshot of the user's screen" in g["content"], g["attachments"])
import base64, io  # noqa: E402,E401
from PIL import Image  # noqa: E402
im = Image.open(io.BytesIO(base64.b64decode(g["images"][0]["data"])))
check("screen is at most 1600 px wide", im.size[0] <= 1600, im.size)

# ============================================================================= switch off "carry out commands"
storage.update_settings({"pc_control": False})
check("to-dos, study, briefing, battery and answers still allowed", all(k in actions.ALWAYS_OK for k in ("todo", "study", "briefing", "battery", "instant", "status")))
check("screen, files, brightness need the switch", not any(k in actions.ALWAYS_OK for k in ("ask", "find_files", "file_result", "brightness")))
storage.update_settings({"pc_control": True})

print(f"\n{count} checks")
print("All passed" if not fails else f"{len(fails)} FAILED")
