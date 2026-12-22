"""Typed Hindi in Devanagari -> the Roman Hinglish EDITH's commands already understand.

"क्रोम खोलो" -> "chrome kholo", "आवाज़ कम करो" -> "awaaz kam karo", "सुबह 7 बजे अलार्म लगाओ" -> "subah 7 baje alarm lagao".
Only words in the list below are converted; anything else is left as it is (and then goes to the AI).
"""
import re
import unicodedata

_WORDS = {
    # memory and teaching
    "रखना": "rakhna", "रख": "rakh", "रखो": "rakho", "रखलो": "rakh lo", "रखें": "rakhen", "कि": "ki", "भूल": "bhool",
    "भूलो": "bhoolo", "भूलना": "bhoolna", "जाओ": "jao", "जा": "ja", "जाना": "jana", "बोलूं": "bolun", "बोलूँ": "bolun",
    "बोलू": "bolu", "कहूं": "kahun", "कहूँ": "kahun", "मतलब": "matlab", "सीखो": "seekho", "सीखा": "seekha", "नोट": "note",
    "लैब": "lab", "सोमवार": "monday", "मंगलवार": "tuesday", "बुधवार": "wednesday", "गुरुवार": "thursday",
    "शुक्रवार": "friday", "शनिवार": "saturday", "रविवार": "sunday", "परीक्षा": "exam", "जन्मदिन": "birthday",
    # opening, closing, playing
    "खोलो": "kholo", "खोल": "khol", "खोलना": "kholo", "खोलिए": "kholo", "खोलिये": "kholo", "दो": "do", "दीजिए": "dijiye",
    "चलाओ": "chalao", "चला": "chala", "चालू": "chalu", "करो": "karo", "कर": "kar", "करें": "karo", "करना": "karo",
    "बंद": "band", "बन्द": "band", "बजाओ": "bajao", "बजा": "baja", "लगाओ": "lagao", "लगा": "laga", "लगाना": "lagao",
    "सुनाओ": "sunao", "दिखाओ": "dikhao", "ढूंढो": "dhundo", "ढूँढो": "dhundo", "खोजो": "dhundo", "सर्च": "search",
    "बताओ": "batao", "बता": "bata", "लो": "lo", "ले": "le", "जलाओ": "jalao", "जला": "jala", "बुझाओ": "bujhao",
    "बुझा": "bujha", "हटाओ": "hatao", "हटा": "hata", "याद": "yaad", "दिलाना": "dilana", "दिला": "dila", "देना": "dena",
    "उठाना": "uthana", "उठा": "utha", "जगाना": "jagana", "जगा": "jaga", "रोको": "roko", "ओपन": "open", "स्टार्ट": "start",
    "ऑन": "on", "ऑफ": "off", "क्लोज": "close", "क्लोज़": "close", "प्ले": "play", "म्यूट": "mute", "लॉक": "lock",
    # apps and sites
    "क्रोम": "chrome", "गूगल": "google", "यूट्यूब": "youtube", "यूट्यूब़": "youtube", "व्हाट्सएप": "whatsapp",
    "व्हाट्सऐप": "whatsapp", "वाट्सएप": "whatsapp", "नोटपैड": "notepad", "कैलकुलेटर": "calculator", "स्पॉटिफाई": "spotify",
    "स्पोटिफाई": "spotify", "सेटिंग्स": "settings", "सेटिंग": "settings", "इंस्टाग्राम": "instagram", "जीमेल": "gmail",
    "क्लासरूम": "classroom", "डाउनलोड्स": "downloads", "डाउनलोड": "downloads", "डॉक्यूमेंट्स": "documents",
    "डेस्कटॉप": "desktop", "फाइल्स": "files", "फ़ाइल्स": "files", "वाईफाई": "wifi", "वाई-फाई": "wifi", "ब्लूटूथ": "bluetooth",
    "एज": "edge", "वर्ड": "word", "एक्सेल": "excel", "पावरपॉइंट": "powerpoint",
    # volume, screen, laptop
    "आवाज": "awaaz", "आवाज़": "awaaz", "वॉल्यूम": "volume", "वोल्यूम": "volume", "साउंड": "sound", "बढ़ाओ": "badhao",
    "बढ़ा": "badha", "बढाओ": "badhao", "कम": "kam", "धीरे": "dheere", "तेज": "tez", "तेज़": "tez", "ज्यादा": "zyada",
    "ज़्यादा": "zyada", "चुप": "chup", "फुल": "full", "स्क्रीनशॉट": "screenshot", "स्क्रीन": "screen", "फोटो": "photo",
    "लैपटॉप": "laptop", "कंप्यूटर": "computer", "पीसी": "pc",
    # time, timers, alarms
    "टाइमर": "timer", "अलार्म": "alarm", "रिमाइंडर": "reminder", "मिनट": "minute", "मिनिट": "minute", "सेकंड": "second",
    "सेकेंड": "second", "घंटा": "ghanta", "घंटे": "ghante", "बजे": "baje", "सुबह": "subah", "शाम": "shaam",
    "रात": "raat", "दोपहर": "dopahar", "कल": "kal", "आज": "aaj", "अभी": "abhi", "बाद": "baad", "आधा": "aadha",
    "आधे": "aadhe", "मौसम": "mausam", "बारिश": "baarish", "गर्मी": "garmi", "ठंड": "thand", "सर्दी": "sardi",
    "तापमान": "temperature", "टेम्परेचर": "temperature", "नमी": "humidity", "दूरी": "distance",
    # music
    "गाना": "gaana", "गाने": "gaane", "म्यूजिक": "music", "म्यूज़िक": "music", "भजन": "bhajan",
    # hardware
    "लाइट": "light", "बत्ती": "batti", "बल्ब": "bulb", "पंखा": "pankha", "पंखे": "pankhe", "लैंप": "lamp",
    "दरवाज़ा": "darwaza", "दरवाजा": "darwaza", "एलईडी": "led", "सर्वो": "servo", "सेंसर": "sensor", "कमरे": "kamre",
    "कमरा": "kamra",
    "अगला": "agla", "अगले": "agla", "पिछला": "pichla", "पिछले": "pichla", "रोको": "roko", "रोक": "rok", "बदलो": "badlo",
    "दूसरा": "dusra", "पहले": "pehle", "वाला": "wala", "वापस": "wapas", "फिर": "phir", "से": "se", "दें": "de",
    "देना": "dena", "दीजिये": "dijiye", "लेना": "lena", "ना": "na", "बहुत": "bahut", "पॉज़": "pause", "पॉज": "pause",
    "रिज़्यूम": "resume", "नेक्स्ट": "next", "सॉन्ग": "song",
    # small words
    "का": "ka", "की": "ki", "के": "ke", "को": "ko", "में": "mein", "मे": "me", "पे": "pe", "पर": "par", "है": "hai",
    "हैं": "hain", "क्या": "kya", "कितना": "kitna", "कितनी": "kitni", "कैसा": "kaisa", "कैसी": "kaisi", "थोड़ा": "thoda",
    "थोड़ी": "thodi", "ज़रा": "zara", "जरा": "zara", "प्लीज़": "please", "प्लीज": "please", "भाई": "bhai", "यार": "yaar",
    "मेरा": "mera", "मेरी": "meri", "मेरे": "mere", "मुझे": "mujhe", "सब": "sab", "सारे": "saare", "और": "aur",
    "होगी": "hogi", "होगा": "hoga", "बाहर": "bahar", "अंदर": "andar", "एडिथ": "edith", "सेट": "set", "कैंसल": "cancel",
    # 2.4: briefing, to-dos, study, files, laptop
    "गुड": "good", "मॉर्निंग": "morning", "मोर्निंग": "morning", "नाइट": "night", "सुप्रभात": "suprabhat", "शुभ": "shubh",
    "रात्रि": "ratri", "प्लान": "plan", "बैटरी": "battery", "चार्ज": "charge", "चार्जिंग": "charging", "ब्राइटनेस": "brightness",
    "रोशनी": "roshni", "लिस्ट": "list", "सूची": "list", "डाल": "daal", "डालो": "daalo", "लिख": "likh", "लिखो": "likho",
    "फाइल": "file", "फ़ाइल": "file", "फाइलें": "files", "कहां": "kahan", "कहाँ": "kahan", "कहा": "kaha", "किधर": "kidhar",
    "नोट्स": "notes", "रिज्यूमे": "resume", "रिज़्यूमे": "resume", "असाइनमेंट": "assignment", "पीडीएफ": "pdf",
    "पढ़ाई": "padhai", "पढाई": "padhai", "पढ़ा": "padha", "पढ़ो": "padho", "स्टडी": "study", "मोड": "mode", "सेशन": "session",
    "शुरू": "shuru", "खत्म": "khatam", "ख़त्म": "khatam", "ब्रेक": "break", "ऐड": "add", "एड": "add", "हो": "ho",
    "गया": "gaya", "गई": "gayi", "गयी": "gayi", "समझाओ": "samjhao", "समझा": "samjha", "कॉपी": "copy", "किया": "kiya",
    "हुआ": "hua", "जो": "jo", "वो": "wo", "तारीख": "tarikh", "तारीख़": "tarikh", "दिन": "din", "बचे": "bache", "बाकी": "baaki",
    "बाक़ी": "baaki", "टाइम": "time", "समय": "samay", "कौन": "kaun", "सा": "sa", "कौनसा": "kaunsa", "कौनसी": "kaunsi",
    "प्रतिशत": "pratishat", "परसेंट": "percent", "हर": "har", "पानी": "paani", "पीने": "peene", "रोज़": "roz", "रोज": "roz",
    "टॉस": "toss", "सिक्का": "sikka", "उछालो": "uchhalo", "हाल": "haal", "चल": "chal", "रहा": "raha", "रही": "rahi",
    "ठीक": "theek", "वाली": "wali", "वाले": "wale", "मत": "mat", "स्टेटस": "status", "रिपोर्ट": "report", "करना": "karna",
    "मैंने": "maine", "कितने": "kitne", "किलो": "kilo", "मीटर": "meter", "सेंटीमीटर": "cm", "फुट": "feet", "इंच": "inch",
    "जोड़ो": "jodo", "गुना": "guna", "भाग": "bhag", "बजे हैं": "baje hain",
    # number words
    "एक": "ek", "तीन": "teen", "चार": "char", "पांच": "paanch", "पाँच": "paanch", "छह": "chhe", "छः": "chhe",
    "सात": "saat", "आठ": "aath", "नौ": "nau", "दस": "das", "पंद्रह": "pandrah", "बीस": "bees", "पच्चीस": "pachees",
    "तीस": "tees", "चालीस": "chalis", "पचास": "pachaas", "साठ": "saath",
}
_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_DEVANAGARI = re.compile(r"[\u0900-\u097F]")


