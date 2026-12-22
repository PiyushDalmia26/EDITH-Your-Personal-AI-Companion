"""Your own stuff: find files on the laptop, read what you copied, and look at your screen.

- "find my physics notes" searches Desktop, Documents, Downloads, Pictures, Videos, Music (and OneDrive,
  and other drives like D:) by file name. Then "open 1", "show 2 in folder" or "summarize 1".
- "summarize what I copied" reads the clipboard (text, an image like a Win+Shift+S snip, or copied files).
- "explain my screen" takes a screenshot (EDITH hides her own window for a moment) and asks a brain
  that can see images.

Nothing is read until you ask, and only what you asked about is sent to a brain. EDITH never opens
programs or scripts from search results (only documents, pictures, music, videos and folders), and
won't read files that look like they hold passwords or keys.
"""
import base64
import io
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from . import storage

WINDOWS = sys.platform == "win32"
DRY_RUN = bool(os.environ.get("EDITH_DRY_ACTIONS")) or not WINDOWS
LAST_DRY = []
RESULT_TTL = 20 * 60
MAX_READ_BYTES = 25 * 1024 * 1024
MAX_CLIP_CHARS = 60_000

_SKIP_DIRS = {"appdata", "application data", "$recycle.bin", "system volume information", "windows", "program files",
              "program files (x86)", "programdata", "node_modules", ".git", ".venv", "venv", "env", "__pycache__",
              "site-packages", ".cache", ".vscode", ".idea", "msys64", "recovery", "perflogs", "boot", "intel",
              "windowsapps", "packages", "local settings", "cookies", "temp", "tmp", ".gradle", ".m2", ".npm",
              ".nuget", "dist-packages", "build", ".tox", "edith-browser", "window-profile"}
SAFE_OPEN = {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".pps", ".ppsx", ".xls", ".xlsx", ".csv", ".txt", ".md", ".rtf",
             ".odt", ".ods", ".odp", ".epub", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".heic", ".tif",
             ".tiff", ".svg", ".mp3", ".wav", ".m4a", ".flac", ".aac", ".ogg", ".wma", ".mp4", ".mkv", ".avi",
             ".mov", ".webm", ".wmv", ".zip", ".rar", ".7z"}
READABLE = {".pdf", ".docx", ".pptx", ".txt", ".md", ".csv", ".tsv", ".json", ".py", ".ipynb", ".c", ".cpp", ".h",
            ".hpp", ".java", ".js", ".ts", ".html", ".css", ".tex", ".m", ".r", ".sql", ".xml", ".yaml", ".yml",
            ".log", ".ino", ".v", ".vhd", ".asm", ".go", ".rs", ".kt", ".cs", ".php", ".rb", ".sh"}
_SECRET_NAME = re.compile(r"(password|passwd|credential|secret|private[ _-]?key|id_rsa|id_ed25519|\.env$|\.pem$|\.key$|"
                          r"\.kdbx?$|\.pfx$|\.p12$|wallet|seed[ _-]?phrase|recovery[ _-]?codes?)", re.I)
_IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".heic", ".tif", ".tiff", ".svg"}
_VIDEOS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv"}
_AUDIO = {".mp3", ".wav", ".m4a", ".flac", ".aac", ".ogg", ".wma"}
_TYPES = {
    "pdf": {".pdf"}, "pdfs": {".pdf"}, "ppt": {".ppt", ".pptx"}, "ppts": {".ppt", ".pptx"}, "pptx": {".pptx"},
    "slides": {".ppt", ".pptx", ".pdf"}, "presentation": {".ppt", ".pptx"}, "presentations": {".ppt", ".pptx"},
    "word": {".doc", ".docx"}, "docx": {".docx"}, "excel": {".xls", ".xlsx", ".csv"}, "sheet": {".xls", ".xlsx", ".csv"},
    "spreadsheet": {".xls", ".xlsx", ".csv"}, "xlsx": {".xlsx"}, "csv": {".csv"},
    "photo": _IMAGES, "photos": _IMAGES, "image": _IMAGES, "images": _IMAGES, "pic": _IMAGES, "pics": _IMAGES,
    "picture": _IMAGES, "pictures": _IMAGES, "screenshot": _IMAGES, "screenshots": _IMAGES, "photu": _IMAGES,
    "video": _VIDEOS, "videos": _VIDEOS, "song": _AUDIO, "songs": _AUDIO, "audio": _AUDIO, "recording": _AUDIO | _VIDEOS,
    "zip": {".zip", ".rar", ".7z"}, "python": {".py", ".ipynb"}, "notebook": {".ipynb"}, "jupyter": {".ipynb"},
    "arduino": {".ino"}, "sketch": {".ino"}, "txt": {".txt"}, "text": {".txt", ".md"},
}
_GENERIC = {"my", "the", "a", "an", "file", "files", "folder", "folders", "document", "documents", "doc", "docs",
            "called", "named", "with", "name", "of", "for", "in", "on", "from", "wali", "wala", "wale", "ki", "ka", "ke",
            "mera", "meri", "mere", "laptop", "pc", "computer", "system", "some", "that", "this", "all", "copy", "saved",
            "downloaded", "latest", "recent", "new", "old", "is", "where", "me", "mujhe", "jo", "which", "kahan", "and"}
