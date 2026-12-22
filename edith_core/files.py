"""Turn attached files into plain text EDITH can read."""

import io
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import PurePath

MAX_CHARS = 400_000

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


class ExtractError(Exception):
    pass


def extract(name, data):
    ext = PurePath(name or "").suffix.lower()
    if ext == ".pdf":
        kind, text = "pdf", _pdf(data)
    elif ext in (".docx", ".docm"):
        kind, text = "document", _docx(data)
    elif ext in (".pptx", ".pptm"):
        kind, text = "slides", _pptx(data)
    elif ext in (".doc", ".ppt", ".xls"):
        raise ExtractError(f"Old Office files ({ext}) can't be read. Save it as {ext}x or PDF and attach it again.")
    elif ext in (".xlsx", ".xlsm"):
        raise ExtractError("Excel files aren't supported yet. Save the sheet as CSV and attach that instead.")
    else:
        kind, text = "text", _text(data)
    text = text.strip()
    if not text:
        if kind == "pdf":
            raise ExtractError("This PDF has no readable text (it's probably a scan or photos). "
                               "Take a screenshot and attach it to a model that can see images instead.")
        raise ExtractError("This file doesn't contain any readable text.")
    truncated = len(text) > MAX_CHARS
    return {"kind": kind, "text": text[:MAX_CHARS], "chars": len(text), "truncated": truncated}


def _pdf(data):
    try:
        from pypdf import PdfReader
    except ImportError:
        raise ExtractError("Reading PDFs needs the pypdf package. Close EDITH, delete the .venv folder "
                           "and run Start EDITH.bat again to reinstall.") from None
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                raise ExtractError("This PDF is password-protected. Remove the password and try again.") from None
        pages = []
        for i, page in enumerate(reader.pages, 1):
            try:
                page_text = page.extract_text() or ""
            except Exception:
                page_text = ""
            if page_text.strip():
                pages.append(f"[Page {i}]\n{page_text.strip()}")
        return "\n\n".join(pages)
    except ExtractError:
        raise
    except Exception as e:
        raise ExtractError(f"Couldn't read this PDF ({e.__class__.__name__}).") from None


def _open_zip(data, what):
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ExtractError(f"This {what} file looks damaged or isn't really a {what} file.") from None
    if sum(i.file_size for i in z.infolist()) > 300 * 1024 * 1024 or len(z.infolist()) > 20000:
        raise ExtractError(f"This {what} file unpacks to something enormous, so EDITH won't open it.")
    return z


def _docx(data):
    with _open_zip(data, "Word") as z:
        try:
            root = ET.fromstring(z.read("word/document.xml"))
        except KeyError:
            raise ExtractError("This Word file has no document body.") from None
    lines = []
    for para in root.iter(_W + "p"):
        parts = []
        for node in para.iter():
            if node.tag == _W + "t" and node.text:
                parts.append(node.text)
            elif node.tag == _W + "tab":
                parts.append("\t")
            elif node.tag in (_W + "br", _W + "cr"):
                parts.append("\n")
        lines.append("".join(parts))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines))


def _pptx(data):
    with _open_zip(data, "PowerPoint") as z:
        slide_names = [n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)]
        slide_names.sort(key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[1]).group(1)))
        slides = []
        for idx, name in enumerate(slide_names, 1):
            root = ET.fromstring(z.read(name))
            paras = []
            for para in root.iter(_A + "p"):
                text = "".join(t.text or "" for t in para.iter(_A + "t")).strip()
                if text:
                    paras.append(text)
            if paras:
                slides.append(f"[Slide {idx}]\n" + "\n".join(paras))
    return "\n\n".join(slides)


def _text(data):
    if b"\x00" in data[:8192] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ExtractError("This looks like a binary file, not text, so EDITH can't read it.")
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            if enc == "utf-16" and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
                continue
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")