def _norm(word):
    """Same spelling whichever way the nukta or chandrabindu was typed."""
    word = unicodedata.normalize("NFD", word).replace("\u093c", "")
    return unicodedata.normalize("NFC", word).replace("\u0901", "\u0902")


_LOOKUP = {_norm(k): v for k, v in _WORDS.items()}


def has_devanagari(text):
    return bool(_DEVANAGARI.search(text))


def to_roman(text):
    if not has_devanagari(text):
        return text
    text = text.translate(_DIGITS).replace("।", " ").replace("॥", " ")
    out = []
    for token in re.split(r"(\s+|[,?!.:;\"'])", text):
        out.append(_LOOKUP.get(_norm(token), token) if has_devanagari(token) else token)
    return "".join(out)


# ------------------------------------------------------------------ EDITH speaks as a woman
# In Hindi a verb or adjective about "I" changes with the speaker: "main kar sakti hoon" (her), not "kar sakta hoon".
# Small local models default to the masculine forms, so her answers pass through this as a safety net. It only
# changes forms that can only be about "I": "<word ending in a> hoon" (sakta hoon -> sakti hoon, raha hoon -> rahi
# hoon, accha hoon -> acchi hoon) and the "-unga" future (karunga -> karungi). "Aap kar sakte hain", "wo gaya" and
# everything in code blocks stay exactly as they are.
_SHE_KEEP = {"mata", "pita", "beta", "neta", "data", "pata", "sita", "gita", "kavita", "india", "bharata", "papa",
             "mama", "chacha", "dada", "nana", "bhaiya", "raja", "yoga", "java", "extra", "media", "area", "idea"}