_SOFT = {"notes", "note"}
_ALIASES = {"chapter": "ch", "ch": "chapter", "assignment": "assgn", "lecture": "lec", "lec": "lecture",
            "experiment": "exp", "exp": "experiment", "question": "q", "questions": "qs"}

_last = {"items": [], "ts": 0.0, "query": ""}


def _say(en, hi, text):
    from .smart import say
    return say(en, hi, text)


# ============================================================================= searching

def search_roots():
    env = os.environ.get("EDITH_SEARCH_ROOTS")
    if env:
        return [Path(p) for p in env.split(os.pathsep) if p and Path(p).is_dir()]
    home = Path.home()
    roots = []
    if WINDOWS:
        try:
            from ctypes import windll, create_unicode_buffer
            for csidl in (16, 5, 39, 14, 13):        # Desktop, Documents, Pictures, Videos, Music (OneDrive-aware)
                buf = create_unicode_buffer(260)
                if windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf) == 0 and buf.value:
                    roots.append(Path(buf.value))
        except Exception:
            pass
    for name in ("Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music", "OneDrive"):
        roots.append(home / name)
    if WINDOWS:
        try:
            import psutil
            sysdrive = (os.environ.get("SystemDrive", "C:") + "\\").upper()
            for part in psutil.disk_partitions(all=False):
                if "fixed" in (part.opts or "") and part.mountpoint.upper() != sysdrive:
                    roots.append(Path(part.mountpoint))
        except Exception:
            pass
    seen, out = set(), []
    for r in roots:
        try:
            key = str(r.resolve()).lower()
        except OSError:
            continue
        if r.is_dir() and key not in seen and not any(key.startswith(s + os.sep) for s in seen):
            seen.add(key)
            out.append(r)
    return out


def _tokens(name):
    name = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
    name = re.sub(r"([A-Za-z])(\d)|(\d)([A-Za-z])", lambda m: f"{m.group(1) or m.group(3)} {m.group(2) or m.group(4)}", name)
    return [t for t in re.split(r"[^a-z0-9]+", name.lower()) if t]


def _word_score(w, tokens, joined):
    alias = _ALIASES.get(w)
    best = 0.0
    for t in tokens:
        if t == w or (alias and t == alias):
            return 3.0
        if len(w) >= 3 and t.startswith(w):
            best = max(best, 2.0)
        elif len(t) >= 4 and w.startswith(t) and len(w) - len(t) <= 3:
            best = max(best, 1.5)
    if not best and len(w) >= 4 and w in joined:
        best = 1.5
    return best


def parse_query(query):
    words = [w for w in re.findall(r"[a-z0-9]+", query.lower())]
    exts = set()
    core, soft = [], []
    for w in words:
        if w in _TYPES:
            exts |= _TYPES[w]
        elif w in _SOFT:
            soft.append(w)
        elif w not in _GENERIC:
            core.append(w)
    want_folder = bool(re.search(r"\bfolders?\b", query.lower()))
    if not core and soft:
        core, soft = soft, []
    return core, soft, exts, want_folder


