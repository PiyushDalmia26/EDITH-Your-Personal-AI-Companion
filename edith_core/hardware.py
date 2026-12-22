"""Hardware: lights, relays, sensors and servos on an Arduino or ESP board, by USB cable or over Wi-Fi.

EDITH and the board talk in short text lines, the same over USB and Wi-Fi (see hardware/EDITH_Board.ino):

    PING                -> OK EDITH <board>
    D <pin> <0|1>       -> OK              switch a pin off/on (LED, relay)
    P <pin> <0-255>     -> OK              brightness (PWM)
    S <pin> <0-180>     -> OK              servo angle
    A <pin>             -> VAL <raw> <max> raw analog reading
    T <pin>             -> VAL <celsius>   LM35 temperature sensor
    DHT <pin> <11|22>   -> VAL <celsius> <humidity>
    US <trig> <echo>    -> VAL <cm>        ultrasonic distance (HC-SR04)
    anything wrong      -> ERR <reason>

Over Wi-Fi the board answers http://<board>/cmd?key=<key>&q=<line> and ignores requests without EDITH's
key. EDITH only talks to boards on your own network (private addresses or .local names), so the key and
your commands never go out to the internet.
"""
import ipaddress
import random
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import storage
from .bus import bus

CONNECTIONS = ("off", "usb", "wifi", "demo")
TYPES = ("switch", "dimmer", "servo", "sensor")
SENSORS = ("dht11", "dht22", "lm35", "ultrasonic", "analog")
MAX_DEVICES = 20
BAUD = 115200
# Everyday words for common things, so "pankha chalao" works for a device named "fan"
SYNONYMS = {
    "fan": ["pankha", "pankhe"], "light": ["batti", "bulb", "lights", "lamp"], "lamp": ["light", "batti", "bulb"],
    "led": ["light", "bulb"], "door": ["darwaza", "darwaja", "gate"], "bulb": ["light", "batti"],
    "motor": ["servo"], "servo": ["motor"],
}
_PIN = re.compile(r"^(?:[AD]?\d{1,2}|GPIO\d{1,2})$")
_DEVICE_NAME = re.compile(r"^[a-z0-9][a-z0-9 '\-]{0,29}$")


class HardwareError(Exception):
    pass


_key_lock = threading.Lock()


# ----------------------------------------------------------------------------- settings

def default_config():
    return {"connection": "off", "port": "auto", "host": "", "key": "", "devices": []}


def config(settings=None):
    hw = dict(default_config(), **((settings or storage.load_settings()).get("hardware") or {}))
    if not hw.get("key"):
        with _key_lock:
            saved = storage.load_settings().get("hardware") or {}
            if saved.get("key"):
                hw["key"] = saved["key"]
            else:
                hw["key"] = secrets.token_hex(8)
                storage.update_settings({"hardware": {"key": hw["key"]}})
    return hw


def _local_host(host):
    """Only boards on your own network: private IPs, localhost, or name.local."""
    name = host.split(":")[0].strip("[]").lower()
    if name in ("localhost",) or name.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(name)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local


def clean_config(value, old=None):
    """Validate the hardware settings sent by the window. Raises ValueError with a friendly message."""
    old = dict(default_config(), **(old or {}))
    if not isinstance(value, dict):
        raise ValueError("Bad hardware settings")
    hw = dict(old)
    if "connection" in value:
        if value["connection"] not in CONNECTIONS:
            raise ValueError("Pick USB, Wi-Fi, demo or off.")
        hw["connection"] = value["connection"]
    if "port" in value:
        port = str(value["port"]).strip()
        if port != "auto" and not re.fullmatch(r"(?:COM\d{1,3}|/dev/[\w./-]{1,40})", port, re.I):
            raise ValueError("That doesn't look like a USB port. It should be like COM3, or choose Automatic.")
        hw["port"] = port.upper() if port.upper().startswith("COM") else port
    if "host" in value:
        host = str(value["host"]).strip().replace("http://", "").rstrip("/")
        if host and not (re.fullmatch(r"[a-zA-Z0-9.\-]{1,64}(?::\d{1,5})?", host) and _local_host(host)):
            raise ValueError("Use the board's address on your own Wi-Fi, like 192.168.1.50 or edith-board.local.")
        hw["host"] = host
    if isinstance(value.get("key"), str) and re.fullmatch(r"[0-9a-f]{16,32}", value["key"]):
        hw["key"] = value["key"]
    if value.get("new_key") or not hw.get("key"):
        hw["key"] = secrets.token_hex(8)
    if "devices" in value:
        if not isinstance(value["devices"], list) or len(value["devices"]) > MAX_DEVICES:
            raise ValueError(f"You can add up to {MAX_DEVICES} devices.")
        hw["devices"] = [_clean_device(d) for d in value["devices"]]
        names = [d["name"] for d in hw["devices"]]
        if len(names) != len(set(names)):
            raise ValueError("Two devices have the same name. Give each one its own name.")
    return hw