_SHE_NOW = re.compile(r"\b([A-Za-z]{2,}[aA])(\s+)(hoon|hun|hu|hoo|hoon?)\b", re.I)
_SHE_WILL = re.compile(r"\b([A-Za-z]+?)(u|oo)(nga|ngaa)\b", re.I)
_DEV = "\u0900-\u0963\u0966-\u097F"                      # Devanagari letters and signs, not the full stop । or ॥
_SHE_NOW_HI = re.compile(rf"([{_DEV}]+)ा(\s+)(हूँ|हूं|हू)(?![{_DEV}])")
_SHE_WILL_HI = re.compile(rf"([{_DEV}]+?)(ूँ|ूं|ुं|ू|ऊँ|ऊं|ऊ)गा(?![{_DEV}])")


def _she_now(m):
    word = m.group(1)
    if word.lower() in _SHE_KEEP or word.lower().endswith("ika"):
        return m.group(0)
    return word[:-1] + ("I" if word[-1] == "A" else "i") + m.group(2) + m.group(3)


def _she_will(m):
    end = m.group(3)
    return m.group(1) + m.group(2) + ("NGI" if end.isupper() else "ngi")


def feminine(text, in_code=False):
    """Her own words about herself, in the feminine (outside ``` code blocks)."""
    parts = (text or "").split("```")
    for i, part in enumerate(parts):
        if (i % 2 == 1) != in_code:                   # inside a code block
            continue
        part = _SHE_NOW.sub(_she_now, part)
        part = _SHE_WILL.sub(_she_will, part)
        part = _SHE_NOW_HI.sub(lambda m: m.group(1) + "ी" + m.group(2) + m.group(3)
                               if not m.group(1).endswith("िक") else m.group(0), part)
        part = _SHE_WILL_HI.sub(lambda m: m.group(1) + m.group(2) + "गी", part)
        parts[i] = part
    return "```".join(parts)


class FeminineStream:
    """feminine() for an answer that arrives in pieces: the last two words wait for the next piece, because
    "sakta" might be followed by "hoon". The changes never alter lengths, so the cut stays in the right place."""

    def __init__(self):
        self.buf, self.in_code = "", False

    def feed(self, piece):
        self.buf += piece
        gaps = [m.start() for m in re.finditer(r"\s+", self.buf)]
        if len(gaps) < 2:
            return ""
        fixed = feminine(self.buf, self.in_code)
        out, self.buf = fixed[:gaps[-2]], fixed[gaps[-2]:]
        if out.count("```") % 2:
            self.in_code = not self.in_code
        return out

    def flush(self):
        out, self.buf = feminine(self.buf, self.in_code), ""
        return out
