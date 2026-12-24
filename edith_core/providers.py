"""EDITH's brains: a local model through Ollama, or Claude, ChatGPT and Gemini
through their APIs. Every brain streams back the same simple events:
("text", chunk) for the answer and ("thinking", chunk) for visible reasoning.

Only the Python standard library is used, so nothing extra has to be installed.
"""

import json
import threading
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

LABELS = {"auto": "EDITH Auto", "ollama": "Local model", "anthropic": "Claude", "openai": "ChatGPT", "gemini": "Gemini"}

def _base(env, official):
    """Official HTTPS address. A test override is accepted only if it points at this computer,
    so nothing can quietly redirect your API keys to someone else's server."""
    override = (os.environ.get(env) or "").rstrip("/")
    if override and re.match(r"^http://(127\.0\.0\.1|localhost)(:\d+)?$", override):
        return override
    return official


ANTHROPIC_BASE = _base("EDITH_ANTHROPIC_BASE", "https://api.anthropic.com")
OPENAI_BASE = _base("EDITH_OPENAI_BASE", "https://api.openai.com")
GEMINI_BASE = _base("EDITH_GEMINI_BASE", "https://generativelanguage.googleapis.com")


class ProviderError(Exception):
    """An error with a message that is fine to show to the user."""


def _ollama_host():
    raw = (os.environ.get("EDITH_OLLAMA_HOST") or os.environ.get("OLLAMA_HOST") or "127.0.0.1:11434").strip()
    if not raw.startswith(("http://", "https://")):
        raw = "http://" + raw
    scheme, rest = raw.split("://", 1)
    rest = rest.rstrip("/")
    if rest.startswith("0.0.0.0"):
        rest = "127.0.0.1" + rest[len("0.0.0.0"):]
    if ":" not in rest.split("/")[0]:
        rest += ":11434"
    return f"{scheme}://{rest}"


OLLAMA_HOST = _ollama_host()


# ---------------------------------------------------------------- HTTP helpers

def _friendly_http_error(provider, code, detail):
    message = ""
    try:
        obj = json.loads(detail)
        err = obj.get("error", obj)
        if isinstance(err, dict):
            message = err.get("message") or err.get("type") or ""
        elif isinstance(err, str):
            message = err
    except (ValueError, AttributeError):
        message = detail[:300]
    name = LABELS.get(provider, provider)
    if code in (401, 403) and provider != "ollama":
        return f"{name} rejected the API key ({message or code}). Check the key and try again."
    if code == 429:
        return f"{name} says you've hit a usage or rate limit: {message or 'try again in a minute'}."
    if code == 404 and provider == "ollama":
        return f"Ollama couldn't find that model. {message}".strip()
    if code == 404:
        return f"{name} couldn't find that model ({message or 'not found'}). Pick another model."
    if code >= 500:
        return f"{name} had a server problem ({code}). Try again shortly."
    return f"{name} error {code}: {message or 'request failed'}"


def _open(provider, url, data=None, headers=None, method=None, timeout=60):
    body = json.dumps(data).encode("utf-8") if data is not None else None
    hdrs = {"Accept": "*/*"}
    if body is not None:
        hdrs["Content-Type"] = "application/json"
    hdrs.update(headers or {})
    req = urllib.request.Request(url, data=body, headers=hdrs, method=method or ("POST" if body is not None else "GET"))
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        raise ProviderError(_friendly_http_error(provider, e.code, detail)) from None
    except urllib.error.URLError as e:
        if provider == "ollama":
            raise ProviderError("EDITH can't reach Ollama, the program that runs local models. "
                                "Make sure Ollama is installed and running.") from None
        raise ProviderError(f"Couldn't connect to {LABELS.get(provider, provider)}: {e.reason}. "
                            "Check your internet connection.") from None
    except (TimeoutError, OSError) as e:
        raise ProviderError(f"{LABELS.get(provider, provider)} took too long to answer ({e}).") from None