def search(query, roots=None, limit=5, budget_s=4.0, max_entries=250_000):
    """The best matches for the words in `query`: [{"path", "name", "where", "modified", "is_dir"}]."""
    core, soft, exts, want_folder = parse_query(query)
    if not core and not exts:
        return []
    roots = roots if roots is not None else search_roots()
    home = Path.home()
    found = []
    start, seen = time.time(), 0
    for root in roots:
        stack = [(str(root), 0, [])]
        while stack:
            if time.time() - start > budget_s or seen > max_entries:
                break
            folder, depth, parents = stack.pop()
            try:
                with os.scandir(folder) as it:
                    entries = list(it)
            except OSError:
                continue
            for e in entries:
                seen += 1
                name = e.name
                if name.startswith((".", "~$", "$")) or name.lower() in ("desktop.ini", "thumbs.db"):
                    continue
                try:
                    is_dir = e.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                if is_dir and name.lower() in _SKIP_DIRS:
                    continue
                stem, ext = (name, "") if is_dir else os.path.splitext(name)
                ext = ext.lower()
                if is_dir and depth < 8:
                    stack.append((e.path, depth + 1, (parents + [name])[-3:]))
                if exts and (is_dir or ext not in exts):
                    continue
                if not is_dir and not exts and ext in (".lnk", ".url", ".ini", ".tmp", ".crdownload", ".part"):
                    continue
                tokens = _tokens(stem)
                joined = "".join(tokens)
                score, ok = 0.0, True
                parent_tokens = [t for p in parents for t in _tokens(p)]
                for w in core:
                    s = _word_score(w, tokens, joined)
                    if not s:
                        ps = _word_score(w, parent_tokens, "".join(parent_tokens))
                        s = 1.0 if ps else 0.0
                    if not s:
                        ok = False
                        break
                    score += s
                if not ok:
                    continue
                score += sum(1.0 for w in soft if _word_score(w, tokens, joined))
                if is_dir:
                    score += 1.0 if want_folder else -0.5
                elif exts:
                    score += 1.0
                try:
                    mtime = e.stat(follow_symlinks=False).st_mtime
                except OSError:
                    mtime = 0
                if not core:
                    score = 1.0
                found.append((score, mtime, e.path, is_dir))
    found.sort(key=lambda f: (f[0], f[1]), reverse=True)
    out, seen_paths = [], set()
    floor = found[0][0] * 0.5 if found and core else -99     # drop weak matches when there are strong ones
    for score, mtime, path, is_dir in found:
        if score < floor:
            break
        key = os.path.normcase(os.path.realpath(path))
        if key in seen_paths:
            continue                    # the same file reached through two roots (e.g. OneDrive and Documents)
        seen_paths.add(key)
        if len(out) >= limit:
            break
        p = Path(path)
        try:
            where = str(p.parent.relative_to(home))
        except ValueError:
            where = str(p.parent)
        out.append({"path": path, "name": p.name, "where": where, "modified": mtime, "is_dir": is_dir})
    return out


def _age(ts):
    if not ts:
        return ""
    d = datetime.fromtimestamp(ts)
    days = (datetime.now().date() - d.date()).days
    if days == 0:
        return "today"
    if days == 1:
        return "yesterday"
    if days < 7:
        return f"{days} days ago"
    return d.strftime("%d %b %Y").lstrip("0")


def find_text(query, text=""):
    results = search(query)
    _last.update(items=results, ts=time.time(), query=query)
    shown = query.strip()
    if not results:
        core, _, exts, _ = parse_query(query)
        if not core and not exts:
            return False, _say("What should I look for? Say something like “find my physics notes”.",
                               "Kya dhundu? Aise bolo: “meri physics notes wali file dhundo”.", text)
        places = "Desktop, Documents, Downloads, Pictures, Videos, Music" + (" and your other drives" if WINDOWS else "")
        return False, _say(f"I couldn't find any files matching “{shown}” in {places}. Try fewer or different words, "
                           f"or say “google {shown}” to search the web.",
                           f"“{shown}” naam ki koi file nahi mili ({places} mein dekha). Kam ya alag words try karo, "
                           f"ya web par dhundne ke liye bolo “google {shown}”.", text)
    lines = []
    for i, r in enumerate(results, 1):
        bits = [r["where"]]
        if r["modified"]:
            bits.append(_age(r["modified"]))
        lines.append(f"{i}. **{r['name']}**{' (folder)' if r['is_dir'] else ''} · {', '.join(b for b in bits if b)}")
    head = _say(f"I found {len(results)} match{'es' if len(results) != 1 else ''}:" if len(results) > 1 else "I found it:",
                f"{len(results)} file mili:" if len(results) > 1 else "Mil gayi:", text)
    tail = _say("Say “open 1”, “show 1 in folder” or “summarize 1”.",
                "“1 kholo”, “1 ka folder kholo” ya “summarize 1” bolo.", text)
    storage.log_activity("action", f"Searched your files for “{shown[:60]}”.")
    return True, head + "\n" + "\n".join(lines) + "\n\n" + tail


def last_result(n):
    if not _last["items"] or time.time() - _last["ts"] > RESULT_TTL:
        return None, "I don't have any search results right now. Say “find my <file name>” first."
    if not 1 <= n <= len(_last["items"]):
        return None, f"There are only {len(_last['items'])} results. Pick a number from 1 to {len(_last['items'])}."
    r = _last["items"][n - 1]
    if not os.path.exists(r["path"]):
        return None, f"{r['name']} isn't there any more. It may have been moved or deleted."
    return r, ""


