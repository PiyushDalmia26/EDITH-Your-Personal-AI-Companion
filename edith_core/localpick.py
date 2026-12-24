"""Auto mode for the local brain: pick the best downloaded model for each message.

Four jobs: everyday chat, coding, maths and reasoning, and pictures. EDITH reads the message (and any
attached file names), decides which job it is, and uses the model for that job. You can choose the model
for each job in Brains; anything left on "EDITH decides" is guessed from the model's name and abilities
(for example "coder" models for coding, models that can see for pictures, small fast models for chat).

Everything here is instant and offline: it's word matching, not another AI call.
"""
import re

from . import providers

JOBS = ("chat", "code", "reason", "vision")
JOB_NAMES = {"chat": "everyday chat", "code": "coding", "reason": "maths and reasoning", "vision": "pictures"}

_CODER = re.compile(r"coder|codellama|codegemma|starcoder|codestral|devstral|granite-code|codeqwen|deepseek-coder|(?:^|[-_:])code(?:$|[-_:])")
_REASONER = re.compile(r"(?:^|[-_:.])r1\b|deepseek-r1|qwq|reason|math|magistral|phi4|deepscaler|openthinker|exaone-deep|cogito")
_READER = re.compile(r"qwen[\d.]*-?vl")
_SEER = re.compile(r"(?:^|[-_:])vl\b|-vl|vision|llava|moondream|minicpm-v|bakllava|gemma3|granite3\.2-vision")
_SEE_ONLY = re.compile(r"(?:^|[-_:])vl\b|-vl|vision|llava|moondream|minicpm-v|bakllava")   # made mainly for pictures
_EMBED = re.compile(r"embed|bge-|nomic|mxbai|all-minilm|snowflake-arctic-embed")


def params_of(model):
    """Billions of parameters, from the label Ollama gives ("llama3.2:3b (3.2B)") or the tag ("7b")."""
    text = f"{model.get('label', '')} {model.get('id', '')}".lower()
    m = re.search(r"\((\d+(?:\.\d+)?)\s*b\)", text) or re.search(r"[:\-_](\d+(?:\.\d+)?)b\b", text)
    if m:
        return float(m.group(1))
    m = re.search(r"\((\d+(?:\.\d+)?)\s*m\)", text) or re.search(r"[:\-_](\d+)m\b", text)
    return float(m.group(1)) / 1000 if m else 4.0


def _caps(model_id):
    try:
        return providers.ollama_capabilities(model_id)
    except Exception:
        return set()


def score(job, model_id, caps, size, weight=True):
    """How well a model suits a job (higher is better), or None if it can't do it at all.
    weight=False judges skill only (who solves better), not how heavy the model is to run."""
    name = model_id.lower()
    if _EMBED.search(name) or (caps and "completion" not in caps and "vision" not in caps):
        return None                       # embedding models can't chat
    big = -5.0 if size > 14 else 0.0      # too slow for a 16 GB laptop, use only if there's nothing else
    coder, reasoner, thinks = bool(_CODER.search(name)), bool(_REASONER.search(name)), "thinking" in caps
    if job == "vision":
        if "vision" not in caps:
            return None
        reader = 2 if _READER.search(name) else 0      # Qwen-VL models read printed text and maths far better
        return 5 + (2 if _SEER.search(name) or reader else 0) + reader + (0 if thinks else 1) + size * 0.05 + big
    # A picture model (qwen3-vl, llava...) carries a big picture part: heavier to load, and better kept free to read
    # pictures and be unloaded after. For text jobs, a text model of the same kind wins. (Models built to do both,
    # like qwen3.5 or gemma3, aren't held back.)
    seer = 1.0 if weight and "vision" in caps and _SEE_ONLY.search(name) else 0.0
    if job == "code":
        return (10 if coder else 2 if (thinks or "tools" in caps) else 1) + size * 0.1 - seer + big
    if job == "reason":
        if coder:
            return 0.5 + size * 0.05 - seer + big
        return (10 if reasoner else 6 if thinks else 1) + size * 0.1 - seer + big
    # everyday chat: a general model that answers quickly
    if coder or (reasoner and not thinks):
        return 0.5 + big
    quick = 5 - size * 0.3 + (1 if size >= 2.5 else -1 if size < 1.5 else 0) - (0.5 if thinks else 0) - \
        (0.3 if "vision" in caps else 0)        # a text-only model is lighter for plain chat
    return quick + big


