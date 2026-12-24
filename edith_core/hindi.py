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


# ---- her own sentences: "Main ... share karta." -> "share karti" (only where she, "main"/"मैं", is the subject)
_FP_LEAD = r"(?:(?:aur|to|toh|lekin|par|magar|phir|fir|tab|ab|haan|han|nahi|bas|agar|jab|kyunki|isliye|aur phir)\s+)?"
_FP_START = re.compile(r"^\s*" + _FP_LEAD + r"(?:main|mai|mein)\s+(?=\S)", re.I)
_FP_START_HI = re.compile(r"^\s*(?:(?:और|तो|लेकिन|पर|फिर|अब|हाँ|बस|अगर|जब|क्योंकि)\s+)?मैं\s+")
_CLAUSE_END = re.compile(r"[,;:.!?।॥\n]|\s[-–—]\s")
_SENTENCE_JOIN = re.compile(r"\s+(?:aur|lekin|magar|par|phir|fir|kyunki|और|लेकिन|पर|फिर|क्योंकि)\s+", re.I)
_OTHER_SUBJECT = {"tum", "tu", "aap", "woh", "wo", "vo", "ve", "ye", "yeh", "hum", "sab", "koi", "log", "tumhara", "tumhari",
                  "tumhare", "aapka", "aapki", "aapke", "uska", "uski", "uske", "unka", "unki", "unke", "iska", "iski", "iske",
                  "mera", "meri", "mere", "mujhe", "mujhko", "maine", "tumhe", "tumko", "aapko", "usko", "use", "unhe",
                  "तुम", "तू", "आप", "वह", "वो", "ये", "यह", "हम", "सब", "कोई", "मेरा", "मेरी", "मेरे", "मुझे", "मैंने", "तुम्हें",
                  "तुम्हारा", "तुम्हारी", "उसका", "उसकी", "उनका", "उनकी"}
_HINDI_MARK = re.compile(r"\b(?:ko|ka|ki|ke|se|mein|nahi|nahin|hoon|tha|aur|bhi|bahut|kuch|tumhe|tumhari|tumhara|tumhare|apna|"
                         r"apni|ek|roz|kal|aaj|abhi|sab|kar|karke|liye|saath|ya|toh|to|hi|kya|ab|phir|bas|thoda|zaroor)\b", re.I)
_THAT = re.compile(r"\s(?:ki|kee|कि)\s")
_THAT_SUBJECT = {"laptop", "phone", "computer", "pc", "system", "internet", "wifi", "yeh", "ye", "woh", "wo", "aaj", "kal",
                 "sab", "isme", "ismein", "usme", "yahan", "wahan", "ab", "लैपटॉप", "फोन", "फ़ोन", "यह", "वह", "ये", "वो",
                 "आज", "कल", "सब", "इसमें", "यहाँ", "वहाँ", "अब"}
_ENGLISH_AFTER = re.compile(r"^(?:is|was|are|were|has|had|will|can|the|a|an|of|and|for|to|in|on|with)\b", re.I)
_IS_HAI = re.compile(r"(?:^|\s)(?:hai|hain|है|हैं)(?=\s|$|[,.!?।])", re.I)
_EN_AFTER_MAIN = {"problem", "reason", "point", "idea", "menu", "page", "feature", "features", "screen", "thing", "things",
                  "difference", "goal", "file", "files", "topic", "character", "part", "road", "door", "course", "task",
                  "issue", "focus", "function", "method", "window", "branch", "memory", "event", "street", "gate", "steps",
                  "step", "aim", "advantage", "benefit", "concept", "takeaway", "dish", "character", "role", "theme"}
# words that change with her, wherever they sit at the end of her clause
_SHE_FORMS = {"tha", "thaa", "raha", "rahaa", "gaya", "gayaa", "aaya", "aya", "chala", "baitha", "utha", "soya", "ruka",
              "pahuncha", "gira", "hua", "huaa", "chuka", "saka", "sakta", "paaya", "paya", "laga", "wala", "waala", "akela",
              "thaka", "khada", "jaata", "jata", "aata", "ata", "hota", "rehta", "rahta", "deta", "leta", "karta", "paata"}
_SHE_FORMS_HI = {"था", "रहा", "गया", "आया", "चला", "बैठा", "उठा", "सोया", "रुका", "पहुँचा", "पहुंचा", "गिरा", "हुआ", "चुका",
                 "सका", "सकता", "पाया", "लगा", "वाला", "अकेला", "थका", "खड़ा", "जाता", "आता", "होता", "रहता", "देता",
                 "लेता", "करता", "पाता"}
