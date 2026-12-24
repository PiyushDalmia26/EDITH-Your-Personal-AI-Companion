"""Instant answers EDITH works out herself, with no AI and no internet: they're exact and come back at once.

- Maths: "25*4+3", "15% of 2400", "18% gst on 1500", "45 out of 60", "sqrt 144", "2 to the power 10"
- Conversions: "5 km to miles", "5 feet 8 inches in cm", "100 f to c", "2 gb in mb", "1000 sq ft in sq m"
- Time and dates: "what time is it", "aaj kya date hai", "how many days until 25 december"
- Electronics: "brown black red resistor", "color code for 4.7k", "resistor for a red led on 5v",
  "current through 220 ohm at 5v"
- Little things: "flip a coin", "roll a dice", "random number between 1 and 10", "what can you do"

Everything here is a fixed pattern. Anything it doesn't recognise goes to the AI as usual.
"""
import ast
import math
import random
import re
from datetime import date, datetime, timedelta

# ----------------------------------------------------------------------------- language

_HINGLISH = re.compile(
    r"\b(hai|hain|kya|karo|kar do|mera|meri|mere|aaj|kitna|kitni|kitne|batao|bata do|dikhao|wala|wali|wale|mein|hoon|"
    r"hun|nahi|nahin|padhai|abhi|gaya|gayi|chahiye|bhai|yaar|kaise|kab|kahan|kaha|daal|daalo|likh|likho|hatao|khatam|"
    r"shuru|bacha|bache|baje|lagao|ho gaya|ho gayi|kaun|konsa|kaunsa|kitna|hota|hoti|dhundo|samjhao|bolo|sunao|"
    r"karna|karni|karne|raha|rahi|rahe|tha|thi|kuch|sab|bahut|accha|acha|theek|thik)\b")


def hinglish(text):
    """True when the message is Hinglish (or Devanagari Hindi), so replies can match."""
    return bool(re.search(r"[\u0900-\u097F]", text or "")) or bool(_HINGLISH.search((text or "").lower()))


def say(en, hi, text):
    return hi if hinglish(text) else en


# ----------------------------------------------------------------------------- numbers

def fmt(x, digits=10):
    """12 -> '12', 1234.5 -> '1,234.5', 0.1+0.2 -> '0.3'."""
    if isinstance(x, bool):
        x = int(x)
    if isinstance(x, int) or (abs(x) < 1e15 and abs(x - round(x)) < 1e-9 * max(1.0, abs(x))):
        return f"{int(round(x)):,}"
    if abs(x) >= 1e15 or abs(x) < 1e-6:
        return f"{x:.{min(digits, 6)}g}"
    return f"{x:,.{digits}g}"


def short(x):
    """Conversions: a few significant digits are plenty ("3.107 miles")."""
    if abs(x) >= 1e6:
        return f"{x:,.0f}"
    if abs(x) >= 100:
        out = f"{x:,.2f}".rstrip("0").rstrip(".")
        return out
    if x == 0:
        return "0"
    out = f"{x:.4g}"
    if "e" in out:
        return f"{x:.6f}".rstrip("0").rstrip(".")
    return out


_SMALL = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
          "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
          "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
          "fourty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_SCALES = {"hundred": 100, "thousand": 1000, "lakh": 100000, "lakhs": 100000, "lac": 100000, "lacs": 100000,
           "million": 1000000, "crore": 10000000, "crores": 10000000, "billion": 1000000000, "k": 1000}
_NUM_TOKEN = re.compile(r"^(?:\d+(?:\.\d+)?|" + "|".join(_SMALL) + "|" + "|".join(_SCALES) + ")$")


def words_to_numbers(text):
    """'twenty five' -> '25', 'two hundred and ten' -> '210', '2 lakh' -> '200000', '1.5k' -> '1500'."""
    text = re.sub(r"(\d)(k|lakh|lac|crore)\b", r"\1 \2", text)
    text = re.sub(r"(?<=\d),(?=\d{2,3}\b)", "", text)           # 1,500 and 1,50,000
    tokens = text.split(" ")
    out, run = [], []

    def flush():
        if not run:
            return
        words = [t for t in run if t != "and"]
        while run and run[-1] == "and":
            run.pop()
        has_word = any(not re.match(r"^\d", t) for t in words)
        if not has_word or (len(words) == 1 and words[0] == "k"):
            out.extend(run)
        else:
            total, current = 0.0, 0.0
            ok = True
            for t in words:
                if re.match(r"^\d", t):
                    current += float(t)
                elif t in _SMALL:
                    current += _SMALL[t]
                elif t == "hundred":
                    current = (current or 1) * 100
                elif t in _SCALES:
                    total += (current or 1) * _SCALES[t]
                    current = 0
                else:
                    ok = False
            if ok:
                value = total + current
                out.append(fmt(value).replace(",", ""))
            else:
                out.extend(run)
        run.clear()

    for t in tokens:
        if _NUM_TOKEN.match(t) and not (t == "k" and not run):
            run.append(t)
        elif t == "and" and run:
            run.append(t)
        else:
            flush()
            out.append(t)
    flush()
    return " ".join(out)


# ----------------------------------------------------------------------------- calculator

class _Calc(ast.NodeVisitor):
    FUNCS = {
        "sqrt": lambda x: math.sqrt(x), "cbrt": lambda x: math.copysign(abs(x) ** (1 / 3), x),
        "sin": lambda x: math.sin(math.radians(x)), "cos": lambda x: math.cos(math.radians(x)),
        "tan": lambda x: math.tan(math.radians(x)), "log": lambda x: math.log10(x), "ln": lambda x: math.log(x),
        "fact": lambda x: math.factorial(int(x)) if x == int(x) and 0 <= x <= 170 else _bad("factorial"),
        "abs": abs,
    }

    def visit_Expression(self, node):
        return self.visit(node.body)

    def visit_Constant(self, node):
        if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        raise ValueError("not a number")

    def visit_Name(self, node):
        if node.id == "pi":
            return math.pi
        raise ValueError("unknown name")

    def visit_UnaryOp(self, node):
        v = self.visit(node.operand)
        if isinstance(node.op, ast.USub):
            return -v
        if isinstance(node.op, ast.UAdd):
            return v
        raise ValueError("bad operator")

    def visit_BinOp(self, node):
        a, b = self.visit(node.left), self.visit(node.right)
        op = node.op
        if isinstance(op, ast.Add):
            return a + b
        if isinstance(op, ast.Sub):
            return a - b
        if isinstance(op, ast.Mult):
            return a * b
        if isinstance(op, ast.Div):
            if b == 0:
                raise ZeroDivisionError
            return a / b
        if isinstance(op, ast.Mod):
            if b == 0:
                raise ZeroDivisionError
            return a % b
        if isinstance(op, ast.Pow):
            if abs(b) > 1000 or (abs(a) > 1e6 and b > 50):
                raise ValueError("too big")
            return a ** b
        raise ValueError("bad operator")

    def visit_Call(self, node):
        if not isinstance(node.func, ast.Name) or node.func.id not in self.FUNCS or len(node.args) != 1 or node.keywords:
            raise ValueError("bad function")
        return self.FUNCS[node.func.id](self.visit(node.args[0]))

    def generic_visit(self, node):
        raise ValueError("not allowed")