def _clean_device(d):
    if not isinstance(d, dict):
        raise ValueError("Bad device")
    name = str(d.get("name", "")).strip().lower()
    if not _DEVICE_NAME.fullmatch(name):
        raise ValueError("Give each device a short name of letters and numbers, like “lamp” or “desk fan”.")
    kind = d.get("type")
    if kind not in TYPES:
        raise ValueError(f"“{name}”: pick what kind of device it is.")
    pin = str(d.get("pin", "")).strip().upper()
    if not _PIN.fullmatch(pin):
        raise ValueError(f"“{name}”: the pin should look like 13, D4 or A0.")
    out = {"id": d.get("id") if re.fullmatch(r"[0-9a-f]{8}", str(d.get("id", ""))) else secrets.token_hex(4),
           "name": name, "type": kind, "pin": pin,
           "aliases": ", ".join(a.strip().lower() for a in str(d.get("aliases", "")).split(",")
                                if _DEVICE_NAME.fullmatch(a.strip().lower()))[:80]}
    if kind in ("switch", "dimmer"):
        out["active_low"] = bool(d.get("active_low"))
    if kind == "servo":
        out["open_angle"] = max(0, min(180, int(d.get("open_angle", 90))))
        out["close_angle"] = max(0, min(180, int(d.get("close_angle", 0))))
    if kind == "sensor":
        if d.get("sensor") not in SENSORS:
            raise ValueError(f"“{name}”: pick which sensor it is.")
        out["sensor"] = d["sensor"]
        if out["sensor"] == "ultrasonic":
            pin2 = str(d.get("pin2", "")).strip().upper()
            if not _PIN.fullmatch(pin2):
                raise ValueError(f"“{name}”: an ultrasonic sensor needs its echo pin too.")
            out["pin2"] = pin2
    return out


# ----------------------------------------------------------------------------- talking to the board

class DemoBoard:
    """A pretend board, for trying EDITH's hardware features without any hardware."""
    label = "demo board"

    def __init__(self):
        self.pins = {}

    def send(self, line):
        parts = line.split()
        cmd = parts[0].upper()
        time.sleep(0.05)
        if cmd == "PING":
            return "OK EDITH DEMO"
        if cmd in ("D", "P", "S") and len(parts) == 3:
            self.pins[parts[1]] = int(parts[2])
            return "OK"
        if cmd == "A":
            return f"VAL {random.randint(380, 640)} 1023"
        if cmd == "T":
            return f"VAL {random.uniform(26, 29):.1f}"
        if cmd == "DHT":
            return f"VAL {random.uniform(26, 29):.1f} {random.uniform(48, 62):.0f}"
        if cmd == "US":
            return f"VAL {random.uniform(18, 90):.1f}"
        return "ERR unknown command"

    def close(self):
        pass


