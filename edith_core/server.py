"""EDITH's local web server. It only listens on 127.0.0.1, and every API call
needs a secret token that is handed to the app window at startup, so other
websites open on the laptop can't talk to it.
"""

import base64
import binascii
import importlib.util
import json
import os
import secrets
import shutil
import sys
import time
import traceback
import urllib.parse
import uuid
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import queue
import subprocess
import threading

from . import assistant, files, providers, storage
from .bus import bus, tasks

APP_VERSION = "2.7.0"
WEB_DIR = storage.APP_DIR / "web"
TOKEN = secrets.token_urlsafe(24)
MAX_BODY = 80 * 1024 * 1024

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".json": "application/json",
}

_cpu = {"value": None, "thread": None}


def _cpu_sampler():
    try:
        import psutil
    except Exception:
        return
    first = True
    while True:
        try:
            _cpu["value"] = round(psutil.cpu_percent(interval=0.5 if first else 2.0))
            first = False
        except Exception:
            time.sleep(5)


def _system_drive():
    if sys.platform == "win32":
        return (os.environ.get("SystemDrive") or "C:") + "\\"
    return storage.APP_DIR.anchor or "/"


def system_snapshot():
    if _cpu["thread"] is None:
        _cpu["thread"] = threading.Thread(target=_cpu_sampler, daemon=True, name="edith-cpu")
        _cpu["thread"].start()
    snap = {"cpu": _cpu["value"], "ram": None, "ram_total_gb": None, "disk": None, "disk_free_gb": None}
    try:
        import psutil
        vm = psutil.virtual_memory()
        snap["ram"], snap["ram_total_gb"] = round(vm.percent), round(vm.total / 1e9, 1)
    except Exception:
        pass
    try:
        du = shutil.disk_usage(_system_drive())
        snap["disk"] = round(du.used / du.total * 100)
        snap["disk_free_gb"] = round(du.free / 1e9, 1)
    except OSError:
        pass
    return snap