def _bad(what):
    raise ValueError(what)


_CALC_PREFIX = re.compile(r"^(?:what(?:'s| is| will be| would be)|whats|how much is|calculate|calc|compute|evaluate|solve|"
                          r"tell me|find|work out|kitna hota hai|kitna hai|batao)\s+(?:the\s+(?:value|answer)\s+of\s+)?")
_CALC_SUFFIX = re.compile(r"(?:\s*(?:=|equals|equal to|is equal to|kitna hota hai|kitna hua|kitna hoga|kitna hai|kitne hote hain|"
                          r"kitna aayega|kitna ayega|kya hota hai|kya hoga|kya hai|batao|bata do|hota hai|hoga|please|\?|"
                          r"(?:toh|to)\s+kitna|total kitna|kitna|lagega|lagegi|lagta hai|lagti hai|lagaoge|lagao|"
                          r"total|in total|altogether))+\s*$")
_FUNC_WORDS = [
    (r"\bsquare root of\b|\bunder ?root\b|\bsquare root\b|\broot of\b|\bsqrt of\b|√", " sqrt "),
    (r"\bcube root of\b|\bcube root\b", " cbrt "),
    (r"\bsine of\b|\bsine\b|\bsin of\b", " sin "), (r"\bcosine of\b|\bcosine\b|\bcos of\b", " cos "),
    (r"\btangent of\b|\btan of\b", " tan "), (r"\bnatural log of\b|\bln of\b", " ln "),
    (r"\blog of\b|\blog base 10 of\b|\blog10\b", " log "),
    (r"\bto the power of\b|\bto the power\b|\braised to the power of\b|\braised to\b|\bpower of\b|\bpower\b|\bki power\b|\*\*", " ^ "),
    (r"\bmultiplied by\b|\bmultiply by\b|\btimes\b|\binto\b|\bguna\b|×|\bx\b(?=\s*[\d(])", " * "),
    (r"\bdivided by\b|\bdivide by\b|\bover\b|÷|\bupon\b|\bbhag\b", " / "),
    (r"\bplus\b|\band\b(?=\s*\d)", " + "), (r"\bminus\b", " - "), (r"\bmod\b|\bmodulo\b", " mod "),
    (r"\bsquared\b", " ^ 2 "), (r"\bcubed\b", " ^ 3 "), (r"\bfactorial\b|!", " ! "),
    (r"\bpi\b|π", " pi "),
]
_FUNC_WORDS = [(re.compile(a), b) for a, b in _FUNC_WORDS]
_EXPR_OK = re.compile(r"^(?:\s|\d|\.|[+\-*/^()%!]|sqrt|cbrt|sin|cos|tan|log|ln|pi|mod)+$")


def _calc_expression(low):
    """'25 times 4 plus 3' -> ('25 × 4 + 3', 103). None if it isn't plain arithmetic."""
    had_prefix = bool(_CALC_PREFIX.match(low))
    expr = _CALC_PREFIX.sub("", low, count=1)
    had_suffix = bool(_CALC_SUFFIX.search(expr))
    expr = _CALC_SUFFIX.sub("", expr).strip()
    expr = re.sub(r"^(?:the\s+)?(square|cube)\s+of\s+(.+)$", lambda m: f"({m.group(2)}) ^ {2 if m.group(1) == 'square' else 3}", expr)
    expr = re.sub(r"^(?:add|sum of)\s+(.+?)\s+(?:and|to|with|plus)\s+(.+)$", r"\1 + \2", expr)
    expr = re.sub(r"^subtract\s+(.+?)\s+from\s+(.+)$", r"\2 - \1", expr)
    expr = re.sub(r"^multiply\s+(.+?)\s+(?:by|and|with)\s+(.+)$", r"\1 * \2", expr)
    expr = re.sub(r"^divide\s+(.+?)\s+by\s+(.+)$", r"\1 / \2", expr)
    expr = words_to_numbers(expr)
    for pattern, repl in _FUNC_WORDS:
        expr = pattern.sub(repl, expr)
    expr = re.sub(r"\s+", " ", expr).strip()
    if not expr or not re.search(r"\d", expr) or not _EXPR_OK.match(expr):
        return None
    has_op = re.search(r"[+*^%!]|sqrt|cbrt|sin|cos|tan|log|ln|mod|(?<=[\d)])\s*[-/]\s*(?=[\d(.])", expr)
    if not has_op:
        return None
    if not (had_prefix or had_suffix):
        # a bare "2024-25" or "10/12" is a year or a date, not a sum
        if not re.search(r"[+*^%!]|sqrt|cbrt|sin|cos|tan|log|ln|mod", expr):
            nums = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", expr)]
            if "-" in expr or all(n <= 31 and n == int(n) for n in nums):
                return None
    if re.fullmatch(r"\s*9\s*/\s*11\s*|\s*24\s*/\s*7\s*", expr):
        return None
    # to Python syntax
    py = expr.replace("^", "**")
    py = re.sub(r"(\d+(?:\.\d+)?|\))\s*!", r"fact(\1)", py)
    py = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", py)
    py = py.replace(" mod ", " % ")
    py = re.sub(r"\b(sqrt|cbrt|sin|cos|tan|log|ln)\s+(-?\d+(?:\.\d+)?|pi)", r"\1(\2)", py)
    py = re.sub(r"(\d)\s*\(", r"\1*(", py)
    py = re.sub(r"\)\s*(\d)", r")*\1", py)
    py = re.sub(r"(\d)\s*(pi|sqrt|cbrt|sin|cos|tan|log|ln)\b", r"\1*\2", py)
    try:
        tree = ast.parse(py, mode="eval")
        value = _Calc().visit(tree)
    except ZeroDivisionError:
        return expr, "zero"
    except (SyntaxError, ValueError, TypeError, OverflowError, RecursionError):
        return None
    if isinstance(value, complex) or (isinstance(value, float) and (math.isnan(value) or math.isinf(value))):
        return None
    shown = (expr.replace("*", "×").replace(" / ", " ÷ ").replace("sqrt ", "√").replace("sqrt", "√")
             .replace("cbrt ", "∛").replace("cbrt", "∛")
             .replace(" mod ", " mod ").replace(" !", "!"))
    shown = re.sub(r"\s+", " ", shown).strip()
    return shown, value