class UsbBoard:
    def __init__(self, port):
        try:
            import serial  # pyserial, installed as the "Hardware" component
        except ImportError:
            raise HardwareError("USB needs the Hardware component. Install it in Voice & control → Components.")
        self.serial_mod = serial
        self.port = port if port != "auto" else self._find()
        try:
            self.ser = serial.Serial(self.port, BAUD, timeout=0.2, write_timeout=2)
        except Exception as e:
            raise HardwareError(f"couldn't open {self.port} ({_short(e)}). Is the Arduino IDE's Serial Monitor open? "
                                "Close it, it blocks the port.")
        self.label = f"USB {self.port}"
        self._wait_ready()

    @staticmethod
    def ports():
        try:
            from serial.tools import list_ports
        except ImportError:
            return []
        out = []
        for p in list_ports.comports():
            text = f"{p.description} {p.manufacturer or ''}".lower()
            likely = (p.vid in (0x2341, 0x2A03, 0x1A86, 0x10C4, 0x0403, 0x303A) or
                      any(w in text for w in ("arduino", "ch340", "ch910", "cp210", "usb-serial", "usb serial", "ftdi", "wch")))
            out.append({"port": p.device, "description": p.description or p.device, "likely": bool(likely)})
        return sorted(out, key=lambda p: not p["likely"])

    def _find(self):
        ports = [p for p in self.ports() if p["likely"]] or self.ports()
        if not ports:
            raise HardwareError("no board found on USB. Plug it in, and on Windows check the cable carries data "
                                "(some are charge-only).")
        return ports[0]["port"]

    def _wait_ready(self):
        """Opening the port restarts an Arduino, so wait for its READY line (or give up waiting after 2.5 s)."""
        end = time.time() + 2.5
        while time.time() < end:
            line = self._readline()
            if line.startswith("READY"):
                return

    def _readline(self):
        raw = self.ser.readline()
        return raw.decode("utf-8", "replace").strip() if raw else ""

    def send(self, line):
        self.ser.reset_input_buffer()
        self.ser.write((line + "\n").encode())
        end = time.time() + 3
        while time.time() < end:
            reply = self._readline()
            if reply.startswith(("OK", "VAL", "ERR")):
                return reply
        raise HardwareError("the board didn't answer. Check the board code is uploaded and the baud rate is 115200.")

    def close(self):
        try:
            self.ser.close()
        except Exception:
            pass


class WifiBoard:
    def __init__(self, host, key):
        if not host:
            raise HardwareError("add the board's Wi-Fi address first (it's shown in the Serial Monitor when it starts).")
        self.host, self.key = host, key
        self.label = f"Wi-Fi {host}"

    def send(self, line):
        url = f"http://{self.host}/cmd?" + urllib.parse.urlencode({"key": self.key, "q": line})
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "EDITH"}), timeout=4) as r:
                return r.read(200).decode("utf-8", "replace").strip().splitlines()[0]
        except urllib.error.HTTPError as e:
            if e.code == 403:
                raise HardwareError("the board rejected EDITH's key. Copy the key from the Hardware page into the "
                                    "board code and upload it again.")
            raise HardwareError(f"the board answered with an error ({e.code}).")
        except Exception as e:
            raise HardwareError(f"couldn't reach {self.host} ({_short(e)}). Is the board on and on the same Wi-Fi?")

    def close(self):
        pass


def _short(e):
    return str(getattr(e, "reason", e))[:80]


_lock = threading.RLock()
_board = None
_board_key = None
_state = {}          # device id -> {"on": bool, "level": int, "angle": int, "reading": str, "at": time}
_last_error = ""


def _get_board(hw):
    global _board, _board_key
    key = (hw["connection"], hw["port"], hw["host"], hw["key"])
    if _board is not None and _board_key == key:
        return _board
    if _board is not None:
        _board.close()
        _board = None
    conn = hw["connection"]
    if conn == "off":
        raise HardwareError("hardware is switched off. Turn it on in the Hardware page.")
    _board = DemoBoard() if conn == "demo" else UsbBoard(hw["port"]) if conn == "usb" else WifiBoard(hw["host"], hw["key"])
    _board_key = key
    return _board