def _reveal(path):
    """Open the file's folder in File Explorer with the file selected."""
    subprocess.Popen(f'explorer /select,"{path}"')   # Windows paths can't contain quotes


def open_result(n, op, text=""):
    r, err = last_result(n)
    if not r:
        return False, err
    path = r["path"]
    ext = os.path.splitext(path)[1].lower()
    if op == "reveal":
        if DRY_RUN:
            LAST_DRY.append(("reveal", path))
        else:
            _reveal(path)
        storage.log_activity("action", f"Showed {r['name']} in its folder.")
        return True, _say(f"Showing {r['name']} in its folder.", f"{r['name']} ka folder khol diya.", text)
    if r["is_dir"] or ext in SAFE_OPEN:
        if DRY_RUN:
            LAST_DRY.append(("open", path))
        else:
            os.startfile(path)  # type: ignore[attr-defined]
        storage.log_activity("action", f"Opened {r['name']}.")
        return True, _say(f"Opening {r['name']}.", f"{r['name']} khol rahi hoon.", text)
    # programs and scripts are never started from search results
    if DRY_RUN:
        LAST_DRY.append(("reveal", path))
    else:
        _reveal(path)
    return True, _say(f"{r['name']} is a program or code file, so I won't run it by double-click. I've shown it in its folder instead.",
                      f"{r['name']} ek program ya code file hai, isliye main use run nahi karungi. Uska folder khol diya.", text)


class GatherError(Exception):
    pass


def _read_document(path, name=None):
    name = name or os.path.basename(path)
    ext = os.path.splitext(name)[1].lower()
    if _SECRET_NAME.search(name):
        raise GatherError(f"{name} looks like it holds passwords or keys, so I won't read it or send it to a brain.")
    if ext in _IMAGES and ext in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"):
        return "image", _image_payload_from_file(path)
    if ext not in READABLE:
        raise GatherError(f"I can't read {ext or 'that kind of'} files. I can read PDFs, Word (.docx), PowerPoint (.pptx), "
                          "text and code files, and pictures.")
    try:
        size = os.path.getsize(path)
    except OSError:
        raise GatherError(f"I can't open {name}.")
    if size > MAX_READ_BYTES:
        raise GatherError(f"{name} is {size / 1e6:.0f} MB, too big to read. Attach the part you need instead.")
    with open(path, "rb") as f:
        data = f.read()
    from . import files
    try:
        out = files.extract(name, data)
    except files.ExtractError as e:
        raise GatherError(str(e))
    return "text", out


def gather_result(n, question):
    r, err = last_result(n)
    if not r:
        raise GatherError(err)
    if r["is_dir"]:
        raise GatherError(f"{r['name']} is a folder. Pick a file instead, or say “open {n}”.")
    kind, out = _read_document(r["path"], r["name"])
    if kind == "image":
        return {"content": question, "images": [out], "attachments": [{"name": r["name"], "kind": "image", "note": ""}]}
    note = "cut short, it's very long" if out["truncated"] else f"{out['chars']:,} characters"
    content = f'<file name="{r["name"]}">\n{out["text"]}\n</file>\n\n{question}'
    storage.log_activity("action", f"Read {r['name']} for you.")
    return {"content": content, "images": [], "attachments": [{"name": r["name"], "kind": out["kind"], "note": note}]}


# ============================================================================= clipboard

def _clipboard_text():
    import ctypes
    from ctypes import wintypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    for _ in range(5):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return None
    try:
        handle = user32.GetClipboardData(13)       # CF_UNICODETEXT
        if not handle:
            return None
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return None
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def read_clipboard():
    """("text", str) or ("image", payload) or ("files", [paths]) or (None, None)."""
    fake = os.environ.get("EDITH_FAKE_CLIPBOARD")
    if fake is not None:
        if fake.startswith("image:"):
            return "image", _image_payload_from_file(fake[6:])
        if fake.startswith("files:"):
            return "files", [p for p in fake[6:].split(os.pathsep) if p]
        return ("text", fake) if fake else (None, None)
    if not WINDOWS:
        return None, None
    try:
        from PIL import ImageGrab
        got = ImageGrab.grabclipboard()
        if isinstance(got, list) and got:
            return "files", [str(p) for p in got]
        if got is not None and hasattr(got, "size"):
            return "image", _image_payload(got)
    except Exception:
        pass
    try:
        text = _clipboard_text()
    except Exception:
        text = None
    return ("text", text) if text and text.strip() else (None, None)