def _num(s):
    return float(s.replace(",", ""))


_N = r"(\d[\d,]*(?:\.\d+)?)"


def _percent(low):
    """15% of 2400, 2400 ka 15 percent, 18% gst on 1500, 20% off 1500, 45 out of 60, what percent is 45 of 60."""
    low = _CALC_PREFIX.sub("", low, count=1)
    low = _CALC_SUFFIX.sub("", low).strip()
    low = words_to_numbers(low)
    low = re.sub(r"(\d)\s*(?:percent|per cent|pratishat|prateeshat|pc)\b", r"\1%", low)
    low = re.sub(r"\b(?:percentage|percent|per cent)\b", "%", low)
    m = re.fullmatch(_N + r"\s*%\s+(?:of|ka|ki|ke)\s+" + _N, low) or re.fullmatch(_N + r"\s+(?:ka|ki|ke)\s+" + _N + r"\s*%", low)
    if m:
        a, b = (_num(m.group(1)), _num(m.group(2)))
        if low.endswith("%"):
            a, b = b, a
        return f"{fmt(a)}% of {fmt(b)} is {fmt(a * b / 100)}."
    m = re.fullmatch(_N + r"\s*%\s+gst\s+(?:on|of|for|par|pe)\s+" + _N, low) or \
        re.fullmatch(r"gst\s+(?:of\s+)?" + _N + r"\s*%\s+(?:on|of|for)\s+" + _N, low) or \
        re.fullmatch(_N + r"\s+(?:par|pe|on|ka|ki|ke|with|plus|\+)\s+" + _N + r"\s*%\s+gst(?:\s+(?:kitna|kitni))?", low) or \
        re.fullmatch(r"gst\s+(?:on|of|for)\s+" + _N + r"\s+(?:at|@)\s+" + _N + r"\s*%", low)
    if m:
        rate, amount = _num(m.group(1)), _num(m.group(2))
        if re.fullmatch(_N + r"\s+(?:par|pe|on|ka|ki|ke|with|plus|\+)\s+.*", low) or low.startswith("gst ") and " at " in low \
                or low.startswith("gst ") and "@" in low:
            amount, rate = rate, amount
        tax = amount * rate / 100
        return f"{fmt(rate)}% GST on ₹{fmt(amount)} is ₹{fmt(round(tax, 2))}, so the total is ₹{fmt(round(amount + tax, 2))}."
    m = re.fullmatch(_N + r"\s*%\s+(?:off|discount)\s+(?:on\s+|par\s+|pe\s+)?" + _N, low) or \
        re.fullmatch(_N + r"\s+(?:par|pe|on)\s+" + _N + r"\s*%\s+(?:off|discount)", low)
    if m:
        a, b = _num(m.group(1)), _num(m.group(2))
        rate, price = (a, b) if re.match(_N + r"\s*%", low) else (b, a)
        cut = price * rate / 100
        return f"{fmt(rate)}% off {fmt(price)} is {fmt(round(price - cut, 2))} (you save {fmt(round(cut, 2))})."
    m = re.fullmatch(_N + r"\s+(?:out of|outta|by)\s+" + _N + r"(?:\s+(?:in|as|into|ko|me|mein)\s+(?:%|percentage))?"
                     r"(?:\s+(?:kitna|kitne|kya)\s*(?:%|percentage)?(?:\s+(?:hua|hai|hoga|banega))?)?", low) or \
        re.fullmatch(r"(?:what|which)\s+%(?:age)?\s+(?:is|of)\s+" + _N + r"\s+(?:of|out of|from)\s+" + _N, low) or \
        re.fullmatch(r"(?:%|percentage)\s+(?:of\s+)?" + _N + r"\s+(?:out of|by)\s+" + _N, low)
    if m and (" out of " in f" {low} " or "%" in low or "outta" in low):
        a, b = _num(m.group(1)), _num(m.group(2))
        if b == 0:
            return None
        return f"{fmt(a)} out of {fmt(b)} is {fmt(round(a / b * 100, 2))}%."
    return None


def calculate(low):
    """The answer to a maths question, or None."""
    p = _percent(low)
    if p:
        return p
    r = _calc_expression(low)
    if not r:
        return None
    shown, value = r
    if value == "zero":
        return "You can't divide by zero. Even I can't do that one."
    note = " (angles in degrees)" if re.search(r"\b(sin|cos|tan)\b", shown) else ""
    return f"{shown} = {fmt(value)}{note}"


# ----------------------------------------------------------------------------- unit conversions