def send(line, settings=None):
    """Send one line to the board and return its reply. Retries once after reconnecting."""
    global _board, _last_error
    hw = config(settings)
    with _lock:
        for attempt in (1, 2):
            try:
                reply = _get_board(hw).send(line)
                _last_error = ""
                if reply.startswith("ERR"):
                    raise HardwareError(f"the board said: {reply[4:] or 'error'}")
                return reply
            except HardwareError as e:
                _last_error = str(e)
                if attempt == 2 or hw["connection"] in ("off", "demo") or "board said" in str(e):
                    raise
            except Exception as e:
                _last_error = _short(e)
                if attempt == 2:
                    raise HardwareError(f"lost the connection to the board ({_short(e)}).")
            if _board is not None:
                _board.close()
            _board = None
            time.sleep(0.3)


def test(settings=None):
    """Check the board answers. Returns {"ok", "board", "message"}."""
    try:
        reply = send("PING", settings)
        name = reply.split()[-1] if reply.startswith("OK EDITH") else "BOARD"
        pretty = "demo board" if name == "DEMO" else {"UNO": "Arduino Uno", "NANO": "Arduino Nano", "MEGA": "Arduino Mega",
                                                      "AVR": "Arduino"}.get(name, name)
        where = f" ({_board.label})" if _board and name != "DEMO" else ""
        return {"ok": True, "board": name, "message": f"Connected to the {pretty}{where}."}
    except HardwareError as e:
        return {"ok": False, "board": "", "message": f"Can't reach the board: {e}"}


def status(settings=None):
    hw = config(settings)
    with _lock:
        return {"connection": hw["connection"], "connected": _board is not None and not _last_error and
                _board_key == (hw["connection"], hw["port"], hw["host"], hw["key"]),
                "label": _board.label if _board else "", "error": _last_error,
                "state": {k: dict(v) for k, v in _state.items()}}


def reset():
    """Forget the open connection (after settings change)."""
    global _board, _board_key
    with _lock:
        if _board is not None:
            _board.close()
        _board, _board_key = None, None


# ----------------------------------------------------------------------------- doing things

def operate(device, op, value=None, settings=None):
    """Do one thing with a device. Returns a short sentence for the user. Raises HardwareError."""
    pin, kind, name = device["pin"], device["type"], device["name"]
    st = _state.setdefault(device["id"], {})
    if op == "toggle":
        op = "off" if st.get("on") else "on"
    if kind in ("switch", "dimmer") and op in ("on", "off"):
        on = op == "on"
        if kind == "switch":
            level = int(on) if not device.get("active_low") else int(not on)
            send(f"D {pin} {level}", settings)
        else:
            duty = 255 if on else 0
            send(f"P {pin} {255 - duty if device.get('active_low') else duty}", settings)
        st.update(on=on, level=100 if on else 0)
        _changed(device, f"Turned the {name} {'on' if on else 'off'}.")
        return random.choice([f"The {name} is on.", f"Done, {name} on."]) if on else \
            random.choice([f"The {name} is off.", f"Done, {name} off."])
    if kind == "dimmer" and op == "level":
        pct = max(0, min(100, int(value)))
        duty = round(pct * 255 / 100)
        send(f"P {pin} {255 - duty if device.get('active_low') else duty}", settings)
        st.update(on=pct > 0, level=pct)
        _changed(device, f"Set the {name} to {pct}%.")
        return f"The {name} is at {pct}% brightness." if pct else f"The {name} is off."
    if kind == "servo" and op in ("open", "close", "angle"):
        angle = device["open_angle"] if op == "open" else device["close_angle"] if op == "close" else max(0, min(180, int(value)))
        send(f"S {pin} {angle}", settings)
        st.update(angle=angle, on=op != "close")
        _changed(device, f"Moved the {name} to {angle}°.")
        if op == "open":
            return f"Opening the {name} ({angle}°)."
        if op == "close":
            return f"Closing the {name} ({angle}°)."
        return f"The {name} is at {angle}°."
    if kind == "sensor" and op == "read":
        text = _read_sensor(device, settings)
        st.update(reading=text, at=time.time())
        bus.publish("hardware", device=device["id"])
        return text
    if op == "status":
        if kind == "sensor":
            return _read_sensor(device, settings)
        if kind == "servo":
            return f"The {name} is at {st['angle']}°." if "angle" in st else f"I haven't moved the {name} yet."
        if "on" not in st:
            return f"I haven't switched the {name} since I started, so I'm not sure if it's on."
        return f"The {name} is {'on' if st['on'] else 'off'}" + (f" at {st['level']}%." if kind == "dimmer" and st["on"] else ".")
    raise HardwareError(f"the {name} can't do that.")