def installed():
    return providers.ollama_models()


def solves_better(model_id, than, models):
    """True if `model_id` is better at maths and problems than `than` (used before handing it a picture's question)."""
    sizes = {m["id"]: params_of(m) for m in models}
    a = score("reason", model_id, _caps(model_id), sizes.get(model_id, 4.0), weight=False)
    b = score("reason", than, _caps(than), sizes.get(than, 4.0), weight=False)
    return a is not None and (b is None or a > b)


def suggestions(models):
    """EDITH's own guess of the best model for each job, from the downloaded models."""
    out = {}
    info = [(m["id"], _caps(m["id"]), params_of(m)) for m in models]
    for job in JOBS:
        best, best_score = None, None
        for model_id, caps, size in info:
            s = score(job, model_id, caps, size)
            if s is not None and (best_score is None or s > best_score):
                best, best_score = model_id, s
        out[job] = best
    return out


def roles(settings, models=None):
    """{job: {"chosen": what the user picked ("" = EDITH decides), "model": the model that will be used}}."""
    models = installed() if models is None else models
    ids = [m["id"] for m in models]
    chosen = (settings or {}).get("local_roles") or {}
    guess = suggestions(models)
    out = {}
    for job in JOBS:
        mine = chosen.get(job) or ""
        use = mine if mine in ids else guess.get(job)
        if job != "vision" and not use and ids:
            use = ids[0]
        out[job] = {"chosen": mine if mine in ids else "", "model": use, "guess": guess.get(job)}
    return out


# ----------------------------------------------------------------------------- what kind of job is this message?

_CODE_STRONG = re.compile(
    r"```|\b(?:python|java|javascript|typescript|golang|rust|kotlin|"
    r"swift|php|ruby|html|css|sql|mysql|bash|powershell|verilog|vhdl|compile|compiler|compilation|"
    r"syntax error|traceback|stack trace|segmentation fault|runtime error|leetcode|codeforces|codechef|hackerrank|dsa|"
    r"data structures?|linked list|binary tree|binary search|hash ?map|recursion|recursive|regex|github|npm|"
    r"pip install|react|flask|django|node\.?js|frontend|backend|time complexity|big o|sorting algorithm|bubble sort|"
    r"merge sort|quick sort|oops|pointer|pointers|function call|website banao|app banao|code likho|program likho)\b"
    r"|(?<![a-z])(?:c\+\+|c#|cpp)(?![a-z])|\b(?:def|class)\s+\w+\s*[(:]|#include|console\.log|printf\s*\(|cout\s*<<|"
    r"public static void|import \w+|=>|!=|=="
    r"|\bgit\s+(?:rebase|commit|push|pull|merge|clone|branch|checkout|stash|init|add|log|reset|status)\b"
    r"|\b(?:type|value|name|syntax|index|key|attribute|import|modulenotfound|zerodivision|indentation|runtime|reference|"
    r"filenotfound|recursion|overflow|assertion|unboundlocal|permission)error\b"
    r"|\b(?:nullpointer|arrayindexoutofbounds|classcast|illegalargument|numberformat|concurrentmodification)exception\b")
