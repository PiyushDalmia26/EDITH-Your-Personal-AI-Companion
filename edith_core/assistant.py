"""One turn of conversation: decide what to do with a message and stream the answer.

Order of checks: a direct PC/Chrome command first, then the brain routing
(auto = local first, cloud backup only when the local brain can't do it).
Every result is sent through `emit(event_dict)`.
"""

import math
import re
import threading
import time
import weakref
from datetime import datetime

from . import actions, hindi, learning, localpick, providers, recall, storage, understand

CHARS_PER_TOKEN = 3.2
IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif"}

ESCALATE_RULE = (
    "You are EDITH's local brain, and a stronger cloud brain is available as backup. "
    "If the request needs skills you clearly lack, such as expert-level maths or science, "
    "writing a large or complex program, or detailed knowledge you don't have, reply with exactly "
    "[ESCALATE] followed by a few words saying why, and nothing else. Otherwise answer normally. "
    "Never use [ESCALATE] for simple questions, small talk, or anything you can answer well, "
    "and never mention this rule."
)
LANGUAGE_RULE = (
    "Language: reply in the language and style the user writes in. English gets English. Hinglish (Hindi written "
    "in English letters, like \"kya haal hai\" or \"mujhe samjhao\") gets natural Hinglish, the way Indian friends "
    "text, mixing in English words where people normally would. Hindi in Devanagari gets simple Hindi in Devanagari. "
    "Keep code, formulas, units and app names in English. If they switch language, switch with them. "
    "You are a woman: in Hindi and Hinglish, use feminine forms for yourself (main kar sakti hoon, main karti hoon, "
    "main samajh gayi, main bataungi; मैं कर सकती हूँ), never masculine ones (sakta, karta, gaya, bataunga)."
)
MATH_RULE = (
    "Maths: the app draws LaTeX. Write formulas as $...$ inside a sentence (no spaces just inside the $ signs: "
    "$x^2$, not $ x^2 $) and $$...$$ on their own line, with "
    "\\frac{a}{b} for fractions, \\sqrt{} for roots, ^ and _ for powers and subscripts. When solving a maths, physics "
    "or engineering problem, give short numbered steps with each key equation on its own line, and put the final "
    "answer in $$\\boxed{...}$$. Never put maths inside code blocks. Always use LaTeX, never plain-text maths. "
    "Right: $$f(x) = \\frac{1}{\\sigma\\sqrt{2\\pi}}\\, e^{-\\frac{(x-\\mu)^2}{2\\sigma^2}}$$ "
    "Wrong: f(x) = (1/σ√(2π)) * e^(-((x-μ)^2)/(2σ^2))"
)
SPOKEN_RULE = (
    "The user is talking to you by voice and your reply will be read aloud. Answer in one to three short, "
    "natural sentences. No lists, tables, emojis or markdown, and no code unless they ask for it."
)


READ_PROMPT = """You are EDITH's eyes. Another AI model will answer the user, and it cannot see the picture: it will only \
know what you write. Do not solve anything.

If the picture shows a question, problem, exercise, exam paper or code to work on, start your reply with QUESTION: and \
then copy it out completely and exactly, in reading order:
- every word, number, unit and symbol of the question
- every answer option with its label, like (A), (B), (C), (D)
- the question type if it's written (single correct, one or more correct, integer, numerical, matrix match, paragraph)
- every diagram, graph, circuit, table or figure, described in words: what is drawn, every label and value, directions, \
angles, connections and which parts touch
- maths in LaTeX between $ signs, like $\\frac{1}{2}mv^2$ or $\\int_0^1 x^2\\,dx$
- every power and limit exactly: a bracket raised to a power (like $\\left(\\dots\\right)^{x/n}$), $\\lim_{n \\to \\infty}$, \
sums and integrals with their limits. Look twice at small superscripts and subscripts: they are easy to miss
- for a product or series written with dots, copy every term shown before and after the dots exactly as printed, \
like $(x+n)\\left(x+\\frac{n}{2}\\right)\\cdots\\left(x+\\frac{n}{n}\\right)$. Don't guess or "fix" the pattern
- for code, the code exactly, in a code block, and any error message
If more than one question is shown, copy all of them, numbered as in the picture. If a part is unreadable, write \
[unreadable] there. Don't add hints, steps, answers or comments.

If the picture has no question or problem to work on (a photo, a scene, an ordinary screen), reply with just the word OTHER."""

_SOLUTION_START = re.compile(r"^\s*(?:\*\*|#+\s*)?(?:solution|let'?s solve|to solve|step 1\b|answer\s*:|final answer)",
                             re.I | re.M)