def _get_json(provider, url, headers=None, timeout=20):
    with _open(provider, url, headers=headers, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _sse(resp):
    """Yield (event, data) pairs from a server-sent-events response."""
    event, data_lines = None, []
    for raw in resp:
        line = raw.decode("utf-8", "replace").rstrip("\r\n")
        if not line:
            if data_lines:
                yield event, "\n".join(data_lines)
            event, data_lines = None, []
            continue
        if line.startswith(":"):
            continue
        field, _, value = line.partition(":")
        if value.startswith(" "):
            value = value[1:]
        if field == "event":
            event = value
        elif field == "data":
            data_lines.append(value)
    if data_lines:
        yield event, "\n".join(data_lines)


# ---------------------------------------------------------------- Ollama (local)

_capabilities_cache = {}


def ollama_version():
    return _get_json("ollama", OLLAMA_HOST + "/api/version", timeout=3).get("version", "")


def ollama_models():
    data = _get_json("ollama", OLLAMA_HOST + "/api/tags", timeout=5)
    models = []
    for m in data.get("models", []):
        name = m.get("name") or m.get("model")
        if not name:
            continue
        details = m.get("details") or {}
        size_gb = (m.get("size") or 0) / 1e9
        extra = details.get("parameter_size") or (f"{size_gb:.1f} GB" if size_gb else "")
        models.append({"id": name, "label": f"{name} ({extra})" if extra else name, "bytes": int(m.get("size") or 0)})
    models.sort(key=lambda x: x["id"])
    return models


def ollama_capabilities(model):
    if model in _capabilities_cache:
        return _capabilities_cache[model]
    try:
        with _open("ollama", OLLAMA_HOST + "/api/show", {"model": model}, timeout=10) as resp:
            info = json.loads(resp.read().decode("utf-8"))
        caps = set(info.get("capabilities") or [])
    except (ProviderError, ValueError):
        caps = set()
    _capabilities_cache[model] = caps
    return caps


ALWAYS_THINKS = re.compile(r"deepseek-r1|(?:^|[-_:./])r1(?:$|[-_:.])|qwq|magistral|phi4-(?:mini-)?reasoning|deepscaler|"
                           r"openthinker|exaone-deep|gpt-oss|-thinking(?:$|[-_:.])", re.I)


# How a model starts when it "thinks out loud" in the answer itself: "Okay, the user asked...", "Let me think...",
# "We are given...". Ordinary answers ("Okay! Here's the code", "Sure, ...") don't start like this.
_THINK_OPEN = re.compile(
    r"\s*(?:<think>"
    r"|(?:okay|ok|alright|all right|hmm+|so|well|right)\b[,.!]?\s+(?:so\s+|now\s+|let'?s see\s*,?\s*)?"
    r"(?:the user|i need|i should|i have to|i'll|i will|i must|let me|let'?s|we need|we are|we have|first\b|i'm (?:going|trying))"
    r"|let me (?:think|see|figure|start|recall|work|break|try|check|understand|analy[sz]e)"
    r"|let'?s (?:see|think|break|figure|start|tackle|analy[sz]e)"
    r"|the user (?:is asking|asked|wants|said|has|just|is|needs)|first,? i (?:need|should|will|'ll|must)"
    r"|i need to (?:figure|think|recall|write|explain|solve|find|answer|respond|understand)|we are (?:given|asked|going|to))",
    re.I)


def guard_thinking(gen):
    """Some local models think out loud inside the answer whatever they're told. That part goes out as "thinking"
    (the hidden box, never read aloud). If such a model never marks where its thinking ends, an "unthink" at the
    end tells the window to show it as the answer after all."""
    buf, mode = "", None                 # mode None: still deciding; "think": inside thinking; "text": the answer
    trim = False                         # just after the thinking: drop the blank lines before the answer
    try:
        for kind, piece in gen:
            if kind == "text" and mode == "text" and trim:
                piece = piece.lstrip()
                if not piece:
                    continue
                trim = False
            if kind != "text" or mode == "text":
                yield kind, piece
                continue
            buf += piece
            if mode is None:
                if "</think>" not in buf and len(buf) < 80 and "\n" not in buf.strip():
                    continue                 # too little to tell yet
                mode = "think" if ("</think>" in buf or _THINK_OPEN.match(buf)) else "text"
                if mode == "text":
                    yield "text", buf
                    buf = ""
                    continue
                buf = re.sub(r"^\s*<think>", "", buf)
            end = buf.find("</think>")
            if end != -1:
                if buf[:end].strip():
                    yield "thinking", buf[:end]
                rest = buf[end + len("</think>"):].lstrip()
                mode, buf, trim = "text", "", not rest
                if rest:
                    yield "text", rest
            elif len(buf) > 8:
                yield "thinking", buf[:-8]       # hold back a possible half-written "</think>"
                buf = buf[-8:]
        if mode is None and buf:
            yield "text", buf
        elif mode == "think":
            if buf:
                yield "thinking", buf
            yield "unthink", ""
    finally:
        if hasattr(gen, "close"):
            gen.close()


# The local brain EDITH used last. With "one brain in memory" on, it's unloaded before a different one starts, so
# two models never sit in RAM together (switching brains then takes a few seconds while the next one loads).
_in_memory = {"model": None}
_in_memory_lock = threading.Lock()


def _make_room(model, settings):
    """One brain in memory at a time, but only when memory is short: if the next model fits next to the last one,
    both stay loaded, so going back (picture reader -> maths brain -> picture reader) doesn't reload anything."""
    with _in_memory_lock:
        before, _in_memory["model"] = _in_memory["model"], model
    if before and before != model and settings.get("one_brain", True) and not _fits_alongside(model):
        ollama_unload(before)


_sizes = {"at": 0.0, "bytes": {}}


def _model_bytes(model):
    if time.time() - _sizes["at"] > 300:
        try:
            with urllib.request.urlopen(OLLAMA_HOST + "/api/tags", timeout=5) as r:
                _sizes["bytes"] = {m.get("name"): int(m.get("size") or 0) for m in json.loads(r.read()).get("models", [])}
            _sizes["at"] = time.time()
        except Exception:
            pass
    return _sizes["bytes"].get(model) or _sizes["bytes"].get(model + ":latest") or 4_000_000_000


def _fits_alongside(model):
    """Is there room for this model (plus 1.5 GB to spare) without unloading the one before?"""
    try:
        import psutil
        free = int(os.environ.get("EDITH_TEST_FREE_RAM") or psutil.virtual_memory().available)
    except Exception:
        return False
    return free > _model_bytes(model) * 1.3 + 1_500_000_000


# ---- how long each step took, from Ollama's own numbers (set when an answer ends, in the thread that read it)
_stats = threading.local()


def _remember_stats(model, obj):
    _stats.value = {"model": model, "load": obj.get("load_duration", 0) / 1e9,
                    "prompt_tokens": obj.get("prompt_eval_count", 0), "prompt": obj.get("prompt_eval_duration", 0) / 1e9,
                    "tokens": obj.get("eval_count", 0), "write": obj.get("eval_duration", 0) / 1e9}


def take_stats():
    """The numbers of the last local answer in this thread (or None), and forget them."""
    value = getattr(_stats, "value", None)
    _stats.value = None
    return value


def gpu_share(model):
    """How much of a loaded model sits on the graphics chip: 100 = all on the GPU, 0 = all on the CPU, None = unknown."""
    try:
        with urllib.request.urlopen(OLLAMA_HOST + "/api/ps", timeout=3) as r:
            for m in json.loads(r.read()).get("models", []):
                if m.get("name") in (model, model + ":latest") or m.get("model") in (model, model + ":latest"):
                    size = int(m.get("size") or 0)
                    return round(100 * int(m.get("size_vram") or 0) / size) if size else None
    except Exception:
        pass
    return None


def ollama_unload(model):
    """Ask Ollama to take a model out of memory now (it loads again by itself the next time it's needed)."""
    with _in_memory_lock:
        if _in_memory["model"] == model:
            _in_memory["model"] = None
    try:
        resp = _open("ollama", OLLAMA_HOST + "/api/generate", {"model": model, "keep_alive": 0}, timeout=20)
        resp.read()
        resp.close()
        return True
    except Exception:
        return False


def ollama_delete(model):
    """Delete a downloaded model from this laptop (Ollama frees its disk space). It can be downloaded again later."""
    ollama_unload(model)                      # take it out of memory first, if it's loaded
    resp = _open("ollama", OLLAMA_HOST + "/api/delete", {"model": model}, method="DELETE", timeout=60)
    resp.read()
    resp.close()
    _capabilities_cache.pop(model, None)


# Models that use the ChatML layout (<|im_start|>...): Qwen, QwQ. For them, "answer now" ends the thinking
# exactly where it stopped and lets the model carry on straight into its answer.
_CHATML = re.compile(r"qwen|qwq", re.I)


def ollama_answer_now(model, system, messages, thought, settings, hint=None):
    """Stop a model that keeps re-checking: it writes its answer from the thinking it has already done. `hint` is the
    answer its thinking reached most often: the write-up is told to end on it, so it doesn't drift at the last step."""
    return guard_thinking(_answer_now(model, system, messages, thought, settings, hint))


def _answer_now(model, system, messages, thought, settings, hint=None):
    if not _CHATML.search(model):
        # Other families: ask again with the thinking so far, and tell it to stop checking and write the answer.
        ask = ("Stop checking now. Your thinking so far (below) has already worked this out. Don't start over: write the "
               "final solution and the answer clearly." +
               (f" Your thinking reached {hint} most often, so finish with that answer." if hint else "") +
               "\n\n<your_thinking>\n" + thought[-6000:] + "\n</your_thinking>")
        yield from _ollama_chat(model, system, list(messages) + [{"role": "user", "content": ask, "images": []}],
                                dict(settings, num_predict=4000))
        return
    _make_room(model, settings)
    ctx = int(settings.get("context_length", 8192))
    prompt = f"<|im_start|>system\n{system}<|im_end|>\n"
    for m in messages:
        prompt += f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n"
    room = max(2000, int(ctx * 3.2) - len(prompt) - 9000)          # the question and the answer must still fit
    if len(thought) > room:
        thought = thought[:800] + "\n…\n" + thought[-(room - 800):]
    close = (f"\n\nI've checked this enough times. The answer I kept getting is {hint}, so that is my final answer. "
             f"Now I'll write the final solution clearly and finish with {hint}.\n" if hint else
             "\n\nI've thought about this long enough. Now I'll write the final solution clearly from what I've worked "
             "out, and give one final answer.\n")
    prompt += "<|im_start|>assistant\n<think>\n" + thought.rstrip() + close + "</think>\n\n"
    options = {"temperature": float(settings.get("temperature", 0.7)), "num_ctx": ctx, "num_predict": 2500}
    if not settings.get("use_gpu", True):
        options["num_gpu"] = 0
    resp = _open("ollama", OLLAMA_HOST + "/api/generate",
                 {"model": model, "prompt": prompt, "raw": True, "stream": True, "options": options}, timeout=900)
    try:
        for raw in resp:
            line = raw.strip()
            if not line:
                continue
            obj = json.loads(line)
            if obj.get("error"):
                raise ProviderError(f"Ollama: {obj['error']}")
            if obj.get("thinking"):
                yield ("thinking", obj["thinking"])
            if obj.get("response"):
                yield ("text", obj["response"])
            if obj.get("done"):
                _remember_stats(model, obj)
                break
    finally:
        resp.close()


def ollama_chat(model, system, messages, settings):
    return guard_thinking(_ollama_chat(model, system, messages, settings))


def _ollama_chat(model, system, messages, settings):
    caps = ollama_capabilities(model)
    _make_room(model, settings)
    can_see = not caps or "vision" in caps
    if messages and messages[-1].get("images") and not can_see:
        raise ProviderError(f"{model} can't look at images. Remove the image, or download a model "
                            "that can see, like gemma3:4b.")
    options = {
        "temperature": float(settings.get("temperature", 0.7)),
        "num_ctx": int(settings.get("context_length", 8192)),
    }
    if not settings.get("use_gpu", True):
        options["num_gpu"] = 0  # run entirely on the CPU
    if settings.get("num_predict"):
        options["num_predict"] = int(settings["num_predict"])   # a cap on the reply's length
    for key in ("repeat_penalty", "repeat_last_n", "top_p"):
        if settings.get(key) is not None:
            options[key] = settings[key]
    msgs = [{"role": "system", "content": system}]
    for m in messages:
        item = {"role": m["role"], "content": m["content"]}
        if m.get("images") and can_see:
            item["images"] = [img["data"] for img in m["images"]]
        msgs.append(item)
    body = {"model": model, "messages": msgs, "stream": True, "options": options}
    if settings.get("keep_alive") is not None:
        body["keep_alive"] = settings["keep_alive"]        # 0: unload as soon as this answer is done
    if "thinking" in caps:
        # Models like DeepSeek-R1 think whatever we ask, and with thinking "off" their reasoning ends up inside the
        # answer. For them thinking is always on, so Ollama keeps it separate (the "Thought process" box).
        # Any model that can think thinks into its own channel (the hidden "Thinking" box). Asking it not to think
        # doesn't reliably work: the plain qwen3:4b, for one, is an always-thinking build, and then its reasoning
        # pours into the answer.
        body["think"] = True
    # Local models on integrated graphics can take a while to load, so wait patiently.
    resp = _open("ollama", OLLAMA_HOST + "/api/chat", body, timeout=900)
    try:
        for raw in resp:
            line = raw.strip()
            if not line:
                continue
            obj = json.loads(line)
            if obj.get("error"):
                raise ProviderError(f"Ollama: {obj['error']}")
            msg = obj.get("message") or {}
            if msg.get("thinking"):
                yield ("thinking", msg["thinking"])
            if msg.get("content"):
                yield ("text", msg["content"])
            if obj.get("done"):
                _remember_stats(model, obj)
                break
    finally:
        resp.close()


def ollama_pull(model):
    """Download a model, yielding progress dicts from Ollama."""
    resp = _open("ollama", OLLAMA_HOST + "/api/pull", {"model": model, "stream": True}, timeout=600)
    try:
        for raw in resp:
            line = raw.strip()
            if not line:
                continue
            obj = json.loads(line)
            if obj.get("error"):
                raise ProviderError(f"Download failed: {obj['error']}")
            yield obj
    finally:
        resp.close()
    _capabilities_cache.pop(model, None)


def find_ollama_exe():
    exe = shutil.which("ollama")
    if exe:
        return exe
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA", "")
        candidate = Path(local) / "Programs" / "Ollama" / "ollama.exe"
        if candidate.exists():
            return str(candidate)
    return None


def start_ollama(wait_seconds=20):
    """Start `ollama serve` in the background if it isn't running. Returns True when reachable."""
    try:
        ollama_version()
        return True
    except ProviderError:
        pass
    exe = find_ollama_exe()
    if not exe:
        return False
    kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL}
    if sys.platform == "win32":
        kwargs["creationflags"] = 0x08000000 | 0x00000008  # CREATE_NO_WINDOW | DETACHED_PROCESS
    else:
        kwargs["start_new_session"] = True
    try:
        subprocess.Popen([exe, "serve"], **kwargs)
    except OSError:
        return False
    deadline = time.time() + wait_seconds
    while time.time() < deadline:
        time.sleep(0.5)
        try:
            ollama_version()
            return True
        except ProviderError:
            continue
    return False