def gather_clipboard(question):
    kind, data = read_clipboard()
    if kind is None:
        raise GatherError("Your clipboard is empty. Copy some text (Ctrl+C) or snip part of the screen (Win+Shift+S), then ask again.")
    if kind == "image":
        return {"content": f"[The user copied this image.]\n\n{question}", "images": [data],
                "attachments": [{"name": "Copied image", "kind": "image", "note": ""}]}
    if kind == "files":
        parts, chips, images = [], [], []
        for path in data[:3]:
            k, out = _read_document(path)
            name = os.path.basename(path)
            if k == "image":
                images.append(out)
                chips.append({"name": name, "kind": "image", "note": ""})
            else:
                parts.append(f'<file name="{name}">\n{out["text"]}\n</file>')
                chips.append({"name": name, "kind": out["kind"], "note": f"{out['chars']:,} characters"})
        return {"content": "\n\n".join(parts + [question]), "images": images, "attachments": chips}
    text = data.replace("\r\n", "\n").strip()
    cut = len(text) > MAX_CLIP_CHARS
    text = text[:MAX_CLIP_CHARS]
    return {"content": f"<clipboard>\n{text}\n</clipboard>\n\n{question}", "images": [],
            "attachments": [{"name": "Copied text", "kind": "text",
                             "note": f"{len(text):,} characters" + (", cut short" if cut else "")}]}


# ============================================================================= screen

def _image_payload(img, max_side=1600, quality=82):
    from PIL import Image
    img = img.convert("RGB")
    w, h = img.size
    scale = min(1.0, max_side / max(w, h))
    if scale < 1:
        img = img.resize((round(w * scale), round(h * scale)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality, optimize=False)
    return {"mime": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode("ascii")}


def _image_payload_from_file(path):
    try:
        from PIL import Image
        with Image.open(path) as img:
            return _image_payload(img)
    except ImportError:
        ext = os.path.splitext(path)[1].lower()
        mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}.get(ext)
        if not mime:
            raise GatherError("I need the Pillow package to read that picture. Install Desktop in Voice & control → Components.")
        with open(path, "rb") as f:
            return {"mime": mime, "data": base64.b64encode(f.read()).decode("ascii")}
    except Exception as e:
        raise GatherError(f"I couldn't open that picture: {e}")


