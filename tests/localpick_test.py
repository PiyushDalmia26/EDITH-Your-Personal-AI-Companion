"""Auto mode for the local brain: which job a message is, and which downloaded model does it."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import sys
sys.path.insert(0, _ROOT)
from edith_core import localpick, providers  # noqa: E402

CAPS = {"llama3.2:3b": {"completion", "tools"}, "qwen2.5-coder:7b": {"completion", "tools"}, "qwen3:4b": {"completion", "tools", "thinking"},
        "gemma3:4b": {"completion", "vision"}, "qwen3.5:4b": {"completion", "vision", "tools", "thinking"},
        "deepseek-r1:7b": {"completion", "thinking"}, "nomic-embed-text": {"embedding"}, "llama3.1:70b": {"completion", "tools"},
        "phi4-mini:3.8b": {"completion", "tools"}, "codellama:7b": {"completion"},
        "qwen3-vl:4b": {"completion", "vision", "tools", "thinking"}}
SIZES = {"llama3.2:3b": "3.2B", "qwen2.5-coder:7b": "7.6B", "qwen3:4b": "4.0B", "gemma3:4b": "4.3B", "qwen3.5:4b": "4.7B",
         "deepseek-r1:7b": "7.6B", "nomic-embed-text": "137M", "llama3.1:70b": "70.6B", "phi4-mini:3.8b": "3.8B", "codellama:7b": "6.7B", "qwen3-vl:4b": "4.4B"}
providers.ollama_capabilities = lambda m: CAPS.get(m, {"completion"})
models = lambda *ids: [{"id": i, "label": f"{i} ({SIZES[i]})"} for i in ids]  # noqa: E731
U = lambda t, img=False: {"role": "user", "content": t, "images": [{"mime": "image/png", "data": "x"}] if img else []}  # noqa: E731
A = lambda t: {"role": "assistant", "content": t, "images": []}  # noqa: E731
fails, count = [], 0


def check(name, cond, detail=""):
    global count
    count += 1
    if not cond:
        print(f"FAIL {name}  -> {detail}")
        fails.append(name)


FOUR = models("llama3.2:3b", "qwen2.5-coder:7b", "qwen3:4b", "gemma3:4b")
want = {"chat": "llama3.2:3b", "code": "qwen2.5-coder:7b", "reason": "qwen3:4b", "vision": "gemma3:4b"}
check("four specialists get the right jobs", localpick.suggestions(FOUR) == want, localpick.suggestions(FOUR))
two = localpick.suggestions(models("llama3.2:3b", "qwen3.5:4b"))
check("llama for chat, qwen3.5 for the rest", two == {"chat": "llama3.2:3b", "code": "qwen3.5:4b", "reason": "qwen3.5:4b", "vision": "qwen3.5:4b"}, two)
aarav = localpick.suggestions(models("llama3.2:3b", "qwen3:4b", "qwen3-vl:4b", "gemma3:4b"))
check("a picture model (qwen3-vl) only reads pictures when a text model is there",
      aarav == {"chat": "llama3.2:3b", "code": "qwen3:4b", "reason": "qwen3:4b", "vision": "qwen3-vl:4b"}, aarav)
alone = localpick.suggestions(models("qwen3-vl:4b"))
check("a picture model alone still does every job", set(alone.values()) == {"qwen3-vl:4b"}, alone)
one = localpick.suggestions(models("qwen3.5:4b"))
check("one model does every job", set(one.values()) == {"qwen3.5:4b"}, one)
five = localpick.suggestions(models("llama3.2:3b", "qwen2.5-coder:7b", "deepseek-r1:7b", "qwen3.5:4b", "nomic-embed-text"))
check("reasoning model and no embedding model", five["reason"] == "deepseek-r1:7b" and "nomic-embed-text" not in five.values(), five)
big = localpick.suggestions(models("llama3.2:3b", "llama3.1:70b"))
check("a 70B model isn't picked for chat on a laptop", big["chat"] == "llama3.2:3b", big)
nov = localpick.suggestions(models("llama3.2:3b", "codellama:7b"))
check("no model can see: vision has none", nov["vision"] is None and nov["code"] == "codellama:7b", nov)

JOBS = {
    "chat": ["hi edith", "kya haal hai", "explain photosynthesis", "write an essay on pollution", "tell me a joke", "mujhe motivate karo",
             "what is newton's second law", "physics ki class kab hai", "write a script for my youtube video", "how do i get a gemini api key",
             "what is the capital of india", "best laptop under 60000", "summarize this chapter in 5 points", "translate this to hindi: good morning",
             "write an email to my professor asking for leave", "suggest a movie", "who won the world cup in 2011"],
    "code": ["write a python program to reverse a linked list", "why is my code not working", "fix this:\nint main() {\n  printf(\"hi\")\n  return 0;\n}",
             "ye code chal nahi raha",
             "html page banao with a login form", "arduino code for blinking led", "how to use git rebase", "sql query to find second highest salary",
             "what does this error mean: TypeError: unsupported operand", "write a java class for a bank account",
             '<file name="main.py">\nprint(1)\n</file>\n\nwhat does this do?'],
    "reason": ["solve x^2 - 5x + 6 = 0", "integrate sin(x) dx", "a ball is thrown at 20 m/s at 30 degrees, find the range",
               "prove that root 2 is irrational", "find the thevenin equivalent of this circuit", "ye sawal hal karo: 2x + 3 = 11",
               "how many ways to arrange 5 books", "what is the derivative of x^3 + 2x", "a car accelerates from 0 to 20 m/s in 5 s, find the acceleration",
               "solve this jee question step by step", "probability of getting two heads in three tosses", "find the eigenvalues of this matrix"],
}
for job, msgs in JOBS.items():
    for m in msgs:
        got = localpick.classify([U(m)])[0]
        check(f"{m[:50]!r} is {job}", got == job, got)
check("a picture is a picture job", localpick.pick([U("what is this", True)], {}, FOUR) == ("gemma3:4b", "vision"))
check("short follow-up stays with the coder", localpick.classify([U("write a python function to sort a list"), A("def f(x): ..."), U("now make it faster")])[0] == "code")
check("short follow-up stays with maths", localpick.classify([U("solve x^2 = 4"), A("x = 2"), U("explain step 2")])[0] == "reason")
check("small talk after code goes back to chat", localpick.classify([U("write a python function to sort a list"), A("def f(x): ..."), U("kya haal hai")])[0] == "chat")
check("thanks after maths goes back to chat", localpick.classify([U("solve x^2 = 4"), A("x = 2"), U("ok thanks")])[0] == "chat")
check("Hinglish follow-up stays", localpick.classify([U("solve x^2 = 4"), A("x = 2"), U("isko aur simple me samjhao")])[0] == "reason")
check("a long new question doesn't", localpick.classify([U("solve x^2 = 4"), A("x = 2"),
      U("thanks, now tell me a joke about cats and dogs please because i am bored today")])[0] == "chat")
check("questions about a picture keep a seeing model", localpick.classify([U("what is this", True), A("A circuit."), U("what does it do")])[0] == "vision")
check("your own choice wins", localpick.pick([U("write python code")], {"local_roles": {"code": "qwen3:4b"}}, FOUR) == ("qwen3:4b", "code"))
check("a deleted choice falls back to EDITH's guess", localpick.pick([U("write python code")], {"local_roles": {"code": "gone:7b"}}, FOUR)[0] == "qwen2.5-coder:7b")
check("no models: nothing picked", localpick.pick([U("hi")], {}, []) == ("", "chat"))
check("sizes read from labels and tags", localpick.params_of({"id": "x:7b", "label": "x:7b"}) == 7 and
      localpick.params_of({"id": "y", "label": "y (3.2B)"}) == 3.2 and abs(localpick.params_of({"id": "z", "label": "z (137M)"}) - 0.137) < 1e-9)


# maths written in LaTeX is never "code"; better text readers are preferred for pictures
latex_q = r"""Let $f : \mathbb{R} \to \mathbb{R}$ with $f\left(\frac{x+y}{3}\right) = (x+y)f(x) + f(y)$, $f'(0) = 3$.
(A) 3\left(\frac{e+1}{e}\right)
(C) \frac{3-e}{e}
(D) $3e"""
check("LaTeX maths question -> maths brain", localpick.solver_job(latex_q) == "reason" and localpick._kind(latex_q)[0] == "reason",
      (localpick.solver_job(latex_q), localpick._kind(latex_q)))
check("typed LaTeX integral -> maths", localpick._kind(r"evaluate $\int_0^1 \frac{x^2}{1+x^3}\,dx$")[0] == "reason")
check("real code is still code", localpick.solver_job("```python\nnums = [1]\nprint(nums[3])\n```\nIndexError") == "code")
check("C code with braces is still code", localpick._kind("int main() {\n  printf(\"hi\");\n  return 0;\n}")[0] == "code")
check("Qwen-VL readers rank above gemma for pictures",
      localpick.score("vision", "qwen2.5vl:3b", ["completion", "vision"], 3.0) > localpick.score("vision", "gemma3:4b", ["completion", "vision"], 4.0)
      and localpick.score("vision", "qwen3-vl:4b", ["completion", "vision", "thinking"], 4.0) > localpick.score("vision", "gemma3:4b", ["completion", "vision"], 4.0))

# chat that only mentions coding stays chat; real coding requests are still code
for t in ["Bhai maine aaj pura din code kiya, ek line bhi nahi likhi 😂 roast karo",
          "yaar aaj itni coding ki ki laptop bhi thak gaya, ek joke sunao", "mujhe coding pasand hai",
          "I am learning programming in college"]:
    check(f"chat about coding stays chat: {t[:40]!r}", localpick._kind(t)[0] == "chat", localpick._kind(t))
for t in ["write code for bubble sort", "code likho tic tac toe ka", "mera code chal nahi raha", "explain this code",
          "fix my code please", "debug karo isko", "my program crashes when I run it", "roast my python code: def f(x): return x"]:
    check(f"coding request is code: {t[:40]!r}", localpick._kind(t)[0] == "code", localpick._kind(t))

for t in ["Physics ke formula ratte ratte burnt out ho gaya hoon yaar, ek joke sunao", "physics formula yaad karke thak gaya 😩",
          "tell me a funny story about physics and maths", "physics is so hard, cheer me up"]:
    check(f"joking or tired about maths stays chat: {t[:40]!r}", localpick._kind(t)[0] == "chat", localpick._kind(t))
for t in ["solve this physics problem: a ball is thrown at 20 m/s, find the max height",
          "maths homework ne thaka diya, 2x + 3 = 7 solve karo", "integrate x^2 dx"]:
    check(f"real maths is still maths: {t[:40]!r}", localpick._kind(t)[0] == "reason", localpick._kind(t))

# quick explanations go to the fast chat brain (no thinking); real work goes to the thinking brains
for t in ["what is the time complexity of binary search", "c++ me pointer kya hota hai", "explain recursion",
          '"Can you explain the difference between a list and a tuple in Python in 2 simple lines? No code needed."',
          "what is a linked list", "how does quick sort work", "python me list aur tuple me kya fark hai",
          "recursion kya hota hai, simple words me samjhao", "physics ka formula for kinetic energy",
          "what is the formula for the area of a circle", "explain newton's third law in 2 lines"]:
    check(f"quick explanation -> chat: {t[:40]!r}", localpick._kind(t)[0] == "chat", localpick._kind(t))
for t, want in [("write code for bubble sort", "code"), ("mera code chal nahi raha", "code"), ("why does my code give an error", "code"),
                ("explain this code\n```\nx=[1,2]\nprint(x[3])\n```", "code"), ("convert this python code to java", "code"),
                ("TypeError: 'int' object is not iterable", "code"), ("solve x^2 - 5x + 6 = 0", "reason"),
                ("prove that root 2 is irrational", "reason"), ("jee question: find the minimum of 3+e^x", "reason")]:
    check(f"real work -> {want}: {t[:40]!r}", localpick._kind(t)[0] == want, localpick._kind(t))

t = "Wah, kya mast kaam kiya hai maine... subah se ek line code nahi likha. Kuch motivate kar do yaar, thoda roaster style mein."
check("motivate me roaster style: chat", localpick._kind(t)[0] == "chat", localpick._kind(t))

print(f"\n{count} checks")
print("All passed" if not fails else f"{len(fails)} FAILED")
