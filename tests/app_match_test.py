"""App matching against a realistic Windows 11 Start menu (shortcuts + Store apps)."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import sys, time
sys.path.insert(0, _ROOT)
from edith_core import actions as a

lnk_names = ["Google Chrome", "Microsoft Edge", "Word", "Excel", "PowerPoint", "OneNote", "Visual Studio Code",
  "PyCharm Community Edition 2025.3", "Arduino IDE", "Spotify", "Anaconda Navigator (anaconda3)", "Jupyter Notebook (anaconda3)",
  "Anaconda Prompt (anaconda3)", "Python 3.13 (64-bit)", "IDLE (Python 3.13 64-bit)", "Python 3.14 (64-bit)", "Ollama",
  "PyMOL", "Zoom Workplace", "Discord", "Telegram Desktop", "VLC media player", "7-Zip File Manager", "HP Support Assistant",
  "WordPad", "Character Map", "Windows PowerShell", "Steam", "Microsoft Teams (work or school)", "Windows Media Player Legacy"]
uwp_names = {"WhatsApp": "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App", "Copilot": "Microsoft.Copilot_8wekyb3d8bbwe!App",
  "Microsoft Teams": "MSTeams_8wekyb3d8bbwe!MSTeams", "Outlook (new)": "Microsoft.OutlookForWindows_8wekyb3d8bbwe!App",
  "Photos": "Microsoft.Windows.Photos_8wekyb3d8bbwe!App", "Calculator": "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App",
  "myHP": "AD2F1837.myHP_v10z8vjag6ke6!App", "Microsoft Store": "Microsoft.WindowsStore_8wekyb3d8bbwe!App",
  "Google Chrome": "Chrome", "Spotify": "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify", "Media Player": "Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic"}
a._app_index.update(built=time.time(), lnk={n.lower(): rf"C:\ProgramData\x\{n}.lnk" for n in lnk_names},
                    uwp={k.lower(): v for k, v in uwp_names.items()})
tests = {"chrome": "google chrome", "google chrome": "google chrome", "edge": "microsoft edge", "microsoft edge": "microsoft edge",
  "word": "word", "microsoft word": "word", "excel": "excel", "microsoft excel": "excel", "powerpoint": "powerpoint",
  "ppt": "powerpoint", "vs code": "visual studio code", "vscode": "visual studio code", "code": "visual studio code",
  "pycharm": "pycharm community edition 2025.3", "arduino": "arduino ide", "arduino ide": "arduino ide", "spotify": "spotify",
  "spotfy": "spotify", "whatsapp": "whatsapp", "whats app": "whatsapp", "anaconda": "anaconda navigator (anaconda3)",
  "jupyter": "jupyter notebook (anaconda3)", "python": "python 3.13 (64-bit)", "idle": "idle (python 3.13 64-bit)",
  "ollama": "ollama", "pymol": "pymol", "zoom": "zoom workplace", "discord": "discord", "discrod": "discord",
  "telegram": "telegram desktop", "vlc": "vlc media player", "teams": "microsoft teams", "outlook": "outlook (new)",
  "copilot": "copilot", "hp support assistant": "hp support assistant", "steam": "steam", "7-zip": "7-zip file manager",
  "media player": "media player", "wordpad": "wordpad", "edith": None, "minecraft": None, "microsoft paint": None,
  "google docs": None, "chrom": "google chrome"}
bad = 0
for q, want in tests.items():
    r = a._find_app(q)
    got = r[2] if r else None
    ok = got == want
    bad += not ok
    print(("PASS" if ok else "FAIL"), f"{q!r:24} -> {got!r}", "" if ok else f"(wanted {want!r})")
print("\n" + ("All passed" if not bad else f"{bad} FAILED"))