# ---------------------------------------------------------------- Claude (Anthropic)

def _anthropic_headers(key):
    return {"x-api-key": key, "anthropic-version": "2023-06-01"}


def anthropic_models(key):
    data = _get_json("anthropic", ANTHROPIC_BASE + "/v1/models?limit=100", _anthropic_headers(key))
    models = [{"id": m["id"], "label": m.get("display_name") or m["id"]} for m in data.get("data", []) if m.get("id")]
    default = next((m["id"] for m in models if "sonnet" in m["id"]), models[0]["id"] if models else "")
    return models, default


def anthropic_chat(key, model, system, messages):
    msgs = []
    for m in messages:
        if m["role"] == "user" and m.get("images"):
            content = [{"type": "image", "source": {"type": "base64", "media_type": img["mime"], "data": img["data"]}}
                       for img in m["images"]]
            content.append({"type": "text", "text": m["content"] or "Please look at this image."})
        else:
            content = m["content"] or "(empty)"
        msgs.append({"role": m["role"], "content": content})
    body = {"model": model, "max_tokens": 8192, "system": system, "messages": msgs, "stream": True}
    resp = _open("anthropic", ANTHROPIC_BASE + "/v1/messages", body, _anthropic_headers(key), timeout=300)
    try:
        for _event, data in _sse(resp):
            obj = json.loads(data)
            kind = obj.get("type")
            if kind == "content_block_delta":
                delta = obj.get("delta") or {}
                if delta.get("type") == "text_delta":
                    yield ("text", delta.get("text", ""))
                elif delta.get("type") == "thinking_delta":
                    yield ("thinking", delta.get("thinking", ""))
            elif kind == "error":
                raise ProviderError("Claude: " + ((obj.get("error") or {}).get("message") or "request failed"))
            elif kind == "message_stop":
                break
    finally:
        resp.close()