_AUX = {"tha", "thaa", "thi", "hoon", "hun", "hu", "रहा", "था", "थी", "हूँ", "हूं", "हू"}
_TA_KEEP = {"data", "beta", "meta", "delta", "quota", "pasta", "vista", "iota", "rota", "zeta", "theta", "pata", "rasta",
            "raasta", "sasta", "bata", "mata", "pita", "neta", "sita", "gita", "geeta", "seeta", "kavita", "lata", "kata",
            "gupta", "mehta", "dutta", "kolkata", "calcutta", "jakarta", "atlanta", "toyota", "costa", "fiesta", "kurta",
            "chhata", "chata", "rishta", "nashta", "naashta", "khaata", "vaasta", "vasta", "pyaasa", "ata", "eta"}
_TA_KEEP_HI = {"पता", "रास्ता", "नाश्ता", "रिश्ता", "माता", "पिता", "नेता", "सीता", "गीता", "कविता", "लता", "छाता", "कुर्ता",
               "कोलकाता", "गुप्ता", "मेहता", "दाता", "वास्ता", "सस्ता"}


def _flip_word(w):
    """sakta -> sakti, tha -> thi, hua -> hui, था -> थी, हुआ -> हुई (always the same length)."""
    low = w.lower()
    if low in ("hua", "huaa"):
        return w[:2] + ("I" if w[2].isupper() else "i") + w[3:].replace("a", "i").replace("A", "I")
    if w == "हुआ":
        return "हुई"
    if w.endswith("ा"):
        return w[:-1] + "ी"
    if low.endswith("aa"):
        return w[:-2] + ("II" if w[-1].isupper() else "ii")
    return w[:-1] + ("I" if w[-1].isupper() else "i")


# Hindi verb roots: "<root>ta" (karta, rakhta, bitata) is a verb form that changes with her. Built from roots so a
# verb that isn't written out anywhere here is still caught.
_ROOTS = set("""kar de le ja jaa aa a ho reh rah sak chah dekh sun bol soch samajh jaan maan likh padh parh khel chal ruk
baith uth so kha khaa pee pi gaa ga bana banaa bata bataa bita bitaa sikha sikhaa seekh sikh dikha dikhaa la laa rakh bhej
khol badal chun dhoondh dhundh dhund khareed kharid bech mil bula bulaa pahunch nikal lag chhod chod pakad bhool sambhal
sambhaal sudhar sudhaar nibha nibhaa bacha bachaa chala chalaa baja bajaa suna sunaa mana manaa sula sulaa jaga jagaa saja
sajaa bhar gin ghoom ghum daud tair naha nahaa ro has hans muskura muskuraa dar darr jee ji mar jeet haar jod tod mod khinch
kheench dho pooch puch poochh samjha samjhaa sikhla padha padhaa likhwa karwa karva dilaa dila dhoo de de jud ud ut gir
bachat kama kamaa ganwa bita sota rota hasta lauta laut bhaag bhag chhu chhoo maang mang chun sun pa paa jala jalaa bujha
bujhaa sanbhal pehen pahen utaar utar chadh chadha bigad bigaad sambhaal tal taal nikaal nikal ghabra ghabraa thak jhuk
""".split())
_FIXED = {"tha": 1, "thaa": 1, "raha": 1, "rahaa": 1, "gaya": 1, "gayaa": 1, "aaya": 1, "aya": 1, "chala": 1, "baitha": 1,
          "utha": 1, "soya": 1, "ruka": 1, "pahuncha": 1, "gira": 1, "hua": 1, "huaa": 1, "chuka": 1, "saka": 1, "paaya": 1,
          "paya": 1, "laga": 1, "wala": 1, "waala": 1, "akela": 1, "thaka": 1, "khada": 1, "bhaaga": 1, "bhaga": 1,
          "ghooma": 1, "jaaga": 1, "nikla": 1, "lauta": 1, "mila": 1, "pahunchaa": 1, "bola": 1, "socha": 1}