_UNIT_GROUPS = {
    "length": [(("mm", "millimeter", "millimeters", "millimetre", "millimetres"), 0.001, "mm"),
               (("cm", "cms", "centimeter", "centimeters", "centimetre", "centimetres"), 0.01, "cm"),
               (("m", "meter", "meters", "metre", "metres", "mtr", "mtrs"), 1.0, "m"),
               (("km", "kms", "kilometer", "kilometers", "kilometre", "kilometres"), 1000.0, "km"),
               (("in", "inch", "inches", '"'), 0.0254, "in"),
               (("ft", "foot", "feet", "'"), 0.3048, "ft"),
               (("yd", "yard", "yards"), 0.9144, "yd"),
               (("mi", "mile", "miles"), 1609.344, "miles")],
    "mass": [(("mg", "milligram", "milligrams"), 1e-6, "mg"),
             (("g", "gm", "gms", "gram", "grams", "gramme", "grammes"), 1e-3, "g"),
             (("kg", "kgs", "kilo", "kilos", "kilogram", "kilograms"), 1.0, "kg"),
             (("tonne", "tonnes", "ton", "tons"), 1000.0, "tonnes"),
             (("quintal", "quintals"), 100.0, "quintals"),
             (("lb", "lbs", "pound", "pounds"), 0.45359237, "lb"),
             (("oz", "ounce", "ounces"), 0.028349523125, "oz")],
    "volume": [(("ml", "milliliter", "milliliters", "millilitre", "millilitres"), 0.001, "ml"),
               (("l", "liter", "liters", "litre", "litres", "ltr", "ltrs"), 1.0, "litres"),
               (("gallon", "gallons", "gal"), 3.785411784, "US gallons"),
               (("cup", "cups"), 0.2365882365, "cups")],
    "area": [(("sq m", "sqm", "square meter", "square meters", "square metre", "square metres", "m2", "m²"), 1.0, "sq m"),
             (("sq ft", "sqft", "square foot", "square feet", "ft2", "sq feet"), 0.09290304, "sq ft"),
             (("sq km", "square kilometer", "square kilometers", "square kilometre", "km2"), 1e6, "sq km"),
             (("acre", "acres"), 4046.8564224, "acres"), (("hectare", "hectares", "ha"), 10000.0, "hectares")],
    "speed": [(("km/h", "kmph", "kph", "kmh", "km per hour", "kilometers per hour", "kilometres per hour"), 1 / 3.6, "km/h"),
              (("m/s", "mps", "meters per second", "metres per second"), 1.0, "m/s"),
              (("mph", "miles per hour"), 0.44704, "mph")],
    "data": [(("byte", "bytes"), 1.0, "bytes"), (("kb", "kilobyte", "kilobytes"), 1024.0, "KB"),
             (("mb", "megabyte", "megabytes"), 1024.0 ** 2, "MB"), (("gb", "gigabyte", "gigabytes", "gig", "gigs"), 1024.0 ** 3, "GB"),
             (("tb", "terabyte", "terabytes"), 1024.0 ** 4, "TB")],
    "time": [(("s", "sec", "secs", "second", "seconds"), 1.0, "seconds"), (("min", "mins", "minute", "minutes"), 60.0, "minutes"),
             (("h", "hr", "hrs", "hour", "hours", "ghante", "ghanta"), 3600.0, "hours"),
             (("day", "days", "din"), 86400.0, "days"), (("week", "weeks", "hafte", "hafta"), 604800.0, "weeks"),
             (("month", "months", "mahine", "mahina"), 2629746.0, "months"), (("year", "years", "saal"), 31556952.0, "years")],
    "energy": [(("j", "joule", "joules"), 1.0, "J"), (("kj", "kilojoule", "kilojoules"), 1000.0, "kJ"),
               (("cal", "calorie", "calories"), 4.184, "cal"), (("kcal", "kilocalorie", "kilocalories"), 4184.0, "kcal"),
               (("wh", "watt hour", "watt hours"), 3600.0, "Wh"), (("kwh", "kilowatt hour", "kilowatt hours"), 3.6e6, "kWh")],
}
_UNITS = {}
for _group, _items in _UNIT_GROUPS.items():
    for _aliases, _factor, _label in _items:
        for _a in _aliases:
            _UNITS[_a] = (_group, _factor, _label)
_TEMPS = {"c": "C", "celsius": "C", "centigrade": "C", "f": "F", "fahrenheit": "F", "farenheit": "F", "farhenheit": "F",
          "k": "K", "kelvin": "K"}


def _one(label, value):
    """'1 days' -> '1 day'."""
    if abs(value - 1) < 1e-12 and label.endswith("s") and label not in ("sq ft", "sq m", "sq km"):
        return label[:-1]
    return label


def _unit(word):
    w = word.strip().replace("°", "").replace("degrees ", "").replace("degree ", "").strip()
    w = re.sub(r"^(?:in|into|to)\s+", "", w) if w not in ("in",) else w
    if w in _TEMPS:
        return ("temp", _TEMPS[w], "°" + _TEMPS[w] if _TEMPS[w] != "K" else "K")
    return _UNITS.get(w)


def _to_temp(value, src, dst):
    c = value if src == "C" else (value - 32) * 5 / 9 if src == "F" else value - 273.15
    return c if dst == "C" else c * 9 / 5 + 32 if dst == "F" else c + 273.15