# ---------------------------------------------------------------- ChatGPT (OpenAI)

_OPENAI_SKIP = re.compile(r"(audio|realtime|tts|transcribe|whisper|embedding|image|dall-e|moderation|search|"
                          r"instruct|davinci|babbage|computer-use|deep-research|sora|codex)", re.I)


def openai_models(key):
    data = _get_json("openai", OPENAI_BASE + "/v1/models", {"Authorization": f"Bearer {key}"})
    items = [m for m in data.get("data", []) if m.get("id")]
    items = [m for m in items if re.match(r"^(gpt-|o\d|chatgpt-)", m["id"]) and not _OPENAI_SKIP.search(m["id"])]
    items.sort(key=lambda m: m.get("created", 0), reverse=True)
    models = [{"id": m["id"], "label": m["id"]} for m in items]
    default = next((m["id"] for m in models if m["id"].startswith("gpt-") and "-pro" not in m["id"]
                    and "nano" not in m["id"] and not re.search(r"\d{4}-\d{2}-\d{2}$", m["id"])),
                   models[0]["id"] if models else "")
    return models, default


def openai_chat(key, model, system, messages):
    items = []
    for m in messages:
        if m["role"] == "user" and m.get("images"):
            parts = [{"type": "input_text", "text": m["content"] or "Please look at this image."}]
            parts += [{"type": "input_image", "image_url": f"data:{img['mime']};base64,{img['data']}"}
                      for img in m["images"]]
            items.append({"role": "user", "content": parts})
        else:
            items.append({"role": m["role"], "content": m["content"] or "(empty)"})
    body = {"model": model, "instructions": system, "input": items, "stream": True, "store": False}
    resp = _open("openai", OPENAI_BASE + "/v1/responses", body, {"Authorization": f"Bearer {key}"}, timeout=300)
    try:
        for event, data in _sse(resp):
            if data.strip() == "[DONE]":
                break
            obj = json.loads(data)
            kind = obj.get("type") or event
            if kind == "response.output_text.delta":
                yield ("text", obj.get("delta", ""))
            elif kind == "response.reasoning_summary_text.delta":
                yield ("thinking", obj.get("delta", ""))
            elif kind == "error":
                err = obj.get("error") if isinstance(obj.get("error"), dict) else obj
                raise ProviderError("ChatGPT: " + (err.get("message") or "request failed"))
            elif kind == "response.failed":
                err = ((obj.get("response") or {}).get("error") or {})
                raise ProviderError("ChatGPT: " + (err.get("message") or "request failed"))
            elif kind == "response.completed":
                break
    finally:
        resp.close()