# "code", "coding", "program": about code only when you ask for something with it ("code likho", "fix my code",
# "mera code chal nahi raha"). A joke or a story that just mentions coding is chat.
_CODE_TOPIC = re.compile(r"\b(?:code|coding|codes|coded|program|programs|programming|programme|debug|debugging)\b")
_CODE_ASK = re.compile(r"\b(?:write|writing|likho|likh do|likhna|likhke|bana do|banao|banana|fix|fixing|debug|explain|"
                       r"samjhao|review|optimi[sz]e|refactor|convert|implement|implementing|compile|run|running|error|errors|"
                       r"bug|bugs|issue|output|not working|doesn'?t work|isn'?t working|chal nahi raha|nahi chal raha|"
                       r"kaam nahi kar raha|help me|help with|how (?:do|to|can)|kaise|what(?:'s| is) wrong|in (?:c|python|java)|"
                       r"complete|correct|improve|check)\b")
_CHATTY = re.compile(r"\b(?:roast|roaster|roasting|joke|jokes|mazak|mazaak|majak|sarcasm|sarcastic|lol|lmao|haha+|hehe+|funny|tease|"
                     r"meme|memes|pagal|bakwas|burnt out|burned out|burnout|burn out|story|kahani|shayari|poem|rap|"
                     r"thak gaya|thak gayi|thak gaye|thaka hua|thaki hui|pak gaya|pak gayi|bored|bore ho|tired|exhausted|"
                     r"stressed|tension|vent|motivate|motivation|cheer me up|mood off|sunao)\b|😂|🤣|😅|😆|😜|😭|🥲|😩")
# A quick explanation ("what is", "difference between", "in 2 lines", "no code needed") goes to the fast chat brain:
# thinking brains are for real work, code to write or fix, or a problem with numbers to solve.
_LIGHT = re.compile(
    r"\b(?:explain|explanation|what is|what are|what's|whats|what does|meaning of|define|definition|difference between|"
    r"differences between|diff between|difference of|compare|comparison|vs|versus|kya hota hai|kya hai|kya hote hain|"
    r"kya hoti hai|kya fark|kya farak|matlab|samjhao|samjha do|samjhaiye|tell me about|overview|summary|summari[sz]e|"
    r"in short|briefly|brief|short answer|in (?:\d+|one|two|three|four|five|a few) (?:simple |short |easy )?"
    r"(?:lines?|words?|sentences?|points?)|one[- ]liner|simple words|simple language|easy words|eli5|no code|"
    r"without code|code (?:mat|nahi|na)|why is|why are|why do|why does|how does|how do|when to use|when should i use|"
    r"pros and cons|advantages|disadvantages|uses of|use of|examples? of|formula (?:for|of)|ka formula|formula kya|"
    r"which is better|which one is better|is it better)\b")
_CODE_WORK = re.compile(
    r"\b(?:write|writing|likho|likh do|likhna|banao|bana do|build|create|make (?:a|an|me|my)|implement|fix|debug|"
    r"error|errors|bug|bugs|traceback|exception|not working|doesn'?t work|isn'?t working|chal nahi raha|nahi chal raha|"
    r"kaam nahi kar raha|optimi[sz]e|refactor|convert|complete (?:the|this|my)|code for|program for|program to|"
    r"script (?:to|that|for)|function (?:to|that|for)|output of|predict the output|dry run|this code|my code|"
    r"the following|below code|above code|is code|ye code|yeh code)\b")
_MATH_WORK = re.compile(
    r"\b(?:solve|solving|prove|derive|calculate|find|evaluate|integrate|differentiate|simplify|how many|maximi[sz]e|"
    r"minimi[sz]e|numerical|numericals|hal karo|nikalo|compute|determine|jee|neet|olympiad|question|ques|q\d+)\b")
_CODE_WEAK = re.compile(r"\b(function|loop|array|variable|bug|error|errors|output|class|object|string|integer|algorithm|"
                        r"complexity|terminal|install|library|module|arduino|sketch|exception|crash|crashes|script|api|json|git)\b")
_CODE_FILE = re.compile(r'<file name="[^"]+\.(?:py|ipynb|js|mjs|ts|tsx|jsx|java|c|cpp|cc|h|hpp|cs|go|rs|kt|swift|php|rb|'
                        r'html?|css|sql|sh|ps1|bat|ino|v|vhd|m|r|dart|lua|pl)"')
