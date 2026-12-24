"""When does a thinking brain stop by herself? Realistic thinking, written the way small models think, fed in as it
streams (300 characters at a time, like the real watch). She must stop once she's only re-checking, and never while a
long problem is still moving forward."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import sys
sys.path.insert(0, _ROOT)
from edith_core import assistant as A  # noqa: E402

FAILED = 0
def check(name, cond, detail=""):
    global FAILED
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f" -> {detail}"))
    FAILED += 0 if cond else 1

def watch(thought, job="reason", long_from=None):
    """Feed the thinking as it streams; return (stop, characters thought when she stopped)."""
    checked = 0
    for end in range(50, len(thought) + 50, 50):
        part = thought[:end]
        if len(part) >= A.SETTLE_AFTER_CHARS and len(part) - checked >= 300:
            checked = len(part)
            stop = A.Turn._done_thinking(part, job, long_from is not None and end >= long_from)
            if stop:
                return stop, end
    return None, len(thought)

SETUP = ("Okay, let's see. I need to find the area of the region {(x, y) : xy ≤ 8, 1 ≤ y ≤ x²}. First, I should sketch "
         "the curves. The curve xy = 8 is a hyperbola, and y = x² is a parabola. The region is where y is between 1 and "
         "x², and also below the hyperbola y = 8/x. So I need to find where these curves intersect.\n\n"
         "Setting x² = 8/x gives x³ = 8, so x = 2. At x = 2, y = 4. Also y = 1 meets y = x² at x = 1, and y = 1 meets "
         "y = 8/x at x = 8. So for x between 1 and 2 the upper boundary is the parabola, and for x between 2 and 8 the "
         "upper boundary is the hyperbola. The lower boundary is y = 1 throughout.\n\n"
         "So the area is the integral from 1 to 2 of (x² − 1) dx plus the integral from 2 to 8 of (8/x − 1) dx.\n\n"
         "First integral: the antiderivative of x² − 1 is x³/3 − x. At x = 2 it is 8/3 − 2 = 2/3. At x = 1 it is "
         "1/3 − 1 = −2/3. So the first part is 2/3 − (−2/3) = 4/3.\n\n"
         "Second integral: the antiderivative of 8/x − 1 is 8 ln x − x. At x = 8 it is 8 ln 8 − 8. At x = 2 it is "
         "8 ln 2 − 2. So the second part is 8 ln 8 − 8 − 8 ln 2 + 2 = 8 ln 4 − 6 = 16 ln 2 − 6.\n\n"
         "Adding the two parts: 4/3 + 16 ln 2 − 6 = 16 ln 2 − 14/3.\n\n")
RECHECK = ("Wait, let me double-check the first integral. x³/3 − x from 1 to 2: (8/3 − 2) − (1/3 − 1) = 2/3 + 2/3 = 4/3. "
           "Yes, that's right.\n\nAnd the second one: 8 ln x − x from 2 to 8 gives (8 ln 8 − 8) − (8 ln 2 − 2). "
           "8 ln 8 is 24 ln 2, so this is 24 ln 2 − 8 − 8 ln 2 + 2 = 16 ln 2 − 6. Okay.\n\n")
T1 = (SETUP + "So the area is 16 ln 2 − 14/3.\n\n" + RECHECK + "Therefore, the total area = 16 ln 2 − 14/3.\n\n"
      "Hmm, but let me make sure I have the region right. The condition xy ≤ 8 means y ≤ 8/x for positive x. And 1 ≤ y "
      "≤ x² means x ≥ 1. So yes, for x from 1 to 2 the top is x² and from 2 to 8 the top is 8/x. "
      "So the area is 16 ln 2 − 14/3.\n\n" + RECHECK + "Looking at the options: (A) 16 log_e 2 − 14/3, (B) 8 log_e 2 − "
      "14/3, (C) 16 log_e 2 − 6, (D) 8 log_e 2 − 7/3. So the answer is (A). Wait, let me check option C once more...")
stop, at = watch(T1)
check("area problem: stops once she keeps reaching 16 ln 2 − 14/3", stop and stop[0] == "auto" and stop[1] == "16ln2-14/3", stop)
check("...only after she reached it 3 times (not at the first one)", at > T1.rindex("So the area is 16 ln 2 − 14/3.") if stop else False, at)

# a hard problem that keeps moving forward: new steps, new numbers, for a long time
steps = []
for i in range(1, 40):
    steps.append(f"Step {i}: now consider the case n = {i + 2}. The sum of the first {i + 2} terms is {(i + 2) * (i + 3) // 2}, "
                 f"and multiplying by {2 * i + 1} gives {(i + 2) * (i + 3) // 2 * (2 * i + 1)}. Comparing with the bound "
                 f"{3 * i * i + 7} shows the inequality {'holds' if i % 2 else 'fails'} here, so I move to the next case "
                 f"with a different parity of {i % 3}.\n")
T2 = SETUP.split("So the area")[0] + "".join(steps)
stop, at = watch(T2)
check("long problem still moving forward: never stopped early", stop is None, (stop, at))
stop, at = watch(T2, long_from=0)
check("...not even after 3 minutes (only the longest-thinking cap stops it)", stop is None, (stop, at))

# going in circles: the same steps again and again, never a clean answer sentence
LOOP = ("The region is bounded by y = 1 below and by the parabola y = x² and the hyperbola y = 8/x above. "
        "The parabola and the hyperbola meet where x³ = 8, which is at x = 2. The line y = 1 meets the parabola at x = 1 "
        "and the hyperbola at x = 8. So I split the integral at x = 2. Hmm, wait. ")
T3 = SETUP.split("So the area")[0] + "Let me think about the shape again.\n" + (LOOP + "Let me reconsider the region.\n") * 9
stop, at = watch(T3)
check("going over the same steps again: stopped as a loop", stop and stop[0] == "loop", stop)

# a step value said three times while setting up, then real progress
T4 = (SETUP.split("So the area")[0] + "So the value of x is 2. Let me confirm: 2³ = 8, so the value of x is 2. Good, "
      "the value of x is 2.\n" + "".join(steps[:20]))
stop, at = watch(T4)
check("a step said three times ('the value of x is 2') doesn't stop her", stop is None, (stop, at))

# after long thinking: she reached a result twice and is partly repeating herself
T5 = SETUP + "So the area is 16 ln 2 − 14/3.\n\n" + "".join(steps[:6]) + RECHECK + RECHECK.replace("Wait", "Hmm") + \
     "So the area is 16 ln 2 − 14/3.\n\n" + RECHECK.replace("Wait, let me", "Let me")
stop_early, _ = watch(T5)
stop_long, _ = watch(T5, long_from=0)
check("after 3 minutes, reaching it twice while re-checking is enough", stop_long is not None, stop_long)

# a quick answer: thinking ends by itself before 2,000 characters
T6 = "The user asks 15% of 240. 10% is 24 and 5% is 12, so 36. So the answer is 36. The answer is 36. Yes, 36."
check("a quick question is never cut short", watch(T6)[0] is None)

# options only: "so it's option B" again and again
T7 = (SETUP.split("So the area")[0] + "".join(steps[:5]) + "That matches option (B). Let me verify with another approach. "
      + "".join(steps[5:9]) + "Which is option B. Let me check the arithmetic once more. " + "".join(steps[9:12]) +
      "So the correct option is B. But wait, maybe I should check option C... " + "".join(steps[12:15]))
stop, at = watch(T7)
check("options: stops once she keeps landing on (B)", stop and stop[1] == "(B)", stop)

# physics, a number with units
T8 = ("Okay, a ball is thrown up at 20 m/s with g = 10. The time to reach the top is v/g = 2 s, and the total time of flight "
      "is twice that. " + "".join(steps[:8]) + "So the total time is 4 s. Wait, let me recheck: going up takes 2 s and "
      "coming down takes 2 s. " + "".join(steps[8:11]) + "Thus the time of flight = 4 s. Let me check with the formula "
      "2u/g = 40/10. " + "".join(steps[11:13]) + "Hence the total time is 4 seconds. Hmm, maybe air resistance... " + "".join(steps[13:16]))
stop, at = watch(T8)
check("physics: stops once she keeps getting 4 s", stop and stop[1] == "4", stop)

# code: written, then only re-checked
CODE = "Let me write it.\n```python\ndef add(a, b):\n    total = a + b\n    return total\n```\n"
T9 = "The user wants an add function in Python. " + "".join(steps[:4]) + CODE + ("Let me check the edge cases once more. "
     "If a is 0 it returns b, fine. Negative numbers also work fine. " * 30)
check("code: stops once the code is written and she's only re-checking", watch(T9, job="code")[0][0] == "code")

# answer-words that are really questions or prose never count
check("'should the answer be 5?' doesn't count", A._answers_said("Should the answer be 5? Is the answer 5? Hmm.") == [])
check("'the answer is not 5' doesn't count", A._answers_said("So the answer is not 5. The answer is not 5.", results=True) == [])
check("an unfinished integral isn't a result", A._answers_said("So the area is ∫ from 1 to 2 of x² dx.", results=True) == [])
check("the same answer written three ways is one answer",
      len(set(A._answers_said("So the answer is 16 \\ln 2 - \\frac{14}{3}. Thus the area = 16 log_e 2 − 14/3. "
                              "Therefore, the area is 16ln2-14/3 ≈ 6.42.", results=True))) == 1)

# ---- the screenshot: ∫0² dx/(3^x + 3). She gets 1/3, says "Let me check the steps again" and starts over
FIRST = ("Okay, I need to compute the integral from 0 to 2 of 1/(3^x + 3) dx. First I'll try the property that the "
         "integral from 0 to a of f(x) equals the integral from 0 to a of f(a − x). Here a = 2, so f(2 − x) = "
         "1/(3^(2−x) + 3) = 1/(9/3^x + 3) = 3^x/(9 + 3·3^x). Adding f(x) + f(2 − x) gives 1/(3^x + 3) + 3^x/(3(3 + 3^x)), "
         "which is (3 + 3^x)/(3(3^x + 3)) = 1/3 times... no wait, that is (1/(3^x+3))(1 + 3^x/3), hmm, that equals "
         "(3 + 3^x)/(3(3^x + 3)) = 1/3. Hmm, so 2I would be the integral of 1/3 from 0 to 2? That doesn't look right, "
         "because f(x) + f(2 − x) should be checked carefully. Let me recompute f(2 − x): 3^(2 − x) = 9 · 3^(−x) = 9/3^x. "
         "So 3^(2−x) + 3 = (9 + 3·3^x)/3^x and f(2 − x) = 3^x/(9 + 3·3^x) = 3^x/(3(3 + 3^x)). Then f(x) + f(2−x) = "
         "[3 + 3^x]/[3(3 + 3^x)]... I keep confusing myself with this route, it gives a constant but I'm not sure the "
         "property applies so neatly here, so maybe a cleaner method is substitution, which I trust more for a JEE "
         "integral like this one with an exponential in the denominator and fixed limits from 0 to 2.\n\n"
         "Hmm, maybe substitution. Let me set "
         "u = 3^x. Then du = 3^x ln 3 dx, so dx = du/(u ln 3). When x = 0, u = 1, and when x = 2, u = 9. So the integral "
         "turns into an integral over u from 1 to 9 of 1/(u(u + 3)) du, times 1/ln 3.\n\n"
         "Now partial fractions: 1/(u(u + 3)) = A/u + B/(u + 3). Multiplying out, 1 = A(u + 3) + Bu. Setting u = 0 gives "
         "A = 1/3, and u = −3 gives B = −1/3. So 1/(u(u + 3)) = (1/3)(1/u − 1/(u + 3)).\n\n"
         "Integrating, (1/3)[ln u − ln(u + 3)] from 1 to 9, which is (1/3)[ln(u/(u + 3))] from 1 to 9. At u = 9 that is "
         "ln(9/12) = ln(3/4). At u = 1 it is ln(1/4). Wait, ln(9/12) = ln(3/4), and ln(1/4) is negative, so:\n\n"
         "ln(3/4) - ln(1/4) = ln( (3/4) / (1/4) ) = ln(3).\n\n")
AGAIN = ("So the integral becomes (1/(3 ln 3)) * ln(3) = 1/3.\n\n"
         "Wait, that's interesting. Let me check the steps again.\n\n"
         "Original integral I = ∫₀² [1/(3^x + 3)] dx.\n\n"
         "Substitute u = 3^x, so x = log₃ u, dx = du/(u ln 3).\n\n"
         "Limits: x=0 → u=1; x=2 → u=9.\n\n"
         "So I = ∫₁⁹ [1/(u + 3)] * [du/(u ln 3)] = (1/ln 3) ∫₁⁹ [1/(u(u + 3))] du.\n\n"
         "Partial fractions again: 1/(u(u+3)) = (1/3)(1/u - 1/(u+3)). Integrate: (1/3)(ln u - ln(u+3)) evaluated from "
         "1 to 9. Upper limit: ln 9 - ln 12. Lower limit: ln 1 - ln 4 = -ln 4. Subtracting gives ln 9 - ln 12 + ln 4.\n\n"
         "ln 9 - ln 12 + ln 4 = ln(36/12) = ln 3. Multiply by 1/(3 ln 3)... ")
S1 = FIRST + AGAIN
stop_long, at = watch(S1, long_from=0)
check("screenshot: after 3 min, 'Let me check the steps again' after 1/3 stops her", stop_long and stop_long[1] == "1/3", stop_long)
check("...soon after the re-check starts (within ~800 characters, not another full pass)",
      stop_long and at - S1.index("Let me check the steps again") <= 800, at - S1.index("Let me check the steps again"))
check("...and before 3 minutes, one answer plus a re-check isn't enough", watch(S1)[0] is None, watch(S1))

# multiple choice: an option she reaches twice is her answer, any time
Q = "Evaluate ∫0² dx/(3^x + 3).\n(A) 1/3 (B) 2/3 (C) ln 3 (D) 1/(3 ln 3)"
opts = A.question_options(Q)
check("options are read from the question", opts == {"1/3": "A", "2/3": "B", "ln3": "C", "1/(3ln3)": "D"}, opts)
S2 = FIRST + AGAIN + "= 1/3 again. So the integral is 1/3. Let me also check numerically: the function at 0 is 1/4... " * 1 + \
     "".join(steps[:4])
def watch_opts(thought, options, long_from=None):
    checked = 0
    for end in range(50, len(thought) + 50, 50):
        part = thought[:end]
        if len(part) >= A.SETTLE_AFTER_CHARS and len(part) - checked >= 300:
            checked = len(part)
            stop = A.Turn._done_thinking(part, "reason", long_from is not None and end >= long_from, options)
            if stop:
                return stop, end
    return None, len(thought)
stop, at = watch_opts(S2, opts)
check("MCQ: reaching option (A) 1/3 twice stops her, before 3 minutes too", stop and stop[1] == "(A) 1/3" and stop[2] == "(A) 1/3", stop)

# after 3 minutes, a problem still making progress (new results, quick checks) keeps going
P = SETUP.split("So the area")[0] + "".join(
    f"So the sum for n = {n} is {n * (n + 1) // 2}. Let me check: adding 1 to {n} gives {n * (n + 1) // 2}, yes. "
    f"Now the next case, n = {n + 1}, where the pattern of partial sums continues and I compare it with {n * n}. "
    for n in range(3, 40))
check("after 3 min, steady progress with quick checks is never cut", watch(P, long_from=0)[0] is None, watch(P, long_from=0))

print("All passed" if not FAILED else f"{FAILED} FAILED")
