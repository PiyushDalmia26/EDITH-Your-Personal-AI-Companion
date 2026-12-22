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
    r"```|\b(?:code|coding|codes|program|programs|programming|programme|python|java|javascript|typescript|golang|rust|kotlin|"
    r"swift|php|ruby|html|css|sql|mysql|bash|powershell|verilog|vhdl|debug|debugging|compile|compiler|compilation|"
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
    code = min(6, 2 * len(_CODE_STRONG.findall(low))) + min(2, len(_CODE_WEAK.findall(low))) + files_code
    code_lines = len(re.findall(r"[;{}]\s*$", plain, re.M))
    if code_lines >= 2:
        code += 3
    reason = min(6, 2 * len(_REASON_STRONG.findall(low))) + min(2, len(_REASON_WEAK.findall(low))) + \
        min(2, len(_MATH_SIGNS.findall(low))) + min(4, latex)
    if _QUANTITY.search(low) and _ASK_VALUE.search(low):
        reason += 2                     # a word problem: numbers with units and "find ..."
    if code >= 2 and code >= reason:
        return "code", "it's about code"
    if reason >= 2:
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
    return model, job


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