_REASON_STRONG = re.compile(
    r"\b(?:solve|solving|prove|proof|derive|derivation|integrate|integration|integral|differentiate|differentiation|"
    r"derivative|limits?|equations?|quadratic|polynomial|matrix|matrices|determinant|eigen\w*|probability|permutations?|"
    r"combinations?|theorem|numericals?|jee|neet|olympiad|kinematics|projectile|velocity|acceleration|torque|momentum|"
    r"friction|thermodynamics|entropy|kvl|kcl|thevenin|norton|laplace|fourier|z-transform|transfer function|"
    r"logic puzzle|riddle|puzzle|step by step|step-by-step|how many ways|maximi[sz]e|minimi[sz]e|optimi[sz]ation|"
    r"trigonometry|calculus|algebra|geometry|vectors?|complex numbers?|binomial|arithmetic progression|geometric progression|"
    r"hal karo|solve karo|sawal|prashn|ganit|stoichiometry|moles?|reasoning question|aptitude)\b")
_REASON_WEAK = re.compile(r"\b(?:maths?|physics|chemistry|calculate|find the value|how much|how many|why does|prove that|"
                          r"formula|ratio|percentage|average|area|volume|speed|distance|work done|current|voltage|resistance)\b")
_QUANTITY = re.compile(r"\d\s*(?:m/s²?|m/s2|km/h|kmph|kg|newtons?|joules?|watts?|volts?|amps?|ohms?|ω|degrees?|°|hz|mol|"
                       r"cm|mm|km|m|s|sec|seconds?|n|j|w|v|a|ma|kw|kwh|rpm|atm|pa|k)\b")
_ASK_VALUE = re.compile(r"\b(?:find|calculate|determine|compute|evaluate|what is the|what will be|how long|how far|how fast|"
                        r"kitna|kitni|kitne|nikalo|batao)\b")
_MATH_SIGNS = re.compile(r"\d\s*[x×*/^]\s*\d|[a-z]\s*\^\s*\d|√|∫|∑|π|dy/dx|d/dx|=\s*0\b|\bf\(x\)|\b(?:sin|cos|tan|log|ln)\s*\(?\w")


_LATEX = re.compile(r"\\(?:frac|dfrac|sqrt|int|iint|oint|sum|prod|lim|left|right|mathbb|mathrm|cdot|times|infty|leq?|geq?|"
                    r"neq|alpha|beta|gamma|delta|theta|lambda|mu|sigma|omega|pi|sin|cos|tan|log|ln|exp|in|to|vec|hat|"
                    r"partial|nabla|pm|approx|equiv|boxed|text|quad)(?![a-zA-Z])")