# ---------------------------------------------------------------- Gemini (Google)

_GEMINI_SKIP = re.compile(r"(embedding|tts|image|imagen|live|native-audio|aqa|veo|robotics|computer-use)", re.I)


def _version_key(name):
    nums = [int(n) for n in re.findall(r"\d+", name.split("gemini-")[-1])[:2]]
    return nums + [0] * (2 - len(nums))


def gemini_models(key):
    data = _get_json("gemini", GEMINI_BASE + "/v1beta/models?pageSize=1000", {"x-goog-api-key": key})
    models = []
    for m in data.get("models", []):
        name = (m.get("name") or "").replace("models/", "")
        if "gemini" not in name or _GEMINI_SKIP.search(name):
            continue
        if "generateContent" not in (m.get("supportedGenerationMethods") or []):
            continue
        models.append({"id": name, "label": m.get("displayName") or name})
    models.sort(key=lambda m: (_version_key(m["id"]), m["id"]), reverse=True)
    stable_flash = [m["id"] for m in models if "flash" in m["id"]
                    and not re.search(r"(preview|exp|lite|latest|\d{3,})", m["id"])]
    # Hydrogen is the fast Gemini 4 model and the only one on the free tier; then the newest regular Flash.
    hydrogen = [m["id"] for m in models if re.fullmatch(r"gemini-\d+(\.\d+)?-hydrogen", m["id"])]
    plain_flash = [m["id"] for m in models if re.fullmatch(r"gemini-\d+(\.\d+)?-flash", m["id"])]
    default = (hydrogen or plain_flash or stable_flash or [m["id"] for m in models] or [""])[0]
    return models, default