def _feet_inches(metres):
    total_in = metres / 0.0254
    feet = int(total_in // 12)
    inches = round(total_in - feet * 12, 1)
    if inches >= 12:
        feet, inches = feet + 1, 0.0
    return f"{feet} ft {short(inches)} in"


_CONV_SEP = r"(?:to|in|into|=|as|in terms of|ko|me|mein|main|kitne|kitna|kitni)"
_CONV_TAIL = r"(?:\s+(?:me|mein|main|hote hain|hota hai|hoti hai|hain|hai|honge|hoga|hogi|badlo|convert karo|convert|karo|batao|kitne|kitna|kitni|conversion|please))*"
_UNIT_WORD = r"[a-z°/²'\"][a-z°/²'\" 2]*?"


def convert(low):
    """'5 km to miles' -> '5 km = 3.107 miles.' None if it isn't a conversion."""
    low = re.sub(r"^(?:convert|change|what(?:'s| is)|whats|how much is|how many is|kitna hota hai)\s+", "", low)
    low = words_to_numbers(low)
    low = low.replace("°", " ").replace("degrees ", "").replace("degree ", "")
    low = re.sub(r"\s+", " ", low).strip()
    # 5 feet 8 inches -> cm
    m = re.fullmatch(r"(\d+)\s*(?:ft|feet|foot|')\s*(?:(\d+(?:\.\d+)?)\s*(?:in|inch|inches|\")?)?\s+" + _CONV_SEP +
                     r"\s+(?:kitne\s+)?(cm|centimeters?|centimetres?|m|meters?|metres?|mm)" + _CONV_TAIL, low)
    if m:
        metres = int(m.group(1)) * 0.3048 + float(m.group(2) or 0) * 0.0254
        group, factor, label = _UNITS[m.group(3)]
        src = f"{m.group(1)} ft" + (f" {short(float(m.group(2)))} in" if m.group(2) else "")
        return f"{src} = {short(metres / factor)} {label}."
    value, src, dst = None, None, None
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*(" + _UNIT_WORD + r")\s+" + _CONV_SEP + r"\s+(" + _UNIT_WORD + r")" + _CONV_TAIL, low)
    if m:
        value, src, dst = float(m.group(1)), m.group(2), m.group(3)
    else:
        m = re.fullmatch(r"how many\s+(" + _UNIT_WORD + r")\s+(?:are\s+)?(?:there\s+)?(?:in|make|per|is|equals?)\s+"
                         r"(?:(an?|one|\d+(?:\.\d+)?)\s*)?(" + _UNIT_WORD + r")", low) or \
            re.fullmatch(r"(?:ek|1)\s+(" + _UNIT_WORD + r")\s+(?:me|mein|main)\s+kitne\s+(" + _UNIT_WORD + r")" + _CONV_TAIL, low)
        if m and m.re.pattern.startswith("how many"):
            dst, amount, src = m.group(1), m.group(2), m.group(3)
            value = float(amount) if amount and amount[0].isdigit() else 1.0
        elif m:
            src, dst, value = m.group(1), m.group(2), 1.0
    if value is None:
        return _loose_convert(low)
    dst = re.sub(r"^(?:kitne|kitna|kitni|how many)\s+", "", dst.strip())
    a, b = _unit(src), _unit(dst.replace("feet and inches", "feet").replace("ft and in", "ft"))
    if not a or not b:
        return None
    if a[0] != b[0]:
        return f"{a[2]} and {b[2]} measure different things, so they can't be converted into each other."
    if a[0] == "temp":
        out = _to_temp(value, a[1], b[1])
        return f"{short(value)} {a[2]} = {round(out, 1):g} {b[2]}."
    result = value * a[1] / b[1]
    line = f"{short(value)} {_one(a[2], value)} = {short(result)} {_one(b[2], result)}."
    if a[0] == "length" and b[2] == "ft" and a[2] in ("cm", "m", "mm"):
        line = f"{short(value)} {a[2]} = {_feet_inches(value * a[1])} ({short(result)} ft)."
    return line


# "bas itna batao ki 45 minute ke study session mein kitne seconds hote hain?", "how many seconds are in a 45 minute
# study session?": a conversion with words around it. Only when it ends asking "how many <unit>", and both are units.
_LOOSE_HI = re.compile(r"(\d+(?:\.\d+)?)\s*([a-z°²]+)\b(?:\s+(?:ke|ka|ki|of|wala|wale|wali|long)\b[^?\d]{0,30}?)?\s+"
                       r"(?:me|mein|main|in)\s+(?:kitne|kitni|kitna|how many)\s+([a-z°²]+)"
                       r"(?:\s+(?:hote|hota|hoti|honge|hoga|hogi|hain|hai|are|is|there))*\s*\??$")
_LOOSE_EN = re.compile(r"how many\s+([a-z°²]+)\s+(?:are\s+)?(?:there\s+)?in\s+(?:a|an|one|the)?\s*(\d+(?:\.\d+)?)\s*-?\s*([a-z°²]+)"
                       r"\b[^?\d]{0,30}\??$")


def _loose_convert(low):
    m = _LOOSE_HI.search(low)
    if m:
        value, src, dst = float(m.group(1)), m.group(2), m.group(3)
    else:
        m = _LOOSE_EN.search(low)
        if not m:
            return None
        dst, value, src = m.group(1), float(m.group(2)), m.group(3)
    a, b = _unit(src), _unit(dst)
    if not a or not b or a[0] != b[0] or a == b or a[0] == "temp":
        return None
    result = value * a[1] / b[1]
    return f"{short(value)} {_one(a[2], value)} = {short(result)} {_one(b[2], result)}."


# ----------------------------------------------------------------------------- time and dates

_MONTHS = {"jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4, "may": 5,
           "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
           "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12}
_MONTH_RE = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_WEEKDAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
             "somvar": 0, "mangalvar": 1, "budhvar": 2, "guruvar": 3, "shukravar": 4, "shanivar": 5, "ravivar": 6}
_FIXED_DAYS = {  # days with the same date every year
    "christmas": (12, 25, "Christmas"), "new year": (1, 1, "New Year's Day"), "new years": (1, 1, "New Year's Day"),
    "new year's": (1, 1, "New Year's Day"), "independence day": (8, 15, "Independence Day"),
    "republic day": (1, 26, "Republic Day"), "gandhi jayanti": (10, 2, "Gandhi Jayanti"),
    "valentine's day": (2, 14, "Valentine's Day"), "valentines day": (2, 14, "Valentine's Day"),
    "children's day": (11, 14, "Children's Day"), "childrens day": (11, 14, "Children's Day"),
    "teachers day": (9, 5, "Teachers' Day"), "teachers' day": (9, 5, "Teachers' Day"), "teacher's day": (9, 5, "Teachers' Day"),
    "halloween": (10, 31, "Halloween"),
}


def _date_in(text, today):
    """A date mentioned in text -> (date, name or ''), or None. A date without a year means its next occurrence."""
    def next_of(month, day, year):
        try:
            if year:
                year = int(year)
                year = year + 2000 if year < 100 else year
                return date(year, month, day)
            d = date(today.year, month, day)
            return d if d >= today else date(today.year + 1, month, day)
        except ValueError:
            return None

    for key, (mo, dy, name) in _FIXED_DAYS.items():
        if re.search(r"\b" + re.escape(key) + r"\b", text):
            return next_of(mo, dy, None), name
    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MONTH_RE + r"\b(?:,?\s+(\d{4}))?", text)
    if m:
        return next_of(_MONTHS[m.group(2)[:3] if m.group(2)[:4] != "sept" else "sep"], int(m.group(1)), m.group(3)), ""
    m = re.search(r"\b" + _MONTH_RE + r"\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(\d{4}))?", text)
    if m:
        return next_of(_MONTHS[m.group(1)[:3]], int(m.group(2)), m.group(3)), ""
    m = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", text)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))), ""
        except ValueError:
            return None
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", text)
    if m and 1 <= int(m.group(2)) <= 12:
        return next_of(int(m.group(2)), int(m.group(1)), m.group(3)), ""
    m = re.search(r"\b(?:next\s+|this\s+|agle\s+)?(" + "|".join(_WEEKDAYS) + r")\b", text)
    if m:
        ahead = (_WEEKDAYS[m.group(1)] - today.weekday()) % 7
        if ahead == 0 and re.search(r"\bnext\b", text):
            ahead = 7
        return today + timedelta(days=ahead), ""
    if re.search(r"\b(?:tomorrow|kal)\b", text):
        return today + timedelta(days=1), ""
    return None


def _long_date(d):
    return f"{d.strftime('%A')}, {d.day} {d.strftime('%B %Y')}"


