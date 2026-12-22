"""Start EDITH, your local-first AI assistant.

    pythonw edith.py             open EDITH (window + tray icon, no console)
    python  edith.py --tray      start hidden in the tray (used by "Start with Windows")
    python  edith.py --browser   open EDITH in your normal browser instead of its own window
    python  edith.py --check     check that EDITH's packages load, then exit
    python  edith.py --no-window just run the engine (for testing)
"""

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

DEFAULT_PORT = 8777


def _setup_output():
    """Under pythonw there is no console, so send messages to data/edith.log instead."""
    from edith_core import storage
    if sys.stdout is None or sys.stderr is None:
        storage.DATA_DIR.mkdir(parents=True, exist_ok=True)
        log = open(storage.DATA_DIR / "edith.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def already_running(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1) as r:
            return json.loads(r.read().decode("utf-8")).get("app") == "edith"
    except Exception:
        return False


def _find_browser():
    if sys.platform != "win32":
        return None
    candidates = []
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            candidates.append(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
            candidates.append(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe")
    return next((str(c) for c in candidates if c.exists()), None)


def open_app_window(url):
    """Open EDITH as a standalone window (no tabs or address bar) using Edge or Chrome."""
    from edith_core import storage
    exe = _find_browser()
    if not exe:
        return False
    try:
        subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={storage.DATA_DIR / 'window-profile'}", "--no-first-run",
                          "--no-default-browser-check", "--window-size=1440,900"])
        return True
    except OSError:
        return False


def main():
    parser = argparse.ArgumentParser(description="EDITH, your local-first AI assistant")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--browser", action="store_true", help="open in your normal browser")
    parser.add_argument("--tray", action="store_true", help="start hidden in the system tray")
    parser.add_argument("--no-window", action="store_true", help="don't open any window")
    parser.add_argument("--check", action="store_true", help="check that EDITH loads, then exit")
    args = parser.parse_args()

    _setup_output()
    from edith_core import actions, desktop, providers, server, storage, voice
    if args.check:
        print("EDITH loads fine.", json.dumps(voice.features()))
        return

    if already_running(args.port):
        url = f"http://127.0.0.1:{args.port}/"
        print("EDITH is already running, opening its window.")
        if not args.no_window and not args.tray and (args.browser or not open_app_window(url)):
            webbrowser.open(url)
        return

    httpd = server.make_server(args.port)
    port = httpd.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    threading.Thread(target=httpd.serve_forever, daemon=True, name="edith-server").start()
    print(f"\n  EDITH is running at {url}\n  Close this window or press Ctrl+C to quit.\n", flush=True)
    storage.log_activity("system", "EDITH started.")

    def warm_up():
        if providers.start_ollama(wait_seconds=25):
            storage.log_activity("brain", "Local brain (Ollama) is online.")
        actions.warm_up()
        voice.manager.start_background()
    threading.Thread(target=warm_up, daemon=True).start()

    quitting = threading.Event()
    window = {"w": None}

    def on_open():
        w = window["w"]
        if w is not None:
            try:
                w.show()
                w.restore()
                return
            except Exception:
                pass
        if not open_app_window(url):
            webbrowser.open(url)

    def on_talk():
        threading.Thread(target=voice.manager.converse, daemon=True).start()

    def on_quit():
        quitting.set()
        voice.manager.stop()
        desktop.stop_tray()
        w = window["w"]
        if w is not None:
            try:
                w.destroy()
            except Exception:
                pass
        httpd.shutdown()
        os._exit(0)

    tray = False if args.no_window else desktop.start_tray(on_open, on_talk, on_quit)

    if not args.no_window and not args.browser:
        try:
            import webview  # pywebview gives EDITH a real app window
            w = webview.create_window("EDITH", url, width=1440, height=900, min_size=(900, 600),
                                      background_color="#040A14", hidden=args.tray)
            window["w"] = w

            def on_closing():
                if tray and not quitting.is_set() and storage.load_settings().get("close_to_tray", True):
                    w.hide()
                    desktop.notify("EDITH", "I'm still here in the tray. Press Ctrl+Alt+Space to talk to me.")
                    return False  # keep running in the background
                return True
            w.events.closing += on_closing
            webview.start()
            window["w"] = None
            if quitting.is_set() or not tray or not storage.load_settings().get("close_to_tray", True):
                on_quit()
        except Exception as e:
            window["w"] = None
            if not args.tray:
                print(f"  (Built-in window unavailable: {e}. Using an Edge window instead.)")
                if not open_app_window(url):
                    webbrowser.open(url)
    elif args.browser:
        webbrowser.open(url)

    try:
        while not quitting.is_set():
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    on_quit()


if __name__ == "__main__":
    main()