def gemini_chat(key, model, system, messages):
    contents = []
    for m in messages:
        parts = [{"inline_data": {"mime_type": img["mime"], "data": img["data"]}} for img in m.get("images") or []]
        parts.append({"text": m["content"] or "Please look at this image."})
        contents.append({"role": "model" if m["role"] == "assistant" else "user", "parts": parts})
    body = {"contents": contents, "systemInstruction": {"parts": [{"text": system}]}}
    url = f"{GEMINI_BASE}/v1beta/models/{model}:streamGenerateContent?alt=sse"
    resp = _open("gemini", url, body, {"x-goog-api-key": key}, timeout=300)
    try:
        for _event, data in _sse(resp):
            obj = json.loads(data)
            if isinstance(obj, dict) and obj.get("error"):
                raise ProviderError("Gemini: " + (obj["error"].get("message") or "request failed"))
            block = (obj.get("promptFeedback") or {}).get("blockReason")
            if block:
                raise ProviderError(f"Gemini refused this request ({block}).")
            for cand in obj.get("candidates") or []:
                for part in (cand.get("content") or {}).get("parts") or []:
                    if part.get("text"):
                        yield ("thinking" if part.get("thought") else "text", part["text"])
    finally:
        resp.close()


# ---------------------------------------------------------------- dispatch