def days_until(low, today=None):
    today = today or date.today()
    since = bool(re.search(r"\b(?:since|ago|ho gaye|ho gye|hue|beet gaye|from)\b", low))
    if not re.search(r"\b(?:how many days|days (?:until|till|til|to|left|remaining|before|for|since|from)|how long (?:until|till|to|is it until)|"
                     r"countdown to|kitne din|how many weeks|weeks (?:until|till|left))\b", low):
        return None
    found = _date_in(low, today)
    if not found or not found[0]:
        return None
    d, name = found
    if since and d > today and not re.search(r"\d{4}", low):
        try:
            d = d.replace(year=d.year - 1)
        except ValueError:
            return None
    days = (d - today).days
    label = f"{name} ({_long_date(d)})" if name else _long_date(d)
    weeks = f", about {round(abs(days) / 7)} weeks" if abs(days) >= 21 else ""
    hi = hinglish(low)
    if days == 0:
        return f"{label} is today!" if not hi else f"{label} toh aaj hi hai!"
    if days > 0:
        if hi:
            return f"{label} mein {days} din bache hain{weeks.replace('about', 'lagbhag').replace('weeks', 'hafte')}."
        return f"{label} is {days} day{'s' if days != 1 else ''} away{weeks}."
    if hi:
        return f"{label} ko {-days} din ho gaye{weeks.replace('about', 'lagbhag').replace('weeks', 'hafte')}."
    return f"{label} was {-days} day{'s' if days != -1 else ''} ago{weeks}."


_TIME_Q = re.compile(
    r"^(?:what(?:'s| is)? the time(?: now| right now)?|whats the time|what time is it(?: now| right now)?|what is the time now|"
    r"time(?: please| now)?|current time|tell me the time|time kya (?:hua|hai|ho raha hai|hua hai)(?: abhi)?|kya time (?:hua|hai|ho raha hai)(?: hai)?|"
    r"(?:abhi\s+)?kitne baje(?: hain| hai| he)?(?: abhi)?|(?:abhi\s+)?(?:kya|kitna)\s+time\s+(?:hua|hai|ho gaya)(?: hai)?|time batao|time bata do|"
    r"samay kya hua hai|samay kya hai|got the time|do you know the time|what time is it now)$")
_DATE_Q = re.compile(
    r"^(?:what(?:'s| is)? (?:the |today'?s )?date(?: today)?|whats the date(?: today)?|today'?s date|date(?: today)?|"
    r"what(?:'s| is)? today|what day is (?:it|today)(?: today)?|which day is (?:it|today)|what is the day today|"
    r"aaj (?:kya|kaun si|konsi|kaunsi) (?:date|tarikh|tareekh) hai|aaj ki (?:date|tarikh|tareekh)(?: kya hai| batao)?|"
    r"(?:aaj\s+)?(?:date|tarikh|tareekh) (?:kya hai|batao)|aaj (?:kaun sa|konsa|kaunsa|kon sa|kya) din hai|aaj (?:kaun sa|konsa) vaar hai)$")
_TOMORROW_Q = re.compile(r"^(?:what(?:'s| is)? (?:the date|the day) tomorrow|what day is (?:it )?tomorrow|tomorrow'?s date|"
                         r"kal (?:kya|kaun si|konsi) (?:date|tarikh) hai|kal (?:kaun sa|konsa|kya) din hai)$")


def _clock(now):
    return now.strftime("%I:%M %p").lstrip("0").lower()


def time_or_date(low, now=None):
    now = now or datetime.now()
    if _TIME_Q.match(low):
        return say(f"It's {_clock(now)}.", f"Abhi {_clock(now)} ho rahe hain.", low)
    if _DATE_Q.match(low):
        return say(f"Today is {_long_date(now.date())}.", f"Aaj {_long_date(now.date())} hai.", low)
    if _TOMORROW_Q.match(low):
        d = now.date() + timedelta(days=1)
        return say(f"Tomorrow is {_long_date(d)}.", f"Kal {_long_date(d)} hai.", low)
    return None


# ----------------------------------------------------------------------------- electronics

_COLOURS = {"black": 0, "brown": 1, "red": 2, "orange": 3, "yellow": 4, "green": 5, "blue": 6, "violet": 7,
            "purple": 7, "grey": 8, "gray": 8, "white": 9, "gold": -1, "golden": -1, "silver": -2,
            "kala": 0, "kaala": 0, "bhura": 1, "laal": 2, "lal": 2, "narangi": 3, "peela": 4, "pila": 4, "hara": 5,
            "neela": 6, "nila": 6, "baingani": 7, "jamuni": 7, "safed": 9, "sunehra": -1, "chandi": -2}
_TOLERANCE = {1: "±1%", 2: "±2%", 5: "±0.5%", 6: "±0.25%", 7: "±0.1%", 8: "±0.05%", -1: "±5%", -2: "±10%"}
_COLOUR_NAMES = ["black", "brown", "red", "orange", "yellow", "green", "blue", "violet", "grey", "white"]
_E12 = [1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2]


def ohms(value):
    if value >= 1e6:
        return f"{fmt(round(value / 1e6, 3))} MΩ"
    if value >= 1e3:
        return f"{fmt(round(value / 1e3, 3))} kΩ"
    return f"{fmt(round(value, 2))} Ω"


def _si(value, unit):
    a = abs(value)
    for factor, prefix in ((1e6, "M"), (1e3, "k"), (1, ""), (1e-3, "m"), (1e-6, "µ")):
        if a >= factor or factor == 1e-6:
            return f"{fmt(round(value / factor, 3))} {prefix}{unit}"
    return f"{value} {unit}"


def _bands_to_value(colours):
    vals = [_COLOURS[c] for c in colours]
    if len(vals) in (3, 4):
        digits, mult, tol = vals[:2], vals[2], vals[3] if len(vals) == 4 else None
    elif len(vals) in (5, 6):
        digits, mult, tol = vals[:3], vals[3], vals[4]
    else:
        return None
    if any(d < 0 for d in digits):
        return None
    base = int("".join(map(str, digits)))
    value = base * (10 ** mult if mult >= 0 else (0.1 if mult == -1 else 0.01))
    tol_text = f" {_TOLERANCE[tol]}" if tol is not None and tol in _TOLERANCE else (" ±20%" if tol is None and len(vals) == 3 else "")
    return f"{' '.join(colours)} is {ohms(value)}{tol_text}."


def _value_to_bands(value):
    if value <= 0:
        return None
    exp = math.floor(math.log10(value)) - 1
    digits = round(value / 10 ** exp)
    if digits >= 100:
        digits //= 10
        exp += 1
    if exp < -2 or exp > 9:
        return None
    d1, d2 = divmod(digits, 10)
    mult = _COLOUR_NAMES[exp] if exp >= 0 else ("gold" if exp == -1 else "silver")
    exact = d1 * 10 + d2
    approx = abs(exact * 10 ** exp - value) / value > 0.005
    bands = f"{_COLOUR_NAMES[d1]}, {_COLOUR_NAMES[d2]}, {mult}, then gold for ±5%"
    note = " (nearest 2-digit value)" if approx else ""
    return f"A {ohms(value)} resistor is {bands}{note}."