def _read_sensor(device, settings):
    s, pin, name = device["sensor"], device["pin"], device["name"]
    if s in ("dht11", "dht22"):
        parts = send(f"DHT {pin} {11 if s == 'dht11' else 22}", settings).split()
        temp, hum = float(parts[1]), float(parts[2])
        return f"It's {temp:.1f}°C in here, with {hum:.0f}% humidity."
    if s == "lm35":
        temp = float(send(f"T {pin}", settings).split()[1])
        return f"The {name} reads {temp:.1f}°C."
    if s == "ultrasonic":
        cm = float(send(f"US {pin} {device['pin2']}", settings).split()[1])
        if cm <= 0 or cm > 400:
            return f"Nothing in front of the {name}, as far as it can see (up to about 4 m)."
        return f"Something is {cm:.0f} cm away from the {name}."
    parts = send(f"A {pin}", settings).split()
    raw, top = int(float(parts[1])), int(parts[2]) if len(parts) > 2 else 1023
    return f"The {name} reads {raw} out of {top} ({round(raw * 100 / max(top, 1))}%)."


def _changed(device, text):
    storage.log_activity("action", text)
    bus.publish("hardware", device=device["id"])


# ----------------------------------------------------------------------------- understanding requests

_ON = re.compile(r"\b(on|chalu|chalao|chala do|chala|jalao|jala do|jala|start|enable|activate|switch on|turn on)\b")
_OFF = re.compile(r"\b(off|band|bujhao|bujha do|bujha|stop|disable|deactivate|switch off|turn off)\b")
_ALL = re.compile(r"\b(everything|all|sab|saari|saare|sabhi|every)\b")
_TEMP = re.compile(r"\b(temperature|temp|tapman|garmi|thand|hot|cold|degrees?)\b")
_HUMID = re.compile(r"\b(humidity|humid|nami)\b")
_DIST = re.compile(r"\b(distance|how far|kitna door|kitni door|duri|dur|far|close is|near)\b")
_HERE = re.compile(r"\b(room|kamre|kamra|inside|indoor|indoors|andar|sensor|here|yaha|yahan|desk|my room)\b")


def _names(device):
    names = [device["name"]] + [a.strip() for a in device.get("aliases", "").split(",") if a.strip()]
    for word in list(names):
        for w in word.split():
            names += SYNONYMS.get(w, [])
    return sorted(set(names), key=len, reverse=True)


def _mentioned(low, devices):
    best = None
    for d in devices:
        for n in _names(d):
            if re.search(r"\b" + re.escape(n) + r"\b", low):
                if not best or len(n) > best[1]:
                    best = (d, len(n))
                break
    return best[0] if best else None