_ASKING = re.compile(r"\?\s*$|^(?:what|why|how|who|when|where|which|is|are|can|could|should|do|does|kya|kyu|kyun|"
                     r"kaise|kaun|kab|kahan|kitna|kitni|tell me|explain|batao)\b", re.I)


def _fact_from_chat(messages):
    """For "remember this": what you just told me, or my short answer if you had asked a question. Commands in
    between ("remember this" said twice, "open youtube") are skipped, and replies to commands are never saved."""
    looked = 0
    for i in range(len(messages) - 2, -1, -1):
        m = messages[i]
        if m.get("role") != "user":
            continue
        said = localpick.user_words(m.get("content") or "").strip()
        if not said or actions.detect(said):
            looked += 1
            if looked >= 3:
                return ""
            continue
        if not _ASKING.search(said) and 3 <= len(said) <= 400:
            return said.rstrip(" .!")
        reply = next((r.get("content") or "" for r in messages[i + 1:-1] if r.get("role") == "assistant"), "")
        reply = re.sub(r"<think>.*?</think>", "", reply, flags=re.S).strip()
        if reply and "```" not in reply and len(reply) <= 300:
            return re.sub(r"\s+", " ", reply).rstrip(" .!")
        return ""
    return ""


def _last_words(messages):
    """The latest question plus the one before, to pick the memories that matter for it."""
    users = [m.get("content") or "" for m in messages if m.get("role") == "user"]
    return " ".join(users[-2:])[-2000:]


def build_system_prompt(settings, provider, model, can_escalate=False, spoken=False, question="", earlier=""):
    now = datetime.now().astimezone()
    parts = [settings.get("persona") or storage.DEFAULT_PERSONA]
    about = storage.relevant_memory(settings, question)
    if about:
        parts.append("What the user has told you about themselves:\n" + about)
    if earlier:
        parts.append("From the user's other chats with you (real history: use it if it helps answer, and don't add to it "
                     "or mention it unless it's relevant):\n" + earlier)
    parts.append(
        f"Current date and time: {now.strftime('%A, %d %B %Y, %I:%M %p')} ({now.tzname()}).\n"
        f"You are currently running on: {providers.LABELS.get(provider, provider)} ({model})."
    )
    parts.append("You can't open apps, websites or files, or control the PC, yourself: the EDITH app does that "
                 "only when the user gives a direct command. Never say you opened, clicked or did something "
                 "on the PC.")
    parts.append(LANGUAGE_RULE)
    if spoken:
        parts.append(SPOKEN_RULE)
    else:
        parts.append(MATH_RULE)
    if can_escalate:
        parts.append(ESCALATE_RULE)
    return "\n\n".join(parts)


def clean_messages(raw):
    messages = []
    for m in raw if isinstance(raw, list) else []:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
            continue
        content = m.get("content") if isinstance(m.get("content"), str) else ""
        images = []
        if m["role"] == "user":
            for img in m.get("images") or []:
                if isinstance(img, dict) and img.get("mime") in IMAGE_TYPES and isinstance(img.get("data"), str):
                    images.append({"mime": img["mime"], "data": img["data"]})
        if m["role"] == "assistant" and not content.strip():
            continue
        messages.append({"role": m["role"], "content": content, "images": images})
    return messages


def fit_for_local(messages, budget_chars):
    """Keep the newest messages that fit the local model's memory. Returns (messages, last_too_long)."""
    last = messages[-1]
    if len(last["content"]) > budget_chars:
        trimmed = dict(last, content=last["content"][:budget_chars] +
                       "\n\n[...the rest was cut because it's too long for the local model's memory]")
        return [trimmed], True
    kept, used = [last], len(last["content"])
    for m in reversed(messages[:-1]):
        used += len(m["content"])
        if used > budget_chars:
            break
        kept.append(m)
    kept.reverse()
    while kept and kept[0]["role"] != "user":
        kept.pop(0)
    return kept, False


class Stopped(Exception):
    """The user pressed stop."""


def _as_her(stream):
    """Her answer, with her own words about herself in the feminine ("sakti hoon", not "sakta hoon"): small local
    models slip into the masculine forms. Thinking passes through untouched. See hindi.feminine."""
    she = hindi.FeminineStream()
    for kind, text in stream:
        if kind == "text":
            text = she.feed(text)
            if not text:
                continue
        yield kind, text
    rest = she.flush()
    if rest:
        yield "text", rest