def _parse_resistance(text):
    m = re.search(r"(\d+(?:\.\d+)?)\s*(k|kilo|m|meg|mega|r)?\s*(?:ohms?|ω|Ω)?\b", text.replace("Ω", " ohm").replace("ω", " ohm"))
    return m


def resistor(low):
    words = re.findall(r"[a-z]+", low)
    colours = [w for w in words if w in _COLOURS]
    if len(colours) >= 3 and (re.search(r"\b(resistor|resistance|ohms?|bands?|value|colou?r code|kitne ohm|kitna)\b", low)
                              or len(colours) == len([w for w in words if w not in ("is", "what", "the", "a", "an", "and")])):
        # keep the colours in the order said, ignoring filler words between them
        return _bands_to_value(colours[:6]) or None
    m = re.search(r"\b(?:colou?r code|colou?rs?|bands?)\b.*?(\d+(?:\.\d+)?)\s*(k|m|meg|r)?\s*(?:ohms?|ω|Ω)?\b", low) \
        if re.search(r"\b(?:colou?r code|colou?rs?|bands?)\b", low) and re.search(r"\b(resistor|ohms?|resistance|\d+\s*k)\b", low) else None
    if m:
        value = float(m.group(1)) * {"k": 1e3, "m": 1e6, "meg": 1e6, "r": 1}.get(m.group(2) or "", 1)
        return _value_to_bands(value)
    return None


_LED_VF = {"red": 2.0, "orange": 2.0, "yellow": 2.1, "green": 2.2, "blue": 3.2, "white": 3.2, "pink": 3.2,
           "laal": 2.0, "lal": 2.0, "hara": 2.2, "neela": 3.2, "safed": 3.2, "peela": 2.1}


def _next_e12(r):
    decade = 10 ** math.floor(math.log10(r))
    for step in _E12 + [10.0]:
        if step * decade >= r - 1e-9:
            return step * decade
    return 10 * decade


def led_resistor(low):
    if not re.search(r"\bled\b", low) or not re.search(r"\b(resistor|resistance|ohms?)\b", low):
        return None
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:v|volts?)\b", low)
    if not m:
        return None
    supply = float(m.group(1))
    colour = next((c for c in _LED_VF if re.search(r"\b" + c + r"\b", low)), "")
    vf = _LED_VF.get(colour, 2.0)
    cur = re.search(r"(\d+(?:\.\d+)?)\s*(?:ma|milliamps?)\b", low)
    amps = float(cur.group(1)) / 1000 if cur else 0.020
    name = f"a {colour} LED" if colour else "an LED"
    if colour in ("laal", "lal"):
        name = "a red LED"
    if supply <= vf:
        return f"{fmt(supply)} V isn't enough for {name}: it needs about {fmt(vf)} V just to light up."
    exact = (supply - vf) / amps
    pick = _next_e12(exact)
    real = (supply - vf) / pick
    power = real * real * pick
    watt = "¼ W is fine" if power < 0.2 else "use a ½ W resistor" if power < 0.45 else "use a 1 W resistor"
    return (f"For {name} on {fmt(supply)} V at {fmt(amps * 1000)} mA: ({fmt(supply)} − {fmt(vf)}) ÷ {fmt(amps)} = {ohms(exact)}, "
            f"so use the next standard value up, {ohms(pick)}. That gives about {fmt(round(real * 1000, 1))} mA ({watt}). "
            f"{'A 220 Ω is also a safe, common pick. ' if supply == 5 and vf <= 2.2 and pick < 220 else ''}"
            f"{'(I assumed a red LED, about 2 V.) ' if not colour else ''}"
            f"{'Careful: that leaves very little voltage for the resistor, so the brightness will vary a lot. A higher supply works better.' if supply - vf < 0.6 else ''}").strip()


_QTY = re.compile(r"(\d+(?:\.\d+)?)\s*(k|kilo|m|milli|mega|meg|u|µ|micro)?\s*(v|volts?|a|amps?|amperes?|ma|milliamps?|ohms?|ω|Ω|r|w|watts?|mw)\b")


def ohms_law(low):
    if not re.search(r"\b(ohm'?s law|current|voltage|resistance|power|kitna current|kitna voltage|kitni power|calculate|find)\b", low):
        return None
    if re.search(r"\bled\b", low):
        return None
    q = {}
    for num, prefix, unit in _QTY.findall(low.replace("Ω", " ohm")):
        v = float(num)
        prefix = prefix or ""
        if unit in ("ma", "milliamp", "milliamps"):
            q["I"] = v / 1000
        elif unit in ("mw",):
            q["P"] = v / 1000
        elif unit.startswith("v"):
            q["V"] = v * {"k": 1e3, "kilo": 1e3, "m": 1e-3, "milli": 1e-3}.get(prefix, 1)
        elif unit.startswith("a"):
            q["I"] = v * {"m": 1e-3, "milli": 1e-3, "u": 1e-6, "µ": 1e-6, "micro": 1e-6}.get(prefix, 1)
        elif unit.startswith("ohm") or unit in ("ω", "r"):
            q["R"] = v * {"k": 1e3, "kilo": 1e3, "m": 1e6, "meg": 1e6, "mega": 1e6}.get(prefix, 1)
        elif unit.startswith("w"):
            q["P"] = v * {"k": 1e3, "m": 1e-3, "milli": 1e-3}.get(prefix, 1)
    if "R" not in q:
        m = re.search(r"\b(\d+(?:\.\d+)?)\s*k\b(?!\s*(?:v|volts?|a|amps?|w|watts?)\b)", low)
        if m:
            q["R"] = float(m.group(1)) * 1e3
    if len(q) != 2:
        return None
    V, I, R, P = q.get("V"), q.get("I"), q.get("R"), q.get("P")
    try:
        if V is not None and R is not None:
            I, P = V / R, V * V / R
        elif V is not None and I is not None:
            R, P = V / I, V * I
        elif I is not None and R is not None:
            V, P = I * R, I * I * R
        elif P is not None and V is not None:
            I = P / V
            R = V / I
        elif P is not None and I is not None:
            V = P / I
            R = V / I
        elif P is not None and R is not None:
            I = math.sqrt(P / R)
            V = I * R
    except ZeroDivisionError:
        return None
    return (f"Voltage {_si(V, 'V')}, current {_si(I, 'A')}, resistance {ohms(R)}, power {_si(P, 'W')} "
            f"(V = I × R, P = V × I).")