def _edith_windows():
    """EDITH's own visible windows (the app window, or an Edge/Chrome app window titled EDITH)."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    own = os.getpid()
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == own or buf.value == "EDITH":
            found.append(hwnd)
        return True

    user32.EnumWindows(each, 0)
    return found


def capture_screen():
    fake = os.environ.get("EDITH_FAKE_SCREEN")
    if fake:
        return _image_payload_from_file(fake)
    if not WINDOWS:
        raise GatherError("Reading the screen works on Windows only.")
    try:
        from PIL import ImageGrab
    except ImportError:
        raise GatherError("I need the Pillow package to see your screen. Install Desktop in Voice & control → Components.")
    import ctypes
    user32 = ctypes.windll.user32
    hidden = []
    try:
        for hwnd in _edith_windows():
            user32.ShowWindow(hwnd, 6)          # SW_MINIMIZE, so the screenshot shows what's behind EDITH
            hidden.append(hwnd)
        if hidden:
            time.sleep(0.45)
        shot = ImageGrab.grab()
    finally:
        for hwnd in hidden:
            user32.ShowWindow(hwnd, 9)          # SW_RESTORE
        if hidden:
            try:
                user32.SetForegroundWindow(hidden[0])
            except Exception:
                pass
    return _image_payload(shot)


def gather_screen(question):
    img = capture_screen()
    storage.log_activity("action", "Looked at your screen (you asked).")
    return {"content": f"[EDITH took a screenshot of the user's screen just now. It's attached.]\n\n{question}",
            "images": [img], "attachments": [{"name": "Your screen", "kind": "image", "note": ""}]}


def gather(cmd, question):
    """The message to send to a brain for an "ask" command: {"content", "images", "attachments"}."""
    source = cmd.extra.get("source")
    if source == "screen":
        return gather_screen(question)
    if source == "clipboard":
        return gather_clipboard(question)
    if source == "result":
        return gather_result(cmd.extra.get("index", 1), question)
    raise GatherError("I don't know where to look for that.")


# ============================================================================= understanding requests

_ORD = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "5th": 5,
        "pehli": 1, "pehla": 1, "pehle": 1, "dusri": 2, "dusra": 2, "doosri": 2, "teesri": 3, "teesra": 3,
        "chauthi": 4, "chautha": 4, "paanchvi": 5, "last": -1, "aakhri": -1, "one": 1, "two": 2, "three": 3,
        "four": 4, "five": 5}
_NUMREF = r"(?:number\s+|no\.?\s*|#)?(\d|first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th|pehli|pehla|pehle|dusri|dusra|doosri|teesri|teesra|chauthi|chautha|last|aakhri)"
_THING = r"(?:\s+(?:one|file|result|wali|wala|wale|number|wali file|wala file|item|document|pdf))*"


def _index(word):
    if word.isdigit():
        return int(word)
    n = _ORD.get(word, 1)
    if n == -1:
        return max(1, len(_last["items"]))
    return n


_SCREEN_ASK = [
    r"^(?:explain|read|look at|check|see|analy[sz]e|describe|summari[sz]e|translate|scan|view|look over|go through)\s+"
    r"(?:what'?s on\s+|whats on\s+|what is on\s+)?(?:my|the|this)\s+screen(?:\s+.*)?$",
    r"^what(?:'s| is|s)\s+(?:on|in)\s+(?:my|the|this)\s+screen(?:\s+.*)?$",
    r"^(?:help me with|solve|answer|explain|translate|summari[sz]e|read|check|fix|debug)\s+(?:the\s+|this\s+|that\s+)?(.+?)\s+"
    r"(?:on|in)\s+(?:my|the)\s+screen(?:\s+.*)?$",
    r"^what am i (?:looking at|seeing)(?: on (?:my|the) screen)?$",
    r"^can you see my screen$|^do you see (?:my|the) screen$",
    r"^(?:meri\s+|mere\s+|is\s+|iss\s+|yeh\s+)?screen\s+(?:pe|par|me|mein|main)\s+(?:kya|jo|ye|yeh|wala|wali|wale)\b.*$",
    r"^(?:meri\s+|is\s+|iss\s+|yeh\s+)?screen\s+(?:ko\s+)?(?:dekho|dekh lo|dekh ke batao|dekhkar batao|padho|padh lo|padh ke batao|"
    r"samjhao|samjha do|explain karo|explain kar do|check karo|check kar do|read karo|dekh kar batao)(?:\s+.*)?$",
    r"^(?:meri\s+|is\s+)?screen\s+(?:pe|par)\s+(?:wala|wali|wale)\s+.+$",
    r"^(?:look at|check|see|explain)\s+(?:this|that)\s+(?:on|in)\s+(?:my|the)\s+screen$",
    r"^with\s+(?:the\s+|this\s+|that\s+)?(.+?)\s+(?:on|in)\s+(?:my|the)\s+screen(?:\s+.*)?$",
]
_SCREEN_ASK = [re.compile(p) for p in _SCREEN_ASK]
_SCREEN_NOT = re.compile(r"\b(screenshot|brightness|bright|brighter|dim|dimmer|darker|lock|record|recording|saver|share|sharing|"
                         r"reader|screen time|resolution|size|split|full ?screen|green screen|blue screen|touch ?screen|rotate|"
                         r"wallpaper|how (?:do|can|to)|kaise|cast|mirror|refresh rate|protector|guard|replace|crack|cracked)\b")

_CLIP = (r"(?:what i(?:'ve| have)?\s+(?:just\s+)?copied|what i copied|the (?:copied|copy) (?:text|code|stuff|thing|part|link|image|"
         r"screenshot|question|paragraph|message|email|content|lines?|error|answer)|my clipboard|the clipboard|"
         r"clipboard(?:\s+(?:text|wala|wali|wale|content|contents|me|mein|ka|ki|ke))?|copied (?:text|code|content|stuff|question)|"
         r"jo (?:maine |mene |main ne )?copy kiya(?: hai| tha)?|copy kiya hua(?: text)?|copy (?:kiya|kara) (?:hua|wala) (?:text|code)?)")
_CLIP_VERB = re.compile(r"\b(explain|summari[sz]e|translate|read|fix|rewrite|improve|check|solve|answer|correct|simplify|shorten|"
                        r"what|whats|tell me|review|debug|proofread|paraphrase|reply|respond|make|turn|convert|format|"
                        r"samjhao|samjha do|batao|bata do|padho|padh do|translate karo|check karo|solve karo|theek karo|sudhaaro|"
                        r"short karo|explain karo|summarize karo|hindi|english|kya)\b")
_CLIP_NOT = re.compile(r"\b(how (?:do|can|to)|kaise|history|clear|empty|delete|what(?:'s| is| are) (?:a|the) clipboards?|"
                       r"clipboard manager|turn on clipboard|enable|clipboard (?:on|in) (?:windows|android|mac|linux|iphone)|"
                       r"clipboard kya hota|clipboard kya hai)\b")

_FIND_ENGLISH = [
    r"^(?:find|locate|look for|search for|get)\s+(?:me\s+)?(?P<q>(?:my|the)\s+.+?)(?:\s+(?:on|in|from)\s+(?:my\s+|the\s+)?"
    r"(?:laptop|pc|computer|files|system|drive|disk))?$",
    r"^(?:find|locate|look for|search for)\s+(?:me\s+)?(?P<q>(?:a\s+|an\s+)?(?:file|files|folder|pdf|document|ppt|presentation|photo|image)"
    r"s?\s+(?:called|named|with|about|on|for)?\s*.+?)(?:\s+(?:on|in)\s+(?:my\s+)?(?:laptop|pc|computer))?$",
    r"^(?:find|locate|look for)\s+(?:me\s+)?(?P<q>.+?)\s+(?:file|files|folder|pdf|pdfs|document|ppt|pptx|docx|presentation|photos?|"
    r"images?|notes|txt|slides)$",
    r"^(?:find|locate|look for|search for)\s+(?P<q>.+?)\s+(?:on|in)\s+(?:my\s+)?(?:laptop|pc|computer|files|system|downloads|documents|desktop)$",
    r"^where(?:'s| is| are|s)\s+(?P<q>(?:my|the)\s+.+?)(?:\s+(?:saved|stored|kept))?$",
    r"^where did i (?:save|put|keep|download|store)\s+(?P<q>(?:my|the)?\s*.+?)$",
    r"^search\s+(?:my\s+)?(?:files|laptop|pc|computer|system|documents|downloads)\s+for\s+(?P<q>.+)$",
]
_FIND_HINGLISH = [
    r"^(?P<q>.+?)\s+(?:wali|wala|wale|ki|ka|ke)?\s*(?:file|files|pdf|document|doc|ppt|folder|photo|photos|pic|pics|video)\s+"
    r"(?:dhundo|dhund do|kahan hai|kaha hai|kidhar hai|kahan rakhi hai|kahan padi hai|kahan rakha hai|dikhao|dhundh do|nikalo)(?:\s+.*)?$",
    r"^(?:laptop|pc|computer|system)\s+(?:me|mein|main|pe|par)\s+(?P<q>.+?)\s+(?:dhundo|dhund do|kahan hai|dhundh do)$",
    r"^(?P<q>.+?)\s+(?:laptop|pc|computer)\s+(?:me|mein|main|pe|par)\s+(?:dhundo|dhund do|kahan hai|kaha hai|dhundh do)$",
    r"^(?:meri|mera|mere)\s+(?P<q>.+?)\s+(?:kahan hai|kaha hai|kidhar hai|kahan rakhi hai|kahan rakha hai|kahan gayi|kahan gaya|dhundo|dhund do)$",
    r"^(?P<q>.+?)\s+(?:dhundo|dhund do|dhundh do)$",
]
_FIND = [re.compile(p) for p in _FIND_ENGLISH + _FIND_HINGLISH]
_FILEISH = re.compile(r"\b(file|files|folder|pdf|pdfs|doc|docx|document|ppt|pptx|presentation|slides|notes|note|resume|cv|"
                      r"assignment|assignments|report|project|photo|photos|pic|pics|image|images|screenshot|screenshots|"
                      r"certificate|marksheet|admit card|receipt|invoice|form|syllabus|lab|timetable|time table|paper|"
                      r"papers|book|ebook|video|videos|song|songs|recording|sheet|excel|spreadsheet|zip|code|sketch|"
                      r"homework|worksheet|tutorial|lecture|ch|chapter|unit|module|question bank|pyq|pyqs)\b")
_STRONG_FILE = re.compile(r"\b(file|files|folder|pdf|pdfs|ppt|pptx|docx|notes|resume|cv|assignment|assignments|report|"
                          r"marksheet|certificate|screenshot|screenshots|photos|admit card|lab manual|lab record)\b")
_FIND_NOT = re.compile(r"\b(mistake|error|errors|bug|bugs|problem|answer|solution|value|meaning|way|purpose|passion|friends?|"
                       r"phone|mobile|keys|wallet|glasses|location|ip|ip address|mac address|password|passwords|car|bike|"
                       r"girlfriend|boyfriend|mom|dad|area|derivative|integral|roots?|sum|average|mean|median|x|y|limit|"
                       r"slope|velocity|speed|lcm|hcf|gcd|factors|inverse|determinant)\b")
_SITE_WORDS = re.compile(r"\b(google drive|drive|classroom|gmail|youtube|google docs|google slides|chrome|website|web|online|"
                         r"internet|amazon|flipkart)\b")


def detect(low, raw=""):
    """Commands about files, the clipboard and the screen, or None."""
    from .actions import Command
    if not low:
        return None
    # results of the last search: "open 1", "show 2 in folder", "summarize the first one"
    if _last["items"] and time.time() - _last["ts"] < RESULT_TTL:
        m = re.fullmatch(r"(?:open|kholo|khol do|open karo|launch|play|chalao)\s+(?:the\s+)?" + _NUMREF + _THING, low) or \
            re.fullmatch(_NUMREF + _THING + r"\s+(?:kholo|khol do|open karo|open kar do|open|chalao)", low)
        if m:
            return Command("file_result", "", {"op": "open", "index": _index(m.group(1))})
        m = re.fullmatch(r"(?:show|open|reveal)\s+(?:the\s+)?(?:folder\s+(?:of|for)\s+)?" + _NUMREF + _THING +
                         r"(?:\s+in\s+(?:its\s+|the\s+)?(?:folder|explorer|file explorer))?", low) \
            if re.search(r"\b(folder|explorer)\b", low) else None
        m = m or re.fullmatch(_NUMREF + _THING + r"\s+(?:ka|ki|ke)\s+folder\s+(?:kholo|khol do|dikhao|open karo)", low)
        if m:
            return Command("file_result", "", {"op": "reveal", "index": _index(m.group(1))})
        m = re.fullmatch(r"(?:summari[sz]e|read|explain|open and read|what(?:'s| is) in|tell me about|check|translate|go through)\s+"
                         r"(?:the\s+)?" + _NUMREF + _THING + r"(?:\s+.*)?", low) or \
            re.fullmatch(_NUMREF + _THING + r"\s+(?:ko\s+)?(?:summari[sz]e karo|padho|padh ke batao|samjhao|summary do|summary batao|"
                         r"explain karo|me kya hai|mein kya hai)", low)
        if m:
            return Command("ask", "", {"source": "result", "index": _index(m.group(1))})
    # the screen
    if "screen" in low and not _SCREEN_NOT.search(low) and any(p.match(low) for p in _SCREEN_ASK):
        return Command("ask", "", {"source": "screen"})
    # the clipboard
    if re.search(_CLIP, low) and not _CLIP_NOT.search(low) and (_CLIP_VERB.search(low) or re.fullmatch(
            r"(?:what did i (?:just )?copy|what'?s (?:in|on) my clipboard|whats in my clipboard|clipboard|maine kya copy kiya)", low)):
        return Command("ask", "", {"source": "clipboard"})
    if re.fullmatch(r"(?:what did i (?:just )?copy|what'?s (?:in|on) my clipboard|whats in my clipboard)", low):
        return Command("ask", "", {"source": "clipboard"})
    # finding files
    if len(low.split()) <= 14 and not _SITE_WORDS.search(low):
        for p in _FIND:
            m = p.match(low)
            if not m:
                continue
            q = m.group("q").strip()
            lead = re.match(r"^(my|the|a|an|meri|mera|mere|apni|apna|apne)\s+", q)
            q = re.sub(r"^(?:my|the|a|an|meri|mera|mere|apni|apna|apne)\s+", "", q)
            q = re.sub(r"\s+(?:please|for me|on my laptop|on my pc)$", "", q).strip()
            named_file = re.search(r"\b(file|files|folder|pdf|txt|docx?|pptx?|notes)\b", low)
            if not q or (_FIND_NOT.search(q) and not named_file) or len(q.split()) > 7:
                return None
            explicit = re.search(r"\b(files?|folders?|laptop|pc|computer|system|downloads|documents|desktop)\b", low)
            strict = p.pattern.startswith("^where") or p.pattern == _FIND_HINGLISH[3] or (lead and lead.group(1) not in ("my", "meri", "mera", "mere"))
            if strict and not (_FILEISH.search(q) or re.search(r"\.\w{2,4}\b", q) or explicit):
                return None
            if p.pattern == _FIND_HINGLISH[4] and not (lead or _STRONG_FILE.search(q)):
                return None             # "physics notes dhundo" yes; "best laptop dhundo" is a Google search
            return Command("find_files", q)
    return None