def _kind(text, has_images=False):
    if has_images:
        return "vision", "it has a picture"
    # maths written in LaTeX ($\frac{e+1}{e}$, \sqrt{2}) is maths, not code, however many { } it has
    latex = len(_LATEX.findall(text or ""))
    plain = re.sub(r"\$\$.*?\$\$|\$[^$\n]*\$?", " ", text or "", flags=re.S) if "```" not in (text or "") else (text or "")
    plain = _LATEX.sub(" ", plain)
    low = plain.lower()
    files_code = 3 if _CODE_FILE.search(text or "") else 0
    strong = len(_CODE_STRONG.findall(low))
    topic = len(_CODE_TOPIC.findall(low))
    asking = bool(_CODE_ASK.search(low))
    code_lines = len(re.findall(r"[;{}]\s*$", plain, re.M))
    real = strong or files_code or code_lines >= 2           # code itself, a language, an error name...
    if _CHATTY.search(low) and not real:
        topic = 0                                            # "roast me, I coded all day": chat
    code = min(6, 2 * strong + (2 if asking or real else 1) * topic) + min(2, len(_CODE_WEAK.findall(low))) + files_code
    if code_lines >= 2:
        code += 3
    weak = min(2, len(_REASON_WEAK.findall(low)))
    signs = min(2, len(_MATH_SIGNS.findall(low))) + min(4, latex)
    word_problem = bool(_QUANTITY.search(low) and _ASK_VALUE.search(low))
    if _CHATTY.search(low) and not (_REASON_STRONG.search(low) or signs or word_problem or re.search(r"\d", low)):
        weak = 0                        # "physics ke formulas se burnt out ho gaya, joke sunao": chat
    reason = min(6, 2 * len(_REASON_STRONG.findall(low))) + weak + signs
    if word_problem:
        reason += 2                     # a word problem: numbers with units and "find ..."
    light = bool(_LIGHT.search(low))
    if code >= 2 and code >= reason:
        has_code = "```" in (text or "") or code_lines >= 2 or files_code or re.search(
            r"\b(?:def|class)\s+\w+\s*[(:]|#include|console\.log|printf\s*\(|cout\s*<<|public static void|=>|"
            r"\w+error\b|\w+exception\b", low)
        if light and not has_code and not _CODE_WORK.search(low):
            return "chat", "a quick explanation"      # "list vs tuple in 2 lines, no code needed": no thinking
        return "code", "it's about code"
    if reason >= 2:
        if light and not (signs or word_problem or _MATH_WORK.search(low) or re.search(r"\d", low)):
            return "chat", "a quick explanation"      # "what is the formula for kinetic energy"
        return "reason", "it's maths or a problem to solve"
    return "chat", ""


# ----------------------------------------------------------------------------- pictures: look, or read and solve?

_SOLVE = re.compile(
    r"\b(?:solve|solves|solving|solution|solutions|answer|answers|find|calculate|evaluate|determine|prove|derive|"
    r"integrate|differentiate|simplify|question|questions|ques|problem|problems|sum|sums|numerical|numericals|q\.?\s?\d+|"
    r"jee|neet|advanced|adv|mains|olympiad|exam|paper|homework|assignment|worksheet|mcq|mcqs|option|options|correct|"
    r"kitna|kitni|kitne|kya hoga|hal|nikalo|uttar|sawal|prashn|debug|fix|error|bug|output|code|program)\b")
_LOOK = re.compile(
    r"\b(?:describe|who|identify|caption|translate|read|see|photo|pic|selfie|outfit|wearing|look like|looks|plant|tree|"
    r"flower|animal|dog|cat|bird|food|dish|recipe|place|where is|which (?:place|city|car|bike|phone|bird|brand)|"
    r"rate|kaisa|kaisi|kaun|dikh)\b")
_BLOCKS = re.compile(r"<(file|clipboard|picture_text)\b[^>]*>.*?</\1>|^\[[^\]\n]{0,200}\]\s*", re.S | re.M)


def user_words(text):
    """What the user typed, without the files, clipboard or notes EDITH added to the message."""
    return _BLOCKS.sub(" ", text or "").strip()


def picture_task(text):
    """For a message with a picture: "solve" (read the question out, then a better brain solves it),
    "look" (the seeing model answers about the picture itself), or "maybe" (let the reader decide)."""
    words = user_words(text)
    low = words.lower()
    if _SOLVE.search(low) or _kind(words)[0] in ("code", "reason"):
        return "solve"
    if _LOOK.search(low) or len(low.split()) > 8:
        return "look"
    return "maybe"


def solver_job(text):
    """Which brain should solve a question read from a picture: "code" only for real code (a code block, or code
    with no maths in it); a maths question written in LaTeX always goes to the maths brain."""
    if "```" not in (text or "") and (_LATEX.search(text or "") or "$" in (text or "")):
        return "reason"
    return "code" if _kind(text)[0] == "code" else "reason"


def unread_picture(message):
    """True if the message has a picture that no model has read out yet."""
    return bool(message.get("images")) and "<picture_text" not in (message.get("content") or "")


