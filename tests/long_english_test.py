"""Long, natural English: the command inside is understood, and real questions stay with the AI."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import os, sys, tempfile
os.environ["EDITH_DATA_DIR"] = tempfile.mkdtemp()
sys.path.insert(0, _ROOT)
from edith_core import actions  # noqa: E402

POS = [  # sentence, kind, target starts with (or None)
 # apps and sites
 ("hey edith could you please open youtube for me", "url", None), ("would you mind opening youtube for me please", "url", None),
 ("can you open chrome for me right now", "app", "chrome"), ("I want you to open spotify so I can listen to some music", "app", "spotify"),
 ("is it possible for you to open whatsapp for me", "app", "whatsapp"), ("go ahead and open notepad for me please", "app", "notepad"),
 ("just open calculator real quick", "app", "calculator"), ("could you open google classroom in chrome for me please", "url", None),
 ("please open instagram on the browser for me", "url", None), ("would you mind opening my downloads folder", "folder", None),
 ("hey edith, can you quickly launch vs code, I need to finish my assignment", "app", None),
 ("I need you to open gmail because I have to check an important email", "url", None),
 ("can you please open the file explorer for me", "app", None), ("could you open settings on my laptop", "app", "settings"),
 ("okay edith, open youtube and then I'll tell you what to search", "url", None),
 ("would you be able to open netflix for me tonight", "url", None),
 ("hey can you open the calculator app, I need to do some maths", "app", "calculator"),
 ("I'd like you to open my documents folder please", "folder", None),
 # volume
 ("could you please turn the volume down a little bit because it's too loud", "volume", "down"),
 ("it's way too loud, can you turn it down", "volume", "down"), ("I can barely hear anything, turn the volume up please", "volume", "up"),
 ("would you mind turning up the volume a bit", "volume", "up"), ("can you please mute the sound for a while", "volume", "mute"),
 ("hey edith the music is too loud", "volume", "down"), ("it's too quiet, I can't hear the video", "volume", "up"),
 ("could you increase the volume a little, I'm watching a lecture", "volume", "up"),
 ("would you mind lowering the volume, my roommate is sleeping", "volume", "down"),
 ("please unmute the sound, I want to hear the video", "volume", None),
 ("can you set the volume to 30 percent please", "volume", None),
 # media
 ("could you pause the music for a second, someone is calling me", "media", "pause"),
 ("please play the next song, I don't like this one", "media", "next"),
 ("hey edith, would you mind pausing whatever is playing right now", "media", "pause"),
 ("can you go back to the previous song please", "media", "prev"), ("could you resume the music now, I'm back", "media", None),
 ("skip this song please, it's boring", "media", "next"),
 # screen and laptop
 ("can you take a screenshot of my screen for me please", "screenshot", None), ("hey, would you mind taking a quick screenshot", "screenshot", None),
 ("I need you to lock my computer because I'm going out for a while", "lock", None),
 ("I'm going to bed now, can you lock the laptop", "lock", None),
 ("hey can you tell me how much battery is left on my laptop", "battery", None),
 ("could you make the screen a little bit brighter, I can't see properly", "brightness", None),
 ("the screen is too bright, can you lower the brightness please", "brightness", None),
 ("it's too bright, my eyes hurt", "brightness", "down"), ("hey edith the screen is too dark", "brightness", "up"),
 ("would you mind setting the brightness to 40 percent", "brightness", None),
 ("can you please close chrome, I'm done with it", "close", "chrome"), ("would you mind closing spotify for me", "close", "spotify"),
 ("could you close whatsapp, it keeps distracting me", "close", "whatsapp"),
 ("can you check my laptop status for me please", "status", None),
 # timers, alarms, reminders
 ("could you set a timer for ten minutes so I remember to take the pasta out", "timer", None),
 ("please set an alarm for 6 30 tomorrow morning so I can wake up early", "alarm", None),
 ("can you remind me to call my mom at 8 pm tonight", "alarm", None),
 ("would you be able to remind me in 20 minutes to drink some water", "timer", None),
 ("hey edith, can you set a 25 minute timer for me, I'm starting my homework", "timer", None),
 ("I need you to wake me up at 7 am tomorrow because I have a lab", "alarm", None),
 ("could you show me all my alarms please", "alarm_list", None),
 # study, to-dos, briefing, weather, files, search
 ("I'd like you to start a study session for physics for 45 minutes", "study", "start"),
 ("can you show me how much time is left in my study session", "study", None),
 ("could you please stop my study session, I'm taking a break", "study", None),
 ("could you please add finish the DSA assignment to my to do list", "todo", None),
 ("hey edith what's on my to do list for today", "todo", None),
 ("can you give me my briefing for today please", "briefing", None),
 ("hey edith, can you please check the weather in jaipur for me", "weather", None),
 ("could you tell me what the weather is like in delhi today", "weather", None),
 ("could you search google for the best laptops under 60000 for me", "url", None),
 ("please search youtube for lo-fi music to study with", "url", None),
 ("can you find my physics notes pdf somewhere on my laptop", "find_files", None),
 ("would you mind searching google for the Sunrise College academic calendar", "url", None),
]
NEG = [  # long sentences that are questions or chat, not commands
 "how do I take a screenshot on windows 11?", "can you explain how a timer works in a microcontroller",
 "could you explain recursion with a simple example", "would you mind explaining how volume is calculated for a cylinder",
 "I want you to tell me a joke about engineers", "can you write a poem about chrome and the internet",
 "why is my screen so bright in the morning?", "what is the battery capacity of the iphone 15?",
 "can you help me understand how alarms work in an arduino sketch", "what is the brightness of the sun in lumens",
 "I was listening to music yesterday and it made me happy", "could you tell me about the history of youtube",
 "my friend says chrome uses too much ram, is that true?", "can you tell me how to close a file in python properly",
 "explain the difference between open and closed loop systems", "how does the volume knob on a speaker work?",
 "would you mind telling me what a mutex lock is in operating systems", "is it possible to open a file in two programs at once?",
 "I think spotify has better music than youtube, what do you think?", "can you summarize the plot of the movie spider man far from home",
 "could you teach me how to set a timer in javascript", "what does lock mean in a database transaction?",
 "tell me a story about a robot who loves music", "can you write python code to pause a thread for five seconds",
 "my study session yesterday was really good, I finished two chapters", "I hate it when my laptop battery dies in class",
 "could you help me write an email to my professor about the lab", "how much does a new laptop battery cost in india?",
 "can you explain what brightness and contrast mean in image processing", "would you mind checking my code for bugs, here it is",
 "please explain the next topic in signals and systems", "what's the best way to study for the physics exam next week?",
 "how do I open a terminal in vs code?", "can you recommend some good songs for studying", "why does my alarm app not ring sometimes?",
 "give me an example of a closed loop control system", "do you know how to make the screen brighter on ubuntu?",
 "I want to learn how to play the guitar, where should I start?", "could you calculate 25 percent of 840 for me",
 "is it too loud to play music at 2 am in a hostel?",
]
fails, count = [], 0
for s, k, t in POS:
    count += 1
    c = actions.detect(s)
    if not (c and c.kind == k and (t is None or (c.target or "").lower().startswith(t))):
        fails.append(s); print("MISS ", repr(s), "->", (c.kind, c.target) if c else None)
for s in NEG:
    count += 1
    c = actions.detect(s)
    if c and c.kind not in ("instant", "ask"):
        fails.append(s); print("WRONG", repr(s), "->", (c.kind, c.target))
print(f"\n{count} checks ({len(POS)} commands, {len(NEG)} questions)"); print("All passed" if not fails else f"{len(fails)} FAILED")