_ROOTS_HI = set("""कर दे ले जा आ हो रह सक चाह देख सुन बोल सोच समझ जान मान लिख पढ़ खेल चल रुक बैठ उठ सो खा पी गा बना
बता बिता सिखा सीख दिखा ला रख भेज खोल बदल चुन ढूँढ ढूंढ खरीद बेच मिल बुला पहुँच पहुंच निकल लग छोड़ पकड़ भूल संभाल
सुधार बचा चला बजा सुना मना जगा भर घूम दौड़ नहा रो हँस हंस मुस्कुरा डर जी मर जीत हार जोड़ तोड़ धो पूछ""".split())
_FIXED_HI = {"था", "रहा", "गया", "आया", "चला", "बैठा", "उठा", "सोया", "रुका", "पहुँचा", "पहुंचा", "गिरा", "हुआ", "चुका",
             "सका", "पाया", "लगा", "वाला", "अकेला", "थका", "खड़ा", "मिला", "बोला", "सोचा"}
_HAI_WORDS = {"hai", "hain", "है", "हैं"}
_AUX = {"tha", "thaa", "thi", "hoon", "hun", "hu", "raha", "rahi", "था", "थी", "हूँ", "हूं", "हू", "रहा", "रही"}
_DECOR = "\"'“”‘’*_()[]"


def _her_form(core, nxt):
    """Is this word a verb form that should be feminine when she is the subject?"""
    if not core or (nxt or "").strip(_DECOR).lower() in _HAI_WORDS:
        return False                                   # "... hota hai" is about something else
    if _DEVANAGARI.search(core):
        if core in _FIXED_HI:
            return True
        if core.endswith("ता") and core not in _TA_KEEP_HI and len(core) >= 3:
            root = core[:-2]
            return root in _ROOTS_HI or nxt is None or nxt in _AUX
        return False
    if core[0].isupper() and len(core) > 1 and not core.isupper():
        return False                                   # a name: Kolkata, Gupta
    low = core.lower()
    if low in _FIXED:
        return True
    m = re.fullmatch(r"([a-z]+?)(?:ta|taa)", low)
    if not m or low in _TA_KEEP or low in _SHE_KEEP:
        return False
    return m.group(1) in _ROOTS or nxt is None or (nxt or "").lower() in _AUX


def _flip_segment(seg):
    """Every verb form of hers in one piece of her sentence: "share karta" -> "share karti"."""
    words = list(re.finditer(r"\S+", seg))
    out = seg
    for i, w in enumerate(words):
        raw = w.group(0)
        core = raw.strip(_DECOR)
        nxt = words[i + 1].group(0).strip(_DECOR) if i + 1 < len(words) else None
        if _her_form(core, nxt):
            a = w.start() + raw.index(core)
            out = out[:a] + _flip_word(core) + out[a + len(core):]
    return out


_SEGMENT = re.compile(r"(\s*[,;:]\s*|\s+[-–—]\s+|\s+(?:aur|lekin|magar|par|phir|fir|kyunki|kyonki|ki|kee|jab|tab|to|toh|"
                      r"agar|ya|isliye|और|लेकिन|पर|फिर|क्योंकि|कि|जब|तब|तो|अगर|या|इसलिए)\s+)", re.I)
_MAIN = {"main", "mai", "mein", "मैं"}
_PRONOUNS = {"tum", "tu", "aap", "woh", "wo", "vo", "ve", "ye", "yeh", "hum", "sab", "koi", "log", "mujhe", "mujhko", "maine",
             "humne", "tumne", "aapne", "usne", "unhone", "isne", "वह", "वो", "तुम", "तू", "आप", "ये", "यह", "हम", "सब",
             "कोई", "मुझे", "मैंने", "तुमने", "आपने", "उसने"}
_POSSESSIVE = {"mera", "meri", "mere", "tumhara", "tumhari", "tumhare", "aapka", "aapki", "aapke", "uska", "uski", "uske",
               "unka", "unki", "unke", "iska", "iski", "iske", "hamara", "hamari", "hamare", "मेरा", "मेरी", "मेरे",
               "तुम्हारा", "तुम्हारी", "तुम्हारे", "आपका", "आपकी", "आपके", "उसका", "उसकी", "उनका", "उनकी"}
_POSTPOSITION = {"ko", "ke", "ki", "ka", "se", "par", "pe", "mein", "me", "liye", "ne", "tak", "saath", "ko,", "को", "के",
                 "की", "का", "से", "पर", "में", "लिए", "ने", "तक", "साथ"}