def detect(text, settings):
    """A hardware command in the user's words, or None. Only runs when hardware is set up."""
    from .actions import Command, prepare
    hw = (settings or {}).get("hardware") or {}
    devices = hw.get("devices") or []
    if hw.get("connection", "off") == "off" or not devices:
        return None
    low = prepare(text)
    if not low or len(low.split()) > 14:
        return None
    if re.search(r"\b(how to|how do|explain|kaise|why|what is a|what are)\b", low):
        return None
    switchable = [d for d in devices if d["type"] in ("switch", "dimmer")]
    if _ALL.search(low) and switchable and re.search(r"\b(lights?|devices?|everything|hardware|batti|sab|saari|saare)\b", low):
        if _OFF.search(low):
            return Command("hardware", "*", {"op": "off"})
        if _ON.search(low):
            return Command("hardware", "*", {"op": "on"})
    if re.match(r"^(?:what'?s on|whats on|which (?:lights?|devices?) (?:are|is) on|(?:device|hardware|devices) status|"
                r"status of (?:my )?devices|kya kya on hai)$", low):
        return Command("hardware", "*", {"op": "status"})
    dev = _mentioned(low, devices)
    sensors = [d for d in devices if d["type"] == "sensor"]
    if not dev and sensors:
        here = _HERE.search(low)
        for d in sensors:
            if (d["sensor"] in ("dht11", "dht22", "lm35") and _TEMP.search(low) and here) or \
               (d["sensor"] in ("dht11", "dht22") and _HUMID.search(low) and
                (here or not re.search(r"\b(outside|bahar|weather|mausam|in [a-z]+|city)\b", low))) or \
               (d["sensor"] == "ultrasonic" and _DIST.search(low)):
                dev = d
                break
        if not dev and len(sensors) == 1 and re.search(r"\b(sensor|reading)\b", low):
            dev = sensors[0]
    if not dev:
        return None
    kind = dev["type"]
    if kind == "sensor":
        return Command("hardware", dev["id"], {"op": "read"})
    if kind == "servo":
        m = re.search(r"\b(\d{1,3})\s*(?:degrees?|deg|°|digri)\b", low) or re.search(r"\b(?:to|at|par|pe)\s+(\d{1,3})\b", low)
        if m:
            return Command("hardware", dev["id"], {"op": "angle", "value": int(m.group(1))})
        if re.search(r"\b(open|kholo|khol do|khol)\b", low):
            return Command("hardware", dev["id"], {"op": "open"})
        if re.search(r"\b(close|band|shut)\b", low):
            return Command("hardware", dev["id"], {"op": "close"})
        return None
    if kind == "dimmer":
        m = re.search(r"\b(\d{1,3})\s*(?:%|percent|pratishat)", low) or re.search(r"\bbrightness\s+(?:to\s+)?(\d{1,3})\b", low) \
            or re.search(r"\b(?:to|at|par|pe)\s+(\d{1,3})\b", low)
        if m:
            return Command("hardware", dev["id"], {"op": "level", "value": int(m.group(1))})
        if re.search(r"\b(dim|dheemi|dheema|halki|halka|kam)\b", low):
            return Command("hardware", dev["id"], {"op": "level", "value": 25})
        if re.search(r"\b(full|max|brighter|bright|tez)\b", low):
            return Command("hardware", dev["id"], {"op": "level", "value": 100})
    if (re.match(r"^(?:is|are|kya)\b", low) and re.search(r"\b(on|off|chalu|band)\b", low)) or \
            re.search(r"\b(?:on|off|chalu|band)\s+(?:hai|he|h)(?:\s+kya)?$", low):
        return Command("hardware", dev["id"], {"op": "status"})
    if _OFF.search(low):
        return Command("hardware", dev["id"], {"op": "off"})
    if _ON.search(low) or re.search(r"\b(kholo|khol do)\b", low):
        return Command("hardware", dev["id"], {"op": "on"})
    if re.search(r"\b(toggle|flip)\b", low):
        return Command("hardware", dev["id"], {"op": "toggle"})
    return None


def execute(cmd, settings):
    from .actions import Result
    hw = config(settings)
    devices = hw["devices"]
    op = cmd.extra.get("op")
    try:
        if cmd.target == "*":
            group = [d for d in devices if d["type"] in ("switch", "dimmer")] if op in ("on", "off") else devices
            if not group:
                return Result("You haven't added any devices yet. Add them in the Hardware page.", ok=False)
            replies = [operate(d, op, settings=settings) for d in group]
            if op == "status":
                return Result("\n".join("• " + r for r in replies))
            return Result(f"Turned {'on' if op == 'on' else 'off'} {len(group)} device{'s' if len(group) > 1 else ''}: "
                          + ", ".join(d["name"] for d in group) + ".")
        device = next((d for d in devices if d["id"] == cmd.target), None)
        if not device:
            return Result("I can't find that device any more. Check the Hardware page.", ok=False)
        return Result(operate(device, op, cmd.extra.get("value"), settings))
    except HardwareError as e:
        hint = {"usb": " Check the USB cable, and that the board code is uploaded.",
                "wifi": " Check the board is powered and on the same Wi-Fi as this laptop."}.get(hw["connection"], "")
        return Result(f"I couldn't do that: {e}" + ("" if hint.strip() in str(e) else hint), ok=False)