_FOLLOW_UP = re.compile(r"\b(?:it|its|this|that|these|those|above|same|again|more|next|step|steps|part|line|lines|now|also|why|"
                        r"how|what about|instead|faster|shorter|simpler|explain|comments?|ise|isko|isme|iska|yeh|ye|wo|usko|uska|"
                        r"phir|ab|dobara|wala|wali|samjhao|aur)\b")


def classify(messages):
    """(job, why) for the newest user message. A short follow-up ("now make it faster") stays with the same
    kind of brain as the question before it, and pictures earlier in the chat keep a model that can see."""
    if not messages:
        return "chat", ""
    last = messages[-1]
    job, why = _kind(last.get("content", ""), unread_picture(last))
    if job != "chat":
        return job, why
    if any(unread_picture(m) for m in messages[-6:] if m.get("role") == "user"):
        return "vision", "the chat has a picture in it"
    users = [m for m in messages[:-1] if m.get("role") == "user"]
    text = (last.get("content") or "").lower()
    if users and len(text.split()) <= 10 and _FOLLOW_UP.search(text):
        prev, _ = _kind(users[-1].get("content", ""), unread_picture(users[-1]))
        if prev in ("code", "reason"):
            return prev, "a follow-up to the last question"
    return "chat", ""


def pick(messages, settings, models=None):
    """(model, job) to answer with in Auto mode."""
    models = installed() if models is None else models
    if not models:
        return "", "chat"
    job, _ = classify(messages)
    r = roles(settings, models)
    model = r[job]["model"] or r["chat"]["model"] or models[0]["id"]
    if job == "chat" and not r["chat"]["chosen"] and messages and _HINGLISH_WORDS.search(
            (user_words(messages[-1].get("content") or "")).lower()):
        model = hindi_chat_model(models) or model     # Hinglish: a model trained on more Hindi writes it better
    return model, job


# Families trained on much more Hindi than llama3.2: for Hinglish chat, one of these is used when it's downloaded.
_HINDI_FAMILIES = [r"hindi|hinglish|indic|sarvam|airavata|bharat|nanda",       # made for Hindi: first choice
                   r"^gemma3[:\-]", r"^qwen2\.5[:\-](?!.*coder)", r"^qwen3[:\-].*instruct", r"^gemma2[:\-]", r"^aya"]
_HINGLISH_WORDS = re.compile(r"[\u0900-\u097F]|\b(?:hai|hain|hoon|kya|kyun|kaise|nahi|nahin|mujhe|tum|tumhe|tumhara|"
                             r"tumhari|aap|yaar|bhai|karo|kar|batao|bata|kaisa|kaisi|accha|achha|thoda|bahut|kuch|"
                             r"karna|chahiye|matlab|samjhao|kal|aaj|abhi|padhai|padh|exam|dimag|dil|wala|wali)\b")


def is_hinglish(text):
    """Hindi or Hinglish words in a message (two or more, or any Devanagari)."""
    t = (text or "").lower()
    return bool(re.search(r"[\u0900-\u097F]", t)) or len(_HINGLISH_WORDS.findall(t)) >= 2


def hindi_chat_model(models):
    """The best downloaded model for Hinglish and Hindi chat (answers without thinking first), or None."""
    for family in _HINDI_FAMILIES:
        for m in sorted(models, key=lambda m: -params_of(m)):
            if _SEE_ONLY.search(m["id"]):
                continue                                   # a picture reader (qwen3-vl...) is never the chat brain
            if re.search(family, m["id"], re.I) and params_of(m) <= 9 and "thinking" not in (_caps(m["id"]) or []):
                return m["id"]
    return None


def best_for(job, settings):
    """The model for one job (used by Chrome tasks, which need the smartest local brain)."""
    try:
        models = installed()
    except providers.ProviderError:
        return ""
    if not models:
        return ""
    r = roles(settings, models)
    return r[job]["model"] or models[0]["id"]
