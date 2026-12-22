"""Desktop integration on Windows: tray icon, notifications, start-with-Windows and shortcuts.

All of it is optional, and everything degrades gracefully if a package is missing.
"""

import os
import subprocess
import sys
import threading
from pathlib import Path

from . import storage

WINDOWS = sys.platform == "win32"
ICON_FILE = storage.DATA_DIR / "edith.ico"
_icon = None  # the tray icon, once running


def _startup_dir():
    return Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs\Startup"


def _desktop_dir():
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
                             capture_output=True, text=True, timeout=15, creationflags=0x08000000)
        if out.stdout.strip():
            return Path(out.stdout.strip())
    except Exception:
        pass
    return Path.home() / "Desktop"


def pythonw():
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.exists() else exe)


def icon_image(size=64):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size / 64
    d.ellipse([2 * s, 2 * s, 62 * s, 62 * s], fill=(4, 10, 20, 255))
    d.ellipse([9 * s, 9 * s, 55 * s, 55 * s], outline=(44, 213, 255, 255), width=max(2, int(4 * s)))
    d.ellipse([21 * s, 21 * s, 43 * s, 43 * s], fill=(44, 213, 255, 255))
    d.ellipse([27 * s, 26 * s, 35 * s, 34 * s], fill=(200, 246, 255, 255))
    return img


def ensure_ico():
    if not ICON_FILE.exists():
        try:
            ICON_FILE.parent.mkdir(parents=True, exist_ok=True)
            icon_image(256).save(ICON_FILE, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        except Exception:
            return None
    return ICON_FILE


def _make_shortcut(path, args, description):
    """Create a Windows .lnk shortcut with PowerShell (no extra packages needed)."""
    target, workdir, icon = pythonw(), str(storage.APP_DIR), ensure_ico()
    q = lambda v: str(v).replace("'", "''")
    script = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{q(path)}');"
              f"$s.TargetPath='{q(target)}';$s.Arguments='{q(args)}';$s.WorkingDirectory='{q(workdir)}';"
              f"$s.Description='{q(description)}';" + (f"$s.IconLocation='{q(icon)}';" if icon else "") + "$s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True, timeout=30,
                   capture_output=True, creationflags=0x08000000)


def startup_enabled():
    return WINDOWS and (_startup_dir() / "EDITH.lnk").exists()


def set_startup(enabled):
    if not WINDOWS:
        raise RuntimeError("Start with Windows only works on Windows.")
    link = _startup_dir() / "EDITH.lnk"
    if enabled:
        _make_shortcut(link, f'"{storage.APP_DIR / "edith.py"}" --tray', "Start EDITH in the background")
    elif link.exists():
        link.unlink()
    return startup_enabled()


def make_desktop_shortcut():
    if not WINDOWS:
        raise RuntimeError("Desktop shortcuts only work on Windows.")
    link = _desktop_dir() / "EDITH.lnk"
    _make_shortcut(link, f'"{storage.APP_DIR / "edith.py"}"', "Open EDITH")
    return str(link)


def notify(title, text):
    if _icon is not None:
        try:
            _icon.notify(text, title)
        except Exception:
            pass


def start_tray(on_open, on_talk, on_quit):
    """Show EDITH in the system tray. Returns True when the tray icon is running."""
    global _icon
    try:
        import pystray
    except Exception:
        return False

    from . import voice

    def toggle_voice(icon, item):
        s = storage.load_settings()
        storage.update_settings({"voice_replies": not s.get("voice_replies", True)})

    hotkey = storage.load_settings().get("hotkey", "ctrl+alt+space").replace("+", " + ").title()
    menu = pystray.Menu(
        pystray.MenuItem("Open EDITH", lambda icon, item: on_open(), default=True),
        pystray.MenuItem(f"Talk to EDITH ({hotkey})", lambda icon, item: on_talk()),
        pystray.MenuItem("Voice replies", toggle_voice, checked=lambda item: storage.load_settings().get("voice_replies", True)),
        pystray.MenuItem("Stop talking", lambda icon, item: voice.manager.stop()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit EDITH", lambda icon, item: on_quit()),
    )
    try:
        _icon = pystray.Icon("EDITH", icon_image(64), "EDITH", menu)
        threading.Thread(target=_icon.run, daemon=True, name="edith-tray").start()
        return True
    except Exception:
        _icon = None
        return False


def stop_tray():
    if _icon is not None:
        try:
            _icon.stop()
        except Exception:
            pass