# ------------------------------------------------------------------ "she's got it, stop re-checking"
# Small thinking models often reach the right answer and then check it again and again for minutes. When the last
# answers she reaches while thinking are the same one (say "the answer is (B)" three times), and she has thought for
# a while, EDITH stops the thinking and has her write that answer up. "Answer now" does the same whenever you like.
THINKING_NOW = weakref.WeakSet()       # answers whose local brain is thinking right now ("Answer now" reaches them)
SETTLE_AFTER_CHARS = 3000               # about a minute of thinking on a laptop: a quick answer is never cut short
_ANSWER_SAID = [
    re.compile(r"\b(?i:(?:the\s+)?(?:final\s+|correct\s+|right\s+)?answer|correct (?:option|choice)|right (?:option|choice))"
               r"\s+(?i:is|should be|would be|must be|=|:)\s*(?i:option\s*|choice\s*)?\(?([A-D])\)?(?![A-Za-z0-9])(?!\s*\?)"),
    re.compile(r"\b(?i:option|choice)\s*\(?([A-D])\)?\s+(?i:is)\s+(?i:correct|right|the (?:correct |right )?answer)\b(?!\s*\?)"),
    re.compile(r"\b(?i:so|therefore|thus|hence)\s*,?\s*\(([A-D])\)(?!\s*\?)"),
    re.compile(r"\b(?i:which|that|this|it)\s+(?i:is|matches|corresponds to|gives|would be|must be)\s+(?i:option|choice)\s*"
               r"\(?([A-D])\)?(?![A-Za-z0-9])(?!\s*\?)"),
    re.compile(r"\b(?i:that's|it's|so it's)\s+(?i:option|choice)\s*\(?([A-D])\)?(?![A-Za-z0-9])(?!\s*\?)"),
    # a number or a fraction: "the answer is 4", "the probability is 129/182", "the required probability = \frac{129}{182}"
    re.compile(r"\b(?i:(?:the\s+)?(?:final\s+|required\s+)?(?:answer|probability))\s+(?i:is|should be|would be|must be|comes out to|"
               r"equals|=|:)\s*\$?\s*(-?\d+(?:\.\d+)?(?:\s*/\s*\d+)?|\\[dt]?frac\{\d+\}\{\d+\})"
               r"(?!\d)(?!\.\d)(?![,;]?\s*(?:[-+*/^×·(]|\\[a-z]))(?!\s*\?)"),     # a full stop ends the answer
    re.compile(r"\\boxed\{((?:[^{}]|\{[^{}]*\})+)\}"),
]


def _answer_key(raw):
    a = re.sub(r"\\left|\\right|\\[,;!]|\\text\{([^{}]*)\}|[\s$]", lambda m: m.group(1) or "", raw or "")
    a = re.sub(r"\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}", r"(\1)/(\2)", a)
    letter = re.fullmatch(r"\(?([A-Da-d])\)?", a)
    if letter:
        return f"({letter.group(1).upper()})"
    frac = re.fullmatch(r"\(?(-?\d+)\)?/\(?(\d+)\)?", a)
    if frac and int(frac.group(2)):
        n, d = int(frac.group(1)), int(frac.group(2))
        g = math.gcd(n, d) or 1
        return f"{n // g}/{d // g}" if d // g != 1 else str(n // g)        # 1290/1820, 129/182 and \frac{129}{182} are one answer
    return a


def settled_answer(thought):
    """The answer she keeps arriving at while thinking, or None if she hasn't settled on one.
    Settled = at least 3 of the last 4 answers she reached are the same as the latest one."""
    found = []
    for pattern in _ANSWER_SAID:
        for m in pattern.finditer(thought or ""):
            found.append((m.start(), m.end(), _answer_key(m.group(1))))
    said, end = [], -1
    for start, stop, key in sorted(found):
        if key and start >= end:                    # two patterns matching the same words count once
            said.append(key)
            end = stop
    recent = said[-4:]
    return recent[-1] if len(recent) >= 3 and recent.count(recent[-1]) >= 3 else None