def _cloud_allowed(provider):
    from . import storage
    if provider != "ollama" and provider not in storage.CLOUD_PROVIDERS:
        raise ProviderError("This is EDITH Local: it never uses cloud brains.")


def list_models(provider, key=None):
    """Return (models, default_model_id) for a provider."""
    _cloud_allowed(provider)
    if provider == "ollama":
        models = ollama_models()
        return models, (models[0]["id"] if models else "")
    if provider == "anthropic":
        return anthropic_models(key)
    if provider == "openai":
        return openai_models(key)
    if provider == "gemini":
        return gemini_models(key)
    raise ProviderError("Unknown brain")


_default_cache = {}


def default_model(provider, key):
    """Best default model for a cloud brain, cached for 10 minutes."""
    cached = _default_cache.get(provider)
    if cached and cached[0] == key[-6:] and time.time() - cached[1] < 600:
        return cached[2]
    _models, default = list_models(provider, key)
    _default_cache[provider] = (key[-6:], time.time(), default)
    return default


def stream_chat(provider, model, system, messages, settings, key=None):
    _cloud_allowed(provider)
    if provider == "ollama":
        return ollama_chat(model, system, messages, settings)
    if not key:
        raise ProviderError(f"No API key saved for {LABELS.get(provider, provider)}. Add one in Settings.")
    if provider == "anthropic":
        return anthropic_chat(key, model, system, messages)
    if provider == "openai":
        return openai_chat(key, model, system, messages)
    if provider == "gemini":
        return gemini_chat(key, model, system, messages)
    raise ProviderError("Unknown brain")