# ----------------------------------------------------------------------------- little things

def chance(low):
    if re.fullmatch(r"(?:flip|toss)(?:\s+(?:a|the))?\s+coin|coin (?:flip|toss)|heads or tails|toss(?: karo| kar do)?|"
                    r"sikka (?:uchhalo|uchalo|uchaalo|uchhal do)|(?:ek\s+)?coin (?:toss|flip) (?:karo|kar do)", low):
        side = random.choice(["Heads", "Tails"])
        return say(f"{side}!", f"{side} aaya!", low)
    m = re.fullmatch(r"(?:roll|throw|phenko|fenko)\s+(?:a\s+|the\s+|(\d)\s+)?(?:dice|die|dices)|(?:dice|die) roll|"
                     r"(?:dice|pasa) (?:phenko|fenko|roll karo|daalo)", low)
    if m:
        n = int(m.group(1)) if m.group(1) else 1
        rolls = [random.randint(1, 6) for _ in range(max(1, min(n, 6)))]
        if len(rolls) == 1:
            return say(f"You rolled a {rolls[0]}.", f"{rolls[0]} aaya!", low)
        return say(f"You rolled {', '.join(map(str, rolls))} (total {sum(rolls)}).",
                   f"{', '.join(map(str, rolls))} aaye (total {sum(rolls)}).", low)
    m = re.fullmatch(r"(?:pick|choose|give me|tell me|say)?\s*(?:a\s+)?random number(?:\s+(?:between|from))?\s+(-?\d+)\s+(?:and|to|-)\s+(-?\d+)|"
                     r"(?:pick|choose)\s+a\s+number\s+(?:between|from)\s+(-?\d+)\s+(?:and|to)\s+(-?\d+)|"
                     r"(-?\d+)\s+(?:se|to)\s+(-?\d+)\s+(?:ke beech|tak)\s+(?:koi|ek)\s+number(?:\s+(?:batao|bolo|do))?", low)
    if m:
        a, b = [int(x) for x in m.groups() if x is not None][:2]
        lo, hi = min(a, b), max(a, b)
        n = random.randint(lo, hi)
        return say(f"Here you go: {n}.", f"Yeh lo: {n}.", low)
    return None


HELP_EN = """Here's what I can do right on this laptop (no AI needed for these):

- **Apps and sites:** “open chrome”, “youtube pe lo-fi chalao”, “close spotify”, “go to gmail”
- **Sound and screen:** “volume 50”, “mute”, “brightness 70”, “screen dim karo”, “take a screenshot”, “lock my pc”
- **Music:** “pause”, “next song”, “agla gaana”
- **Time:** “5 min timer”, “wake me at 7 am”, “remind me every hour to drink water”, “roz raat 9 baje yaad dilana revise karna”
- **Study:** “start study session”, “50 minute padhai”, “aaj kitna padha”, “good morning” for your daily briefing
- **To-do list:** “add DSA assignment to my list”, “meri list dikhao”, “mark DSA as done”
- **Your files and screen:** “find my physics notes”, then “open 1” or “summarize 1”; “summarize what I copied”; “explain my screen”
- **Quick answers:** “15% of 2400”, “18% gst on 1500”, “5 feet 8 inches in cm”, “how many days until 25 december”, “battery kitni hai”, “status report”
- **Electronics:** “brown black red resistor”, “color code for 4.7k”, “resistor for a red led on 5v”, “current through 220 ohm at 5v”
- **Hardware:** “turn on the lamp”, “fan band karo” (set it up on the Hardware page)

And of course: ask me anything, attach PDFs or code, or just chat."""

HELP_HI = """Main yeh sab is laptop par hi kar sakti hoon (inke liye AI ki zarurat bhi nahi):

- **Apps aur sites:** “chrome kholo”, “youtube pe lo-fi chalao”, “spotify band karo”
- **Awaaz aur screen:** “volume 50”, “mute karo”, “brightness kam karo”, “ss le lo”, “laptop lock karo”
- **Gaane:** “gaana roko”, “agla gaana”
- **Time:** “5 minute ka timer”, “subah 7 baje alarm lagao”, “har ghante paani peene ki yaad dilana”
- **Padhai:** “padhai mode on”, “50 minute padhai”, “aaj kitna padha”, “good morning” bolo toh aaj ka plan bataungi
- **To-do list:** “list mein DSA assignment daal do”, “meri list dikhao”, “DSA ho gaya”
- **Files aur screen:** “meri physics notes wali file dhundo”, phir “1 kholo” ya “summarize 1”; “jo copy kiya hai wo samjhao”; “screen pe kya hai”
- **Jaldi wale jawab:** “2400 ka 15 percent”, “5 km kitne miles”, “25 december mein kitne din bache hain”, “battery kitni hai”
- **Electronics:** “brown black red resistor”, “5v pe red led ke liye resistor”

Aur haan, kuch bhi poochho, PDF ya code bhejo, ya bas baatein karo."""

_HELP = re.compile(r"^(?:help|commands|what can you do|what all can you do|what do you do|what are your (?:features|commands|skills|abilities)|"
                   r"what commands (?:do you know|can i use|are there)|show (?:me )?(?:your |the )?commands|list (?:your |the )?commands|"
                   r"features|tum kya kya kar sakti ho|tum kya kar sakti ho|kya kya kar sakti ho|kya kar sakti ho|"
                   r"aap kya kya kar sakti ho|tumhare features|tumhare commands|what can i ask you|how can you help(?: me)?|"
                   r"tum kya kya kar sakti hai|kya kya kar sakte ho|tum kya kya kar sakte ho)$")


# ----------------------------------------------------------------------------- entry point

def answer(low, raw=""):
    """An instant answer to the cleaned-up message, or None. `raw` is the user's own wording (for language)."""
    if not low or len(low) > 200:
        return None
    lang_src = raw or low
    if _HELP.match(low):
        return HELP_HI if hinglish(lang_src) else HELP_EN
    for fn in (time_or_date, chance):
        out = fn(low)
        if out:
            return out
    out = days_until(low)
    if out:
        return out
    has_number = bool(re.search(r"\d", words_to_numbers(low)))
    if has_number or re.match(r"^(?:how many|ek\s)", low):
        for fn in (led_resistor, ohms_law, convert, calculate):
            try:
                out = fn(low)
            except (ValueError, ZeroDivisionError, OverflowError):
                out = None
            if out:
                return out
    out = resistor(low)
    if out:
        return out
    return None