class Turn:
    def __init__(self, emit, settings=None, cancel=None):
        self.emit = emit
        self.settings = settings or storage.load_settings()
        self.cancel = cancel or threading.Event()
        self.answer_now = threading.Event()       # you pressed "Answer now"
        self.gen = None
        self.job = None      # which job Auto picked a local model for ("code", "reason"...)

    def close(self):
        if self.gen is not None:
            try:
                self.gen.close()
            except Exception:
                pass
            self.gen = None

    def _pump(self):
        for kind, text in self.gen:
            if self.cancel.is_set():
                raise Stopped()
            if text or kind == "unthink":
                yield kind, text

    # ------------------------------------------------------------------ entry point
    def respond(self, mode, model, messages, force=None, allow_cloud=False, spoken=False, allow_actions=True):
        """Answer the last user message. Emits start/route/text/thinking/action/task/confirm/error/done."""
        started = time.time()
        try:
            if mode not in storage.MODES:
                raise providers.ProviderError("Unknown brain")
            if not messages or messages[-1]["role"] != "user":
                raise providers.ProviderError("There's no message to answer.")
            self.emit({"type": "start"})
            command, understood = None, None
            if allow_actions and force is None and not messages[-1]["images"]:
                from . import hardware
                said = messages[-1]["content"]
                if understand.waiting():                 # she asked "Did you mean ...?"
                    reply = understand.answer(said)
                    if reply == "yes":
                        waited = understand.take()
                        command, understood = waited["command"], waited["said"]
                    elif reply == "no":
                        understand.clear()
                        self._quick_reply("Okay, I won't do that.", started)
                        return
                    else:
                        understand.clear()               # you moved on: forget the question
                if command is None:
                    command = hardware.detect(said, self.settings) or actions.detect(said)
                if command is None and understand.worth_trying(said, self.settings, self._after_command(messages)):
                    understood, command = self._understand(said, messages)
                    if command and understand.needs_yes(command):
                        self._quick_reply(understand.ask_first(command, understood, said), started, model="understand")
                        return
            if not (command and command.kind == "learn" and command.target in ("yes", "no")):
                learning.clear_offer()               # "should I remember that?" only waits for the very next message
            if command and command.kind == "remember" and (command.extra or {}).get("from_chat"):
                command.target = _fact_from_chat(messages)
            if command and command.kind not in actions.ALWAYS_OK and not self.settings.get("pc_control", True):
                self.emit({"type": "route", "provider": "edith", "model": "off", "reason": None, "escalated": False})
                self.emit({"type": "text", "text": "Commands are switched off, so I can't do that right now. Turn on "
                                                   "“Let EDITH carry out commands” in Voice & control."})
                self.emit({"type": "done", "seconds": round(time.time() - started, 1)})
                return
            if command and command.kind == "ask":
                messages = self._gather(command, messages)
                if messages is None:
                    self.emit({"type": "done", "seconds": round(time.time() - started, 1)})
                    return
                command = None
            if command:
                self._command(command, mode, messages, understood=understood)
                self.emit({"type": "done", "seconds": round(time.time() - started, 1)})
                return
            if mode == "auto":
                self._auto(model, messages, force, allow_cloud, spoken)
            else:
                if mode == "ollama":
                    if not model:
                        raise providers.ProviderError("Pick a model first.")
                    was_auto = model == "auto"
                    if was_auto:
                        model, self.job = localpick.pick(messages, self.settings)
                        if not model:
                            raise providers.ProviderError("Download a local model first (Brains).")
                    if messages[-1]["images"]:
                        models = providers.ollama_models()
                        seeing = self._seeing_model(model, [m["id"] for m in models])
                        if seeing:
                            model, messages = self._picture(seeing, None if was_auto else model, messages, models)
                        else:
                            model = self._seeing_model(model)     # none can see: the model explains
                    budget = int(self.settings["context_length"] * CHARS_PER_TOKEN) - 3000
                    messages, _ = fit_for_local(messages, max(budget, 2000))
                self._run(mode, model, messages, spoken=spoken)
            self.emit({"type": "done", "seconds": round(time.time() - started, 1)})
        except providers.ProviderError as e:
            self.emit({"type": "error", "message": str(e)})
        except Stopped:
            self.emit({"type": "stopped"})
        finally:
            self.close()

    # ------------------------------------------------------------------ commands
    def _gather(self, command, messages):
        """Screen, clipboard or file questions: add what EDITH read to the message, then let a brain answer.
        Returns the new messages, or None if there was nothing to read (the reason is already shown)."""
        from . import finder
        question = messages[-1]["content"]
        try:
            extra = finder.gather(command, question)
        except finder.GatherError as e:
            self._note(str(e))
            return None
        except Exception as e:  # a missing package, a locked clipboard...
            self._note(f"I couldn't read that: {e}")
            return None
        self.emit({"type": "attach", "content": extra["content"], "images": extra["images"],
                   "attachments": extra["attachments"]})
        return messages[:-1] + [dict(messages[-1], content=extra["content"], images=extra["images"])]

    def _note(self, text):
        self.emit({"type": "route", "provider": "edith", "model": "ask", "reason": None, "escalated": False})
        self.emit({"type": "text", "text": text})

    def _command(self, command, mode, messages=(), understood=None):
        self.emit({"type": "route", "provider": "edith", "model": command.kind, "reason": None, "escalated": False})
        result = actions.execute(command, mode=mode, settings=self.settings)
        if result.task_id:
            self.emit({"type": "task", "task_id": result.task_id})
        text = result.text
        if understood:
            text += f"\n\n(I understood that as “{understood}”.)"
            said = messages[-1].get("content", "") if messages and messages[-1].get("role") == "user" else ""
            if result.ok and said and not understand.follow_up(said, True):     # "thoda aur" depends on the chat: not learned
                text += learning.offer_understood(said, understood, command)
        elif result.ok and command.kind in learning.LEARNABLE:
            text += self._learning_offer(command, messages)
        self.emit({"type": "text", "text": text})

    def _quick_reply(self, text, started, model="edith"):
        self.emit({"type": "route", "provider": "edith", "model": model, "reason": None, "escalated": False})
        self.emit({"type": "text", "text": text})
        self.emit({"type": "done", "seconds": round(time.time() - started, 1)})

    def _after_command(self, messages):
        """Was your previous message a command (so a short "thoda aur karo" now is a follow-up to it)?"""
        users = [m for m in messages[:-1] if m.get("role") == "user"]
        if not users:
            return False
        prev = users[-1].get("content") or ""
        from . import hardware
        return bool(actions.detect(prev) or hardware.detect(prev, self.settings) or learning.lookup(prev, fuzzy=True)
                    or understand.worth_trying(prev, self.settings))

    def _understand(self, said, messages=()):
        """A request EDITH didn't recognise: a small local brain rewrites it into one of her own commands, and her own
        command reader checks the rewrite (see understand.py). It sees the last few messages, so "thoda aur karo"
        after "volume up" works. Returns (rewrite, command) or (None, None)."""
        model = understand.model_for(self.settings)
        if not model:
            return None, None
        settings = dict(self.settings, temperature=0, num_predict=40, context_length=2048)
        earlier = understand.context(messages[:-1])
        self.gen = providers.ollama_chat(model, understand.system_prompt(self.settings),
                                         [{"role": "user", "content": understand.ask_text(said, earlier), "images": []}],
                                         settings)
        reply = ""
        try:
            for kind, text in self._pump():
                if kind == "text":
                    reply += text
                    if len(reply) > 240:
                        break
        except providers.ProviderError:
            return None, None
        finally:
            self.close()
        rewrite = understand.clean(reply)
        if not rewrite:
            return None, None
        from . import hardware
        command = hardware.detect(rewrite, self.settings) or actions.detect(rewrite)
        if not command or command.kind not in understand.ALLOWED:
            return None, None
        storage.log_activity("brain", f"{model} understood “{said[:60]}” as “{rewrite}”.")
        return rewrite, command

    def _learning_offer(self, command, messages):
        """You said something she didn't get, then said it another way and it worked: offer to remember the link."""
        users = [m for m in messages[:-1] if m.get("role") == "user"]
        if not users or users[-1].get("images") or not messages or messages[-1].get("role") != "user":
            return ""
        prev = users[-1].get("content") or ""
        from . import hardware
        if actions.detect(prev) or hardware.detect(prev, self.settings):
            return ""                                  # she understood that one fine
        return learning.maybe_offer(prev, messages[-1]["content"], command)

    # ------------------------------------------------------------------ brains
    def _run(self, provider, model, messages, reason=None, escalated=False, spoken=False):
        key = storage.get_key(provider) if provider != "ollama" else None
        if provider != "ollama":
            if not key:
                raise providers.ProviderError(f"No API key saved for {providers.LABELS[provider]}. Add one in Brains.")
            model = self.settings["models"].get(provider) or model or providers.default_model(provider, key)
        system = build_system_prompt(self.settings, provider, model, spoken=spoken, question=_last_words(messages),
                                     earlier=self._earlier(provider, messages))
        self.emit({"type": "route", "provider": provider, "model": model, "reason": reason, "escalated": escalated,
                   "job": self.job if provider == "ollama" else None})
        self._sent_text = False
        settings = self._brain_settings(provider, spoken)
        if provider == "ollama":
            stream = _as_her(self._local_stream(model, system, messages, settings))
        else:
            self.gen = providers.stream_chat(provider, model, system, messages, settings, key)
            stream = _as_her(self._pump())
        for kind, text in stream:
            if kind == "text":
                self._sent_text = True
            self.emit({"type": kind, "text": text})
        self.close()

    def _local_stream(self, model, system, messages, settings):
        """The local brain's answer, watched while she thinks. If the answers she reaches keep being the same one
        (or you press "Answer now"), her thinking is stopped and she writes the answer from it. Every local answer
        goes through here, in every mode (Local only, and Auto: local first)."""
        self.gen = providers.ollama_chat(model, system, messages, settings)
        thought, checked, stop, watch = "", 0, None, True
        self.answer_now.clear()
        THINKING_NOW.add(self)
        try:
            for kind, text in self._pump():
                yield kind, text
                if not watch:
                    continue
                if kind in ("text", "unthink"):          # her answer has started (or it was never real thinking)
                    watch = False
                    THINKING_NOW.discard(self)
                    continue
                thought += text
                if self.answer_now.is_set() and thought.strip():
                    stop = ("you", None)
                    break
                if len(thought) >= SETTLE_AFTER_CHARS and len(thought) - checked >= 300:
                    checked = len(thought)
                    answer = settled_answer(thought)
                    if answer:
                        stop = ("auto", answer)
                        break
        finally:
            THINKING_NOW.discard(self)
        if not stop:
            return
        self.close()                                  # stops Ollama thinking
        by, answer = stop
        self.emit({"type": "settled", "by": by, "answer": answer})
        storage.log_activity("brain", f"{model} kept re-checking {answer}: asked it to write the answer." if answer
                             else f"You asked {model} to answer now.")
        self.gen = providers.ollama_answer_now(model, system, messages, thought, settings)
        yield from self._pump()

    def _earlier(self, provider, messages):
        """What your other chats say about this question (memory across chats), if this brain may see it."""
        if not recall.allowed(self.settings, provider) or not messages:
            return ""
        try:
            return recall.search(localpick.user_words(messages[-1].get("content") or ""), messages[:-1])
        except Exception as e:                       # memory across chats must never break an answer
            storage.log_activity("brain", f"Couldn't search earlier chats: {str(e)[:100]}")
            return ""

    def _brain_settings(self, provider, spoken=False):
        """Auto's maths model always thinks first when it can (much better at maths, and the thinking goes into
        the "Thought process" box instead of the answer). Spoken questions stay quick."""
        if provider == "ollama" and self.job == "reason" and not spoken:
            return dict(self.settings, local_thinking=True)
        return self.settings

    def _local_problem(self, model, messages):
        try:
            providers.ollama_version()
        except providers.ProviderError:
            return "the local brain (Ollama) isn't running", model
        models = providers.ollama_models()
        installed = [m["id"] for m in models]
        if not installed:
            return "no local model is downloaded yet", model
        was_auto = model == "auto"
        if was_auto:
            model, self.job = localpick.pick(messages, self.settings, models)
        if model not in installed:
            model = installed[0]
        if messages[-1]["images"]:
            seeing = self._seeing_model(model, installed)
            if seeing is None:
                return "it needs to look at an image, and the local model can't see", model, messages
            model, messages = self._picture(seeing, None if was_auto else model, messages, models)
        elif any(localpick.unread_picture(m) for m in messages[-6:]):
            model = self._seeing_model(model, installed) or model   # a follow-up about a picture: keep a model that can see it
        return None, model, messages

    def _picture(self, seeing, chosen, messages, models):
        """A picture of a question: the model that can see copies it out, then the best brain for the job
        solves it (Auto: the maths or code model; otherwise the model the user picked, if it can't see).
        Returns (model, messages). Photos, and pictures the solver could look at itself, go straight to `seeing`."""
        last = messages[-1]
        task = localpick.picture_task(last["content"])
        if task == "look":
            return seeing, messages
        roles = localpick.roles(self.settings, models)
        if chosen:
            if not localpick.solves_better(chosen, seeing, models):
                return seeing, messages
            solvers = {chosen}
        else:
            solvers = {roles["reason"]["model"], roles["code"]["model"]} - {None, ""}
        if not solvers or solvers == {seeing}:
            return seeing, messages
        if "<picture_text" in last["content"]:          # read already (answering again, or you fixed it): solve straight away
            read, content = None, last["content"]
            m = re.search(r'<picture_text read_by="([^"]*)">\n?(.*?)\n?</picture_text>', content, re.S)
            if m:
                self.emit({"type": "read", "stage": "done", "model": m.group(1), "text": m.group(2).strip()})
        else:
            read = self._read_picture(seeing, last, task)
            if not read:
                return seeing, messages
            content = (f"{last['content']}\n\n[The user attached a picture. Another model read it for you, because "
                       f"you can't see pictures. It may have small reading mistakes.]\n"
                       f'<picture_text read_by="{seeing}">\n{read}\n</picture_text>')
            self.emit({"type": "attach", "content": content, "images": last["images"], "attachments": []})
        job = localpick.solver_job(localpick.user_words(last["content"]) + "\n" + (read or content))
        solver = chosen or roles[job]["model"] or roles["reason"]["model"] or seeing
        if not chosen:
            self.job = job
        can_see = "vision" in (providers.ollama_capabilities(solver) or [])
        return solver, messages[:-1] + [dict(last, content=content, images=last["images"] if can_see else [])]

    def _read_picture(self, seeing, last, task):
        """Have the seeing model copy out the question in the picture. Returns the text, or None if it isn't one."""
        self.emit({"type": "read", "stage": "start", "model": seeing})
        words = localpick.user_words(last["content"])
        ask = "Copy out the question in this picture." + (f" The user wrote: {words}" if words else "")
        settings = dict(self.settings, temperature=0.1, local_thinking=False, num_predict=1500)
        if "thinking" in (providers.ollama_capabilities(seeing) or []):
            # A reader that always thinks (like the plain qwen3-vl:4b) spends its room thinking before it writes
            # anything. 1,500 tokens ran out mid-thought, nothing was copied, and the picture model answered itself.
            # Give it room to think and still write the question out, and tell it to think about reading only.
            ctx = max(int(self.settings.get("context_length") or 8192), 8192)
            settings.update(context_length=ctx, num_predict=ctx - 2500)
            ask += (" Think only about reading the picture correctly, not about solving it. Keep your thinking short, "
                    "then write QUESTION: and the copy.")
        text, thought = "", ""
        self.gen = providers.ollama_chat(seeing, READ_PROMPT, [{"role": "user", "content": ask, "images": last["images"]}],
                                         settings)
        try:
            for kind, piece in self._pump():
                if kind == "text":
                    text += piece
                elif kind == "thinking":
                    thought += piece
                elif kind == "unthink":
                    text = thought + text
        except providers.ProviderError as e:
            storage.log_activity("brain", f"{seeing} couldn't read the picture: {str(e)[:120]}")
            text = ""
        finally:
            self.close()
        text = text.strip()
        if re.match(r"^\W*OTHER\b", text, re.I) or len(text) < 12:
            ran_out = len(text) < 12 and bool(thought.strip())
            if ran_out:
                storage.log_activity("brain", f"{seeing} thought about the picture but didn't copy the question out.")
            self.emit({"type": "read", "stage": "skip", "model": seeing, "why": "ran_out" if ran_out else "other"})
            return None
        text = re.sub(r"^\W*QUESTION\s*:\s*", "", text, flags=re.I)
        cut = _SOLUTION_START.search(text)
        if cut and cut.start() > 40:
            text = text[:cut.start()].rstrip()          # a small model that started solving anyway
        text = "\n".join(line + "$" if line.replace("$$", "").count("$") % 2 else line for line in text.splitlines())
        self.emit({"type": "read", "stage": "done", "model": seeing, "text": text})
        # The reader has handed the question over: take it out of memory so the model that solves it gets all the
        # RAM. (It never keeps what it saw anyway: every request starts fresh.)
        threading.Thread(target=providers.ollama_unload, args=(seeing,), daemon=True).start()
        storage.log_activity("brain", f"{seeing} read the question in a picture for the next brain.")
        return text

    @staticmethod
    def _seeing_model(model, installed=None):
        """`model` if it can look at images, else another downloaded model that can (so pictures stay on the
        laptop), else None (or `model` itself when called for Local-only mode, which then explains)."""
        caps = providers.ollama_capabilities(model)
        if not caps or "vision" in caps:
            return model
        for other in installed if installed is not None else [m["id"] for m in providers.ollama_models()]:
            if other != model and "vision" in providers.ollama_capabilities(other):
                return other
        return None if installed is not None else model

    def _escalate(self, backup, messages, reason, allow_cloud, spoken):
        if not backup:
            if storage.EDITION == "local" or not storage.CLOUD_PROVIDERS:
                tip = (" Download a local model that can see images, like gemma3:4b, in Brains." if "image" in reason
                       else " Try a bigger local model in Brains.")
                raise providers.ProviderError(f"EDITH's local brain can't do this ({reason}).{tip}")
            raise providers.ProviderError(
                f"EDITH's local brain can't do this ({reason}), and no backup brain is connected. "
                "Add a Gemini, Claude or ChatGPT key in Brains" +
                (", or download gemma3:4b, a local model that can see images." if "image" in reason else "."))
        if self.settings.get("confirm_cloud") and not allow_cloud:
            self.emit({"type": "confirm", "provider": backup, "reason": reason})
            return
        # The chosen backup first, then any other connected cloud brain, in case one is out of credit or down.
        order = [backup] + [p for p in storage.CLOUD_PROVIDERS if p != backup and storage.get_key(p)]
        why = reason
        for i, provider in enumerate(order):
            storage.log_activity("escalation", f"Handed a question to {providers.LABELS[provider]}: {why}.")
            try:
                return self._run(provider, "", messages, reason=why, escalated=True, spoken=spoken)
            except providers.ProviderError as e:
                self.close()
                if self._sent_text or i == len(order) - 1:
                    raise
                storage.log_activity("escalation", f"{providers.LABELS[provider]} didn't answer: {str(e)[:120]}")
                why = f"{reason}; {providers.LABELS[provider]} didn't answer"

    def _auto(self, model, messages, force, allow_cloud, spoken):
        backup = storage.pick_backup(self.settings)
        if force == "cloud":
            return self._escalate(backup, messages, "you asked for a stronger brain", True, spoken)

        problem, model, read_messages = self._local_problem(model, messages)
        if problem and force == "local":
            raise providers.ProviderError(f"The local brain can't do this: {problem}.")
        if problem:
            return self._escalate(backup, messages, problem, allow_cloud, spoken)

        budget = max(int(self.settings["context_length"] * CHARS_PER_TOKEN) - 3000, 2000)
        local_messages, too_long = fit_for_local(read_messages, budget)
        if too_long and backup and force != "local":
            return self._escalate(backup, messages,
                                  "the message and files are too long for the local model's memory", allow_cloud, spoken)

        can_escalate = bool(backup) and force != "local"
        system = build_system_prompt(self.settings, "ollama", model, can_escalate, spoken, question=_last_words(messages),
                                     earlier=self._earlier("ollama", messages))
        self.emit({"type": "route", "provider": "ollama", "model": model, "reason": None, "escalated": False, "job": self.job})
        stream = _as_her(self._local_stream(model, system, local_messages, self._brain_settings("ollama", spoken)))
        buffer, decided, sent_any = "", not can_escalate, False
        try:
            for kind, text in stream:
                if kind in ("thinking", "unthink"):
                    self.emit({"type": kind, "text": text})
                    continue
                if decided:
                    self.emit({"type": "text", "text": text})
                    sent_any = True
                    continue
                buffer += text
                head = buffer.lstrip()
                if head.startswith("[ESCALATE"):
                    if "\n" in head or len(head) > 240:
                        break
                    continue
                if "[ESCALATE".startswith(head):
                    continue  # could still become the escalation marker
                decided = True
                self.emit({"type": "text", "text": buffer})
                sent_any = True
        except providers.ProviderError as e:
            self.close()
            if sent_any or not backup or force == "local":
                raise
            return self._escalate(backup, messages, f"the local brain hit a problem ({e})", allow_cloud, spoken)
        self.close()
        head = buffer.lstrip()
        if not decided and head.startswith("[ESCALATE"):
            why = head[len("[ESCALATE"):].lstrip("]:- ").split("\n")[0].strip().rstrip(".")
            why = why[:160] or "it needs a stronger brain"
            return self._escalate(backup, messages, f"the local model said: {why}", allow_cloud, spoken)
        if not decided and buffer:
            self.emit({"type": "text", "text": buffer})


def complete(provider, model, system, messages, settings, timeout_s=120):
    """Non-streaming helper: returns the whole answer text from one brain (used by the Chrome agent)."""
    key = storage.get_key(provider) if provider != "ollama" else None
    if provider == "ollama" and model in ("", "auto"):
        model = localpick.best_for("reason", settings)
    if provider != "ollama" and not model:
        model = settings["models"].get(provider) or providers.default_model(provider, key)
    quiet = dict(settings, local_thinking=False)
    gen = providers.stream_chat(provider, model, system, messages, quiet, key)
    out, thought, start = [], [], time.time()
    try:
        for kind, text in gen:
            if kind == "text":
                out.append(text)
            elif kind == "thinking":
                thought.append(text)
            elif kind == "unthink":
                out = thought + out
            if time.time() - start > timeout_s:
                break
    finally:
        gen.close()
    return "".join(out), model