_LEAD = {"aur", "to", "toh", "lekin", "par", "magar", "phir", "fir", "tab", "ab", "haan", "han", "nahi", "bas", "agar", "jab",
         "kyunki", "isliye", "acha", "achha", "accha", "theek", "thik", "ok", "okay", "bilkul", "chalo", "hmm", "wah",
         "और", "तो", "लेकिन", "फिर", "अब", "हाँ", "बस", "अगर", "जब", "क्योंकि", "ठीक", "अच्छा", "बिल्कुल", "चलो"}


def _who(seg):
    """Who this piece of a sentence is about: "her" ("main ..."), "other" ("tumhara laptop ...", "woh ..."), or
    None when it doesn't say (then the piece before it decides: "Main ..., aur tips share karta")."""
    words = [w.strip(_DECOR + ".,!?") for w in seg.split()]
    words = [w for w in words if re.search(r"[^\W\d_]", w)]          # no list marks ("-", "•", "1.")
    while words and words[0].lower() in _LEAD and len(words) > 1:
        words = words[1:]
    if not words:
        return None
    first = words[0].lower()
    if first in _MAIN:
        after = words[1].lower() if len(words) > 1 else ""
        if after in _EN_AFTER_MAIN or (not _DEVANAGARI.search(seg) and _ENGLISH_AFTER.match(" ".join(words[1:]))):
            return "other"                             # English: "Main problem is ...", "Main street was ..."
        return "her"
    if first in _PRONOUNS:
        return "other"
    if first in _POSSESSIVE:
        # "tumhari productivity ko badhane ..." is something she does to it; "tumhara laptop garam hota" is the laptop
        return None if any(w.lower() in _POSTPOSITION for w in words[1:4]) else "other"
    return None


def _her_sentence(sentence):
    """One sentence: find the pieces where she is the subject and make their verbs feminine."""
    pieces = _SEGMENT.split(sentence)
    texts, joins = pieces[0::2], pieces[1::2]
    whos = [_who(t) for t in texts]
    if "her" not in whos:
        return sentence
    state, out = None, []
    for k, t in enumerate(texts):
        if whos[k]:
            state = whos[k]
        hai = any(w.strip(_DECOR + ".,!?").lower() in _HAI_WORDS for w in t.split())
        out.append(_flip_segment(t) if state == "her" and not hai else t)
    return out[0] + "".join(j + t for j, t in zip(joins, out[1:]))


def _her_clauses(part):
    """Her sentences, one at a time (a sentence ends at . ! ? । or a new line)."""
    pieces = re.split(r"([.!?।॥]+(?=\s|$)|\n+)", part)
    return "".join(_her_sentence(p) if i % 2 == 0 else p for i, p in enumerate(pieces))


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
        part = _her_clauses(part)
        parts[i] = part
    return "```".join(parts)


class FeminineStream:
    """feminine() for an answer that arrives in pieces. Each sentence waits until it ends (. ! ? । or a new line), so
    the whole sentence is known when it's fixed, including its very last word. A very long sentence with no full stop
    goes out a few words behind, with the start of the sentence kept for context. The changes never alter lengths."""
    LONG = 360
    KEEP_BACK = 6

    def __init__(self):
        self.head, self.buf, self.in_code = "", "", False        # head: this sentence's words already sent

    def feed(self, piece):
        self.buf += piece
        ends = [m.end() for m in re.finditer(r"[.!?।॥]+\s+|\n+", self.buf)]
        if ends:
            return self._send(ends[-1], sentence_done=True)
        if len(self.head) + len(self.buf) > self.LONG:
            gaps = [m.start() for m in re.finditer(r"\s+", self.buf)]
            if len(gaps) > self.KEEP_BACK:
                return self._send(gaps[-self.KEEP_BACK])
        return ""

    def flush(self):
        return self._send(len(self.buf), sentence_done=True)

    def _send(self, cut, sentence_done=False):
        fixed = feminine(self.head + self.buf, self.in_code)
        out = fixed[len(self.head):len(self.head) + cut]
        sent, self.buf = self.buf[:cut], self.buf[cut:]
        head = self.head + sent
        fences = head.count("```")
        if sentence_done:
            if fences % 2:
                self.in_code = not self.in_code
            self.head = ""
        else:
            ends = [m.end() for m in re.finditer(r"[.!?।॥\n]|```", head)]
            keep_from = ends[-1] if ends else 0
            if head[:keep_from].count("```") % 2:
                self.in_code = not self.in_code
            self.head = head[keep_from:]
        return out