class Handler(BaseHTTPRequestHandler):
    server_version = "EDITH/" + APP_VERSION

    def log_message(self, fmt, *args):
        if os.environ.get("EDITH_DEBUG"):
            super().log_message(fmt, *args)

    # ------------------------------------------------------------ helpers
    def _send_bytes(self, data, content_type, status=200, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, status=200):
        self._send_bytes(json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", status)

    def _error(self, status, message):
        self._json({"error": message}, status)

    def _host_ok(self):
        host = (self.headers.get("Host") or "").lower()
        port = self.server.server_address[1]
        return host in (f"127.0.0.1:{port}", f"localhost:{port}")

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ValueError("That's too big to send (limit is 80 MB).")
        return self.rfile.read(length) if length else b""

    def _json_body(self):
        raw = self._body()
        return json.loads(raw.decode("utf-8")) if raw else {}

    def _start_stream(self):
        self.send_response(200)
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()

    def _emit(self, obj):
        self.wfile.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
        self.wfile.flush()

    # ------------------------------------------------------------ routing
    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def _dispatch(self, method):
        try:
            if not self._host_ok():
                return self._error(403, "Forbidden")
            parsed = urllib.parse.urlsplit(self.path)
            path, query = parsed.path, urllib.parse.parse_qs(parsed.query)
            if method == "GET" and path in ("/", "/index.html"):
                return self._index()
            if method == "GET" and path.startswith("/web/"):
                return self._static(path[len("/web/"):])
            if method == "GET" and path == "/api/ping":
                return self._json({"app": "edith", "version": APP_VERSION})
            if path.startswith("/api/"):
                if not secrets.compare_digest(self.headers.get("X-Edith-Token", ""), TOKEN):
                    return self._error(401, "This window is out of date. Close it and open EDITH again.")
                return self._api(method, path, query)
            return self._error(404, "Not found")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as e:  # last-resort safety net
            if os.environ.get("EDITH_DEBUG"):
                traceback.print_exc()
            try:
                self._error(500, f"Something went wrong inside EDITH: {e}")
            except Exception:
                pass

    def _index(self):
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8").replace("{{EDITH_TOKEN}}", TOKEN)
        self._send_bytes(html.encode("utf-8"), CONTENT_TYPES[".html"],
                         extra={"Content-Security-Policy": "default-src 'self'; img-src 'self' data: blob:; "
                                "style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; font-src 'self'; "
                                "frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'"})

    def _static(self, rel):
        target = (WEB_DIR / urllib.parse.unquote(rel)).resolve()
        if WEB_DIR.resolve() not in target.parents or not target.is_file():
            return self._error(404, "Not found")
        ctype = CONTENT_TYPES.get(target.suffix.lower(), "application/octet-stream")
        extra = {"Cache-Control": "max-age=86400"} if target.suffix == ".woff2" else None
        self._send_bytes(target.read_bytes(), ctype, extra=extra)

    def _api(self, method, path, query):
        parts = [p for p in path.split("/") if p][1:]  # drop 'api'
        route = parts[0] if parts else ""
        arg = parts[1] if len(parts) > 1 else None

        if route == "status" and method == "GET":
            return self._json(self._status())
        if route == "dashboard" and method == "GET":
            return self._json({"stats": storage.chat_stats(), "activity": storage.recent_activity(14),
                               "system": system_snapshot()})
        if route == "system" and method == "GET":
            return self._json(system_snapshot())
        if route == "settings":
            if method == "GET":
                settings = storage.load_settings()
            elif method == "PUT":
                patch = self._json_body()
                settings = storage.update_settings(patch)
                if "hotkey" in patch or "wake_word" in patch:
                    from . import voice
                    voice.manager.restart_hotkey()
                    voice.manager.restart_wake_word()
            else:
                return self._error(405, "Not allowed")
            settings["default_persona"] = storage.DEFAULT_PERSONA
            return self._json(settings)
        if route == "models" and method == "GET":
            return self._models((query.get("provider") or ["ollama"])[0])
        if route == "keys":
            if method == "POST":
                return self._save_key(self._json_body())
            if method == "DELETE" and arg in storage.CLOUD_PROVIDERS + storage.SERVICE_KEYS:
                storage.delete_key(arg)
                storage.log_activity("brain", f"{providers.LABELS.get(arg, 'OpenWeather')} was disconnected.")
                return self._json({"ok": True, "keys": storage.key_status()})
        if route == "chats":
            if method == "GET" and not arg:
                return self._json({"chats": storage.list_chats()})
            if method == "GET":
                chat = storage.load_chat(arg)
                return self._json(chat) if chat else self._error(404, "That chat no longer exists.")
            if method == "PUT" and arg:
                saved = storage.save_chat(arg, self._json_body())
                return self._json({"ok": True, "id": saved["id"], "updated": saved["updated"]})
            if method == "DELETE" and arg:
                return self._json({"ok": storage.delete_chat(arg)})
        if route == "events" and method == "GET":
            return self._events()
        if route == "ui" and arg == "visible" and method == "POST":
            if self._json_body().get("visible"):
                bus.ui_visible_at = time.time()
            else:
                bus.ui_visible_at = 0
            return self._json({"ok": True})
        if route == "voice":
            return self._voice(arg, method, self._json_body() if method == "POST" else {})
        if route == "tasks":
            if method == "GET" and not arg:
                return self._json({"tasks": tasks.list()})
            if method == "POST" and arg:
                ok = tasks.answer(arg, str(self._json_body().get("answer") or "no")[:500])
                return self._json({"ok": ok}) if ok else self._error(404, "That task no longer exists.")
        if route == "agent" and arg == "signin" and method == "POST":
            from . import agent
            try:
                agent.open_signin_window()
            except Exception as e:
                return self._error(400, str(e))
            return self._json({"ok": True})
        if route == "features" and method == "GET":
            return self._json(self._features())
        if route == "install" and method == "POST":
            return self._install(self._json_body().get("group"))
        if route == "desktop" and method == "POST":
            from . import desktop
            try:
                if arg == "startup":
                    return self._json({"ok": True, "startup": desktop.set_startup(bool(self._json_body().get("enabled")))})
                if arg == "shortcut":
                    return self._json({"ok": True, "path": desktop.make_desktop_shortcut()})
            except Exception as e:
                return self._error(400, str(e))
        if route == "hardware":
            return self._hardware(arg, method)
        if route == "alarms":
            from . import alarms
            if method == "GET" and not arg:
                return self._json({"items": [dict(i, when=alarms.describe(i)) for i in alarms.active()]})
            if method == "DELETE" and arg and len(arg) <= 16:
                gone = alarms.cancel("id:" + arg)
                if gone:
                    storage.log_activity("action", f"Cancelled a {gone[0]['kind']}.")
                return self._json({"ok": bool(gone)})
        if route == "tones":
            return self._tones(arg, method)
        if route == "localpick" and method == "GET":
            from . import localpick
            try:
                models = providers.ollama_models()
            except providers.ProviderError:
                models = []
            settings = storage.load_settings()
            return self._json({"auto": settings["models"].get("ollama") == "auto", "jobs": localpick.JOB_NAMES,
                               "roles": localpick.roles(settings, models) if models else {},
                               "models": [m["id"] for m in models]})
        if route == "todos":
            return self._todos(arg, method)
        if route == "learned":
            return self._learned(arg, method)
        if route == "study":
            return self._study(arg, method)
        if route == "briefing":
            from . import planner
            if method == "GET" and not arg:
                return self._json({"text": planner.briefing()})
            if method == "POST" and arg == "auto":
                text = planner.auto_briefing()
                if text:
                    storage.log_activity("system", "Gave you today's briefing.")
                return self._json({"text": text})
        if route == "weather" and method == "GET":
            from . import weather
            return self._json({"tile": weather.tile()})
        if route == "new-id" and method == "GET":
            return self._json({"id": uuid.uuid4().hex[:16]})
        if route == "chat" and method == "POST":
            return self._chat(self._json_body())
        if route == "answer_now" and method == "POST":         # stop re-checking: write the answer now
            live = list(assistant.THINKING_NOW)
            for turn in live:
                turn.answer_now.set()
            return self._json({"ok": bool(live)})
        if route == "extract" and method == "POST":
            return self._extract((query.get("name") or ["file.txt"])[0])
        if route == "ollama":
            if arg == "pull" and method == "POST":
                return self._pull(self._json_body())
            if arg == "delete" and method == "POST":
                return self._delete_model(self._json_body())
            if arg == "start" and method == "POST":
                ok = providers.start_ollama()
                if ok:
                    storage.log_activity("brain", "Local brain (Ollama) started.")
                return self._json({"ok": ok, "installed": bool(providers.find_ollama_exe())})
        return self._error(404, "Unknown request")

    # ------------------------------------------------------------ ringtones
    def _tones(self, arg, method):
        from . import actions, tones
        if method == "GET" and not arg:
            st = storage.load_settings()
            return self._json({"builtin": tones.BUILTIN, "alarm": st.get("alarm_tone"), "reminder": st.get("reminder_tone"),
                               "custom": {w: (st.get(f"{w}_tone_name") or "Your sound") if tones.custom_path(w) else ""
                                          for w in ("alarm", "reminder")},
                               "ringing": tones.ringing()})
        if method == "POST" and arg == "custom":
            body = self._json_body()
            which = body.get("which")
            try:
                data = base64.b64decode(str(body.get("data") or ""), validate=True)
            except (binascii.Error, ValueError):
                return self._error(400, "That file didn't arrive properly. Try again.")
            try:
                shown = tones.save_custom(which, str(body.get("name") or ""), data)
            except ValueError as e:
                return self._error(400, str(e))
            storage.update_settings({f"{which}_tone": "custom", f"{which}_tone_name": shown})
            storage.log_activity("action", f"Set your own {which} sound: {shown}.")
            return self._json({"ok": True, "name": shown})
        if method == "POST" and arg == "test":
            which = self._json_body().get("which")
            if which not in ("alarm", "reminder"):
                return self._error(400, "Choose alarm or reminder.")
            return self._json({"ok": tones.test(which)})
        if method == "POST" and arg == "stop":
            return self._json({"ok": bool(actions.stop_ringing())})
        if method == "POST" and arg == "snooze":
            minutes = self._json_body().get("minutes", 5)
            item = actions.snooze_ringing(minutes if isinstance(minutes, int) else 5)
            from . import alarms
            return self._json({"ok": bool(item), "when": alarms.describe(item) if item else ""})
        return self._error(404, "Unknown request")

    # ------------------------------------------------------------ to-dos and study sessions
    def _learned(self, arg, method):
        """Phrases EDITH has learned: list them, or forget one."""
        from . import learning
        if method == "GET" and not arg:
            return self._json({"items": learning.phrases()})
        if method == "POST" and arg == "add":
            from . import actions
            body = self._json_body()
            say, means = str(body.get("say") or "")[:60].strip(), str(body.get("means") or "")[:120].strip()
            if not say or not means:
                return self._error(400, "Fill in both: what you'll say, and what it should do.")
            result = actions.execute(actions.Command("learn", "teach", extra={"say": say, "means": means}))
            return self._json({"ok": result.text.startswith("Learned"), "message": result.text})
        if method == "POST" and arg == "forget":
            say = str(self._json_body().get("say") or "")[:120]
            return self._json({"ok": bool(learning.forget(say))})
        return self._error(404, "Unknown request")

    def _todos(self, arg, method):
        from . import planner
        if method == "GET" and not arg:
            return self._json({"items": planner.todos()})
        if method == "POST" and not arg:
            try:
                item, _ = planner.add_todo(str(self._json_body().get("text") or "")[:300])
            except ValueError as e:
                return self._error(400, str(e))
            return self._json({"ok": True, "item": item})
        if method == "POST" and arg == "clear-done":
            return self._json({"ok": True, "removed": planner.clear_done()})
        if arg and len(arg) <= 16 and method == "PUT":
            item = planner.set_done(arg, bool(self._json_body().get("done")))
            return self._json({"ok": True, "item": item}) if item else self._error(404, "That to-do no longer exists.")
        if arg and len(arg) <= 16 and method == "DELETE":
            return self._json({"ok": planner.remove_todo(arg)})
        return self._error(404, "Unknown request")

    def _study(self, arg, method):
        from . import planner
        if method == "GET" and not arg:
            return self._json({"current": planner.current_session(), "stats": planner.study_stats(), "now": time.time()})
        if method == "POST" and arg == "start":
            body = self._json_body()
            minutes = body.get("minutes")
            try:
                cur = planner.start_study(int(minutes) if isinstance(minutes, (int, float)) else None,
                                          str(body.get("topic") or "")[:60])
            except ValueError as e:
                return self._error(400, str(e))
            storage.log_activity("action", f"Started a {cur['minutes']}-minute study session.")
            return self._json({"ok": True, "current": cur})
        if method == "POST" and arg == "stop":
            return self._json({"ok": True, "studied": planner.stop_study()})
        if method == "POST" and arg == "break":
            return self._json({"ok": True, "result": planner.take_break()})
        return self._error(404, "Unknown request")

    # ------------------------------------------------------------ handlers
    def _status(self):
        ollama = {"running": False, "version": "", "installed": bool(providers.find_ollama_exe()), "models": 0}
        try:
            ollama["version"] = providers.ollama_version()
            ollama["running"] = ollama["installed"] = True
            ollama["models"] = len(providers.ollama_models())
        except providers.ProviderError:
            pass
        settings = storage.load_settings()
        return {"app": APP_VERSION, "edition": storage.EDITION, "ollama": ollama, "keys": storage.key_status(),
                "backup": storage.pick_backup(settings)}

    def _models(self, provider):
        if provider not in ("ollama",) + storage.CLOUD_PROVIDERS:
            return self._error(400, "Unknown brain")
        key = storage.get_key(provider) if provider != "ollama" else None
        if provider != "ollama" and not key:
            return self._error(400, f"No API key saved for {providers.LABELS[provider]} yet.")
        try:
            models, default = providers.list_models(provider, key)
        except providers.ProviderError as e:
            return self._error(502, str(e))
        return self._json({"models": models, "default": default})

    def _save_key(self, body):
        provider = body.get("provider")
        key = (body.get("key") or "").strip()
        if provider == "openweather":
            from . import weather
            try:
                weather.check_key(key)
            except weather.WeatherError as e:
                return self._error(400, str(e))
            where = storage.set_key(provider, key)
            storage.log_activity("brain", "OpenWeather connected for weather.")
            return self._json({"ok": True, "stored_in": where, "models": [], "default": "", "keys": storage.key_status()})
        if provider not in storage.CLOUD_PROVIDERS:
            return self._error(400, "Unknown brain")
        if len(key) < 8 or any(c.isspace() for c in key):
            return self._error(400, "That doesn't look like an API key. Copy the whole key and paste it again.")
        try:
            models, default = providers.list_models(provider, key)  # proves the key works
        except providers.ProviderError as e:
            return self._error(400, str(e))
        where = storage.set_key(provider, key)
        storage.log_activity("brain", f"{providers.LABELS[provider]} connected as a cloud brain.")
        return self._json({"ok": True, "stored_in": where, "models": models, "default": default,
                           "keys": storage.key_status()})

    # ------------------------------------------------------------ chat
    def _chat(self, body):
        force = body.get("force") if body.get("force") in ("local", "cloud") else None
        messages = assistant.clean_messages(body.get("messages"))
        self._start_stream()
        turn = assistant.Turn(self._emit)
        try:
            turn.respond(body.get("provider") or "auto", (body.get("model") or "").strip(), messages, force=force,
                         allow_cloud=body.get("allow_cloud") is True, spoken=body.get("spoken") is True,
                         allow_actions=body.get("allow_actions", True) is not False)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # the user pressed Stop
        except Exception as e:
            if os.environ.get("EDITH_DEBUG"):
                traceback.print_exc()
            try:
                self._emit({"type": "error", "message": f"Unexpected problem: {e}"})
            except Exception:
                pass
        finally:
            turn.close()

    # ------------------------------------------------------------ live events
    def _events(self):
        q = bus.subscribe()
        self._start_stream()
        try:
            self._emit({"type": "hello", "version": APP_VERSION})
            while True:
                try:
                    event = q.get(timeout=15)
                except queue.Empty:
                    event = {"type": "ping"}
                self._emit(event)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            bus.unsubscribe(q)

    # ------------------------------------------------------------ voice
    def _voice(self, arg, method, body):
        from . import voice
        vm = voice.manager
        if arg == "status" and method == "GET":
            return self._json(vm.status())
        if arg == "listen" and method == "POST":
            if not vm.status()["can_listen"]:
                return self._error(400, "Listening isn't set up yet. Go to Settings → Components and install Voice.")
            try:
                text = vm.listen_once()
            except Exception as e:
                return self._error(500, f"The microphone didn't work: {e}")
            if text is None:
                return self._json({"text": "", "busy": True})
            return self._json({"text": text})
        if arg == "say" and method == "POST":
            ok = vm.say(str(body.get("text") or "")[:4000], session=body.get("session"), final=bool(body.get("final")),
                        interrupt=bool(body.get("interrupt")))
            return self._json({"ok": ok})
        if arg == "stop" and method == "POST":
            vm.stop()
            return self._json({"ok": True})
        if arg == "preview" and method == "POST":
            name = body.get("voice")
            if name not in storage.VOICES:
                return self._error(400, "Unknown voice")
            ok = vm.say(voice.SAMPLE_LINE, interrupt=True, voice=name)
            return self._json({"ok": ok})
        if arg == "converse" and method == "POST":
            threading.Thread(target=vm.converse, daemon=True).start()
            return self._json({"ok": True})
        return self._error(404, "Unknown voice request")

    # ------------------------------------------------------------ components (optional packages)
    GROUPS = {
        "voice": ["faster-whisper==1.2.1", "kokoro-onnx==0.6.1", "sounddevice==0.5.6"],
        "desktop": ["pystray==0.19.5", "pillow>=12,<14", "pynput==1.8.2", "pywebview>=6,<7"],
        "chrome": ["playwright==1.63.0"],
        "hardware": ["pyserial==3.5"],
    }

    def _features(self):
        from . import agent, desktop, voice
        f = voice.features()
        return {
            "voice": f["speech_to_text"] and f["text_to_speech"] and f["audio"],
            "desktop": f["hotkey"] and desktop_has_tray(),
            "chrome": agent.available(),
            "detail": f,
            "startup": desktop.startup_enabled(),
            "windows": desktop.WINDOWS,
            "browser": bool(agent.find_browser_exe()),
            "hardware": importlib.util.find_spec("serial") is not None,
        }

    def _hardware(self, arg, method):
        from . import hardware
        from .actions import Command
        if arg is None and method == "GET":
            return self._json({"config": hardware.config(), "status": hardware.status()})
        if arg is None and method == "PUT":
            try:
                cleaned = hardware.clean_config(self._json_body(), storage.load_settings().get("hardware"))
            except ValueError as e:
                return self._error(400, str(e))
            storage.update_settings({"hardware": cleaned})
            hardware.reset()
            return self._json({"config": hardware.config(), "status": hardware.status()})
        if arg == "ports" and method == "GET":
            return self._json({"ports": hardware.UsbBoard.ports(), "installed": importlib.util.find_spec("serial") is not None})
        if arg == "test" and method == "POST":
            hardware.reset()
            result = hardware.test()
            if result["ok"]:
                storage.log_activity("system", result["message"])
            return self._json(dict(result, status=hardware.status()))
        if arg == "do" and method == "POST":
            body = self._json_body()
            if body.get("op") not in ("on", "off", "toggle", "read", "open", "close", "level", "angle", "status"):
                return self._error(400, "Unknown action")
            value = body.get("value")
            if value is not None and not isinstance(value, (int, float)):
                return self._error(400, "Bad value")
            result = hardware.execute(Command("hardware", str(body.get("id", ""))[:8],
                                              {"op": body["op"], "value": value}), storage.load_settings())
            return self._json({"ok": result.ok, "text": result.text, "status": hardware.status()})
        if arg == "save-sketch" and method == "POST":
            src = storage.APP_DIR / "hardware" / "EDITH_Board" / "EDITH_Board.ino"
            if not src.exists():
                return self._error(404, "The board code is missing from EDITH's folder.")
            code = src.read_text(encoding="utf-8").replace('"CHANGE-ME-KEY"', f'"{hardware.config()["key"]}"', 1)
            folder = Path(os.environ.get("EDITH_SKETCH_DIR") or (Path.home() / "Documents" / "Arduino")) / "EDITH_Board"
            try:
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "EDITH_Board.ino").write_text(code, encoding="utf-8")
            except OSError as e:
                return self._error(500, f"Couldn't save the board code: {e}")
            if sys.platform == "win32" and not os.environ.get("EDITH_DRY_ACTIONS"):
                try:
                    os.startfile(str(folder))  # type: ignore[attr-defined]
                except OSError:
                    pass
            storage.log_activity("system", "Saved the board code to Documents\\Arduino\\EDITH_Board.")
            return self._json({"ok": True, "path": str(folder / "EDITH_Board.ino")})
        if arg == "sketch" and method == "GET":
            path = storage.APP_DIR / "hardware" / "EDITH_Board" / "EDITH_Board.ino"
            if not path.exists():
                return self._error(404, "The board code is missing from EDITH's folder.")
            code = path.read_text(encoding="utf-8").replace('"CHANGE-ME-KEY"', f'"{hardware.config()["key"]}"', 1)
            return self._send_bytes(code.encode("utf-8"), "text/plain; charset=utf-8",
                                    extra={"Content-Disposition": 'attachment; filename="EDITH_Board.ino"'})
        return self._error(404, "Not found")

    def _install(self, group):
        pkgs = self.GROUPS.get(group)
        self._start_stream()
        if not pkgs:
            return self._emit({"type": "error", "message": "Unknown component"})
        try:
            self._emit({"type": "progress", "text": f"Installing {', '.join(pkgs)}…"})
            proc = subprocess.Popen([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *pkgs],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                    creationflags=0x08000000 if sys.platform == "win32" else 0)
            for line in proc.stdout:
                line = line.strip()
                if line:
                    self._emit({"type": "progress", "text": line[:200]})
            code = proc.wait()
            if code == 0:
                storage.log_activity("system", f"Installed the {group} component.")
                self._emit({"type": "done", "text": "Installed. Restart EDITH to switch it on."})
            else:
                self._emit({"type": "error", "message": "Install failed. Check your internet connection. If you use a very new "
                                                        "Python version, installing Python 3.12 usually fixes it."})
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    # ------------------------------------------------------------ other handlers
    def _pull(self, body):
        model = (body.get("model") or "").strip()
        self._start_stream()
        gen = None
        try:
            if not model or len(model) > 200 or any(c.isspace() for c in model):
                raise providers.ProviderError("Type a model name, like llama3.2:3b.")
            gen = providers.ollama_pull(model)
            last = 0.0
            parts = {}           # Ollama reports each piece of the model in turns: add them up for one steady bar
            for item in gen:
                if item.get("total"):
                    key = item.get("digest") or item.get("status") or "main"
                    parts[key] = (int(item.get("completed") or 0), int(item["total"]))
                now = time.time()
                if now - last > 0.25 or item.get("status") == "success":
                    done = sum(c for c, t in parts.values())
                    total = sum(t for c, t in parts.values())
                    self._emit({"type": "progress", "status": item.get("status", ""),
                                "completed": done if item.get("total") or parts else 0, "total": total})
                    last = now
            storage.log_activity("brain", f"Downloaded the local model {model}.")
            self._emit({"type": "done", "model": model})
        except providers.ProviderError as e:
            self._emit({"type": "error", "message": str(e)})
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        finally:
            if gen is not None:
                gen.close()

    def _delete_model(self, body):
        """Delete one downloaded local model. Only a model that is really in the list can be named."""
        model = str(body.get("model") or "").strip()
        try:
            installed = {m["id"] for m in providers.ollama_models()}
        except providers.ProviderError as e:
            return self._error(503, str(e))
        if not model or model not in installed:
            return self._error(400, "That model isn't downloaded on this laptop.")
        try:
            providers.ollama_delete(model)
        except providers.ProviderError as e:
            return self._error(502, str(e))
        # nothing should point at a model that's gone: those jobs go back to "EDITH decides", and the brain to Auto
        settings = storage.load_settings()
        patch = {}
        roles = {job: "" for job, m in (settings.get("local_roles") or {}).items() if m == model}
        if roles:
            patch["local_roles"] = roles
        left = sorted(installed - {model})
        if (settings.get("models") or {}).get("ollama") == model:
            patch["models"] = {"ollama": "auto" if len(left) > 1 else (left[0] if left else "")}
        if patch:
            storage.update_settings(patch)
        storage.log_activity("brain", f"Deleted the local model {model}.")
        return self._json({"ok": True, "model": model, "left": left, "settings": storage.load_settings()})

    def _extract(self, name):
        try:
            data = self._body()
            result = files.extract(name, data)
        except files.ExtractError as e:
            return self._error(400, str(e))
        except ValueError as e:
            return self._error(413, str(e))
        result["name"] = name
        return self._json(result)


def desktop_has_tray():
    import importlib.util
    return importlib.util.find_spec("pystray") is not None


class _Server(ThreadingHTTPServer):
    # On Windows, address reuse would let two programs share one port, so turn it off there.
    allow_reuse_address = sys.platform != "win32"
    daemon_threads = True


def make_server(port):
    """Bind to the first free port starting at `port`."""
    storage.ensure_dirs()
    system_snapshot()  # primes the CPU counter so the first reading isn't 0
    last_error = None
    for p in range(port, port + 20):
        try:
            return _Server(("127.0.0.1", p), Handler)
        except OSError as e:
            last_error = e
    raise OSError(f"No free port found near {port}: {last_error}")
